"""Incremental log tailing and Server-Sent Events (SSE) streaming helpers."""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any

from fastapi import Request

_MAX_READ_CHUNK_BYTES = 512 * 1024
_MAX_PARTIAL_LINE_BYTES = 4096
_DEFAULT_POLL_INTERVAL_S = 0.25
_DEFAULT_KEEPALIVE_S = 15.0
_PARTIAL_FLUSH_TICKS = 2


def clamp_log_lines(lines: int) -> int:
    """Clamp requested log line count to a safe bounded range."""
    return max(1, min(lines, 1000))


def read_log_snapshot(log_path: Path, lines: int = 150) -> tuple[list[str], int]:
    """Read up to the last `lines` lines from `log_path` and return `(lines, byte_offset)`."""
    clamped = clamp_log_lines(lines)
    if not log_path.is_file():
        return [], 0

    try:
        with log_path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            if size == 0:
                return [], 0
            start_pos = max(0, size - _MAX_READ_CHUNK_BYTES)
            fh.seek(start_pos)
            raw = fh.read()
            offset = start_pos + len(raw)
    except OSError:
        return [], 0

    if start_pos > 0:
        first_nl = raw.find(b"\n")
        if first_nl != -1:
            raw = raw[first_nl + 1 :]

    decoded_lines = raw.decode("utf-8", errors="replace").splitlines()
    return decoded_lines[-clamped:], offset


def read_log_delta(
    log_path: Path,
    offset: int,
    *,
    flush_partial: bool = False,
    max_lines: int = 1000,
) -> tuple[list[str], int, bool, bool]:
    """Read newly appended lines starting at `offset`.

    Returns `(lines, next_offset, reset_required, has_pending_partial)`.
    """
    if not log_path.is_file():
        return ([], 0, offset > 0, False)

    try:
        with log_path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            if size < offset:
                return [], 0, True, False
            if size == offset:
                return [], offset, False, False

            fh.seek(offset)
            chunk = fh.read(_MAX_READ_CHUNK_BYTES)
    except OSError:
        return [], offset, False, False

    if not chunk:
        return [], offset, False, False

    last_nl = chunk.rfind(b"\n")
    if last_nl != -1:
        complete = chunk[: last_nl + 1]
        next_offset = offset + last_nl + 1
        has_partial = last_nl + 1 < len(chunk)
        lines = complete.decode("utf-8", errors="replace").splitlines()
        return lines[-max_lines:], next_offset, False, has_partial

    if flush_partial or len(chunk) >= _MAX_PARTIAL_LINE_BYTES:
        next_offset = offset + len(chunk)
        lines = chunk.decode("utf-8", errors="replace").splitlines()
        return lines[-max_lines:], next_offset, False, False

    return [], offset, False, True


def format_sse_event(event: str, payload: dict[str, Any]) -> str:
    """Format an SSE frame with an event name and JSON data payload."""
    encoded = json.dumps(payload, separators=(",", ":"))
    return f"event: {event}\ndata: {encoded}\n\n"


async def stream_log_events(
    *,
    request: Request,
    resolve_target: Callable[[], tuple[str | None, Path]],
    lines: int = 150,
    recheck_target: bool = False,
    poll_interval_s: float = _DEFAULT_POLL_INTERVAL_S,
    keepalive_interval_s: float = _DEFAULT_KEEPALIVE_S,
) -> AsyncIterator[str]:
    """Stream initial log snapshot followed by incremental appended lines as SSE."""
    clamped = clamp_log_lines(lines)
    current_instance_id, current_path = resolve_target()
    initial_lines, offset = read_log_snapshot(current_path, lines=clamped)

    yield format_sse_event(
        "snapshot",
        {
            "instance_id": current_instance_id,
            "log_path": str(current_path),
            "lines": initial_lines,
        },
    )

    last_emit = time.monotonic()
    partial_ticks = 0
    target_check_ticks = 0

    try:
        while not await request.is_disconnected():
            await asyncio.sleep(poll_interval_s)
            if await request.is_disconnected():
                break

            if recheck_target:
                target_check_ticks += 1
                if target_check_ticks >= 4:
                    target_check_ticks = 0
                    try:
                        next_instance_id, next_path = resolve_target()
                    except Exception:
                        next_instance_id, next_path = current_instance_id, current_path
                    if next_instance_id != current_instance_id or next_path != current_path:
                        current_instance_id = next_instance_id
                        current_path = next_path
                        snapshot_lines, offset = read_log_snapshot(current_path, lines=clamped)
                        partial_ticks = 0
                        last_emit = time.monotonic()
                        yield format_sse_event(
                            "snapshot",
                            {
                                "instance_id": current_instance_id,
                                "log_path": str(current_path),
                                "lines": snapshot_lines,
                            },
                        )
                        continue

            flush_partial = partial_ticks >= _PARTIAL_FLUSH_TICKS
            new_lines, next_offset, reset_required, has_partial = read_log_delta(
                current_path,
                offset,
                flush_partial=flush_partial,
            )

            if reset_required:
                snapshot_lines, offset = read_log_snapshot(current_path, lines=clamped)
                partial_ticks = 0
                last_emit = time.monotonic()
                yield format_sse_event(
                    "snapshot",
                    {
                        "instance_id": current_instance_id,
                        "log_path": str(current_path),
                        "lines": snapshot_lines,
                    },
                )
                continue

            offset = next_offset
            partial_ticks = partial_ticks + 1 if has_partial and not new_lines else 0

            if new_lines:
                last_emit = time.monotonic()
                yield format_sse_event(
                    "append",
                    {
                        "instance_id": current_instance_id,
                        "log_path": str(current_path),
                        "lines": new_lines,
                    },
                )
            elif time.monotonic() - last_emit >= keepalive_interval_s:
                last_emit = time.monotonic()
                yield ": keepalive\n\n"
    except asyncio.CancelledError:
        return
