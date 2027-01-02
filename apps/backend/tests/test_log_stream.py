"""Tests for incremental log tailing and SSE log stream endpoints."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.main import create_app
from app.models.database import create_db_engine, create_session_factory, run_migrations
from app.models.model import Model
from app.models.runtime import Runtime, RuntimeInstance
from app.services.log_stream import read_log_delta, read_log_snapshot, stream_log_events


def _parse_sse_frame(raw: str) -> tuple[str, dict[str, Any]]:
    event_name = "message"
    data_lines: list[str] = []
    for line in raw.splitlines():
        if line.startswith("event:"):
            event_name = line.split(":", 1)[1].strip()
        elif line.startswith("data:"):
            data_lines.append(line.split(":", 1)[1].strip())
    return event_name, json.loads("\n".join(data_lines))


def test_read_log_snapshot_and_delta_handles_append_partial_and_truncation(tmp_path: Path) -> None:
    log_file = tmp_path / "test.log"
    lines, offset = read_log_snapshot(log_file, lines=10)
    assert lines == []
    assert offset == 0

    log_file.write_text("line 1\nline 2\nline 3\n", encoding="utf-8")
    lines, offset = read_log_snapshot(log_file, lines=2)
    assert lines == ["line 2", "line 3"]
    assert offset == log_file.stat().st_size

    with log_file.open("a", encoding="utf-8") as fh:
        fh.write("line 4\npartial")

    delta, next_offset, reset, has_partial = read_log_delta(log_file, offset)
    assert delta == ["line 4"]
    assert reset is False
    assert has_partial is True

    delta_wait, same_offset, reset_wait, has_partial_wait = read_log_delta(
        log_file, next_offset, flush_partial=False
    )
    assert delta_wait == []
    assert same_offset == next_offset
    assert reset_wait is False
    assert has_partial_wait is True

    delta_flushed, flushed_offset, _, _ = read_log_delta(
        log_file, next_offset, flush_partial=True
    )
    assert delta_flushed == ["partial"]
    assert flushed_offset == log_file.stat().st_size

    log_file.write_text("rotated\n", encoding="utf-8")
    delta_rot, _, reset_rot, _ = read_log_delta(log_file, flushed_offset)
    assert delta_rot == []
    assert reset_rot is True


def test_stream_log_events_emits_snapshot_append_and_rotation(tmp_path: Path) -> None:
    log_a = tmp_path / "a.log"
    log_b = tmp_path / "b.log"
    log_a.write_text("first\n", encoding="utf-8")
    target: list[tuple[str | None, Path]] = [("inst-a", log_a)]

    class _FakeRequest:
        def __init__(self) -> None:
            self.disconnected = False

        async def is_disconnected(self) -> bool:
            return self.disconnected

    async def _run() -> list[tuple[str, dict[str, Any]]]:
        req = _FakeRequest()
        gen = stream_log_events(
            request=req,  # type: ignore[arg-type]
            resolve_target=lambda: target[0],
            lines=50,
            recheck_target=True,
            poll_interval_s=0.01,
            keepalive_interval_s=60.0,
        )
        events: list[tuple[str, dict[str, Any]]] = []
        events.append(_parse_sse_frame(await gen.__anext__()))

        with log_a.open("a", encoding="utf-8") as fh:
            fh.write("second\n")
        events.append(_parse_sse_frame(await gen.__anext__()))

        log_b.write_text("switched\n", encoding="utf-8")
        target[0] = ("inst-b", log_b)
        events.append(_parse_sse_frame(await gen.__anext__()))

        req.disconnected = True
        try:
            await gen.__anext__()
        except StopAsyncIteration:
            pass
        return events

    events = asyncio.run(_run())
    assert events[0][0] == "snapshot"
    assert events[0][1]["instance_id"] == "inst-a"
    assert events[0][1]["lines"] == ["first"]

    assert events[1][0] == "append"
    assert events[1][1]["lines"] == ["second"]

    assert events[2][0] == "snapshot"
    assert events[2][1]["instance_id"] == "inst-b"
    assert events[2][1]["lines"] == ["switched"]


def test_sse_endpoints_return_initial_snapshot_and_404_when_missing(
    test_config: ChassisConfig,
) -> None:
    test_config.ensure_directories()
    run_migrations(test_config.database_path)
    engine = create_db_engine(test_config.database_path)
    session_factory = create_session_factory(engine)
    with session_factory() as db:
        rt = Runtime(
            id="rt-test",
            name="llama.cpp",
            type="llama.cpp",
            status="discovered",
            managed=True,
        )
        model = Model(
            id="m-test",
            name="TestModel",
            provider="local_filesystem",
            filename="test.gguf",
            format="GGUF",
            download_status="completed",
        )
        inst = RuntimeInstance(
            id="inst-test",
            runtime_id="rt-test",
            model_id="m-test",
            status="ready",
        )
        db.add_all([rt, model, inst])
        db.commit()
    engine.dispose()

    runtime_log = test_config.logs_dir / "runtimes" / "llama_cpp-inst-test.log"
    runtime_log.parent.mkdir(parents=True, exist_ok=True)
    runtime_log.write_text("booting llama-server\nready on 8081\n", encoding="utf-8")

    app = create_app(test_config)
    with TestClient(app) as client:
        missing = client.get("/api/v1/runtimes/unknown-rt/logs/stream")
        assert missing.status_code == 404

        with client.stream("GET", "/api/v1/system/logs/stream?lines=5") as sys_resp:
            assert sys_resp.status_code == 200
            assert "text/event-stream" in sys_resp.headers["content-type"]
            lines_iter = sys_resp.iter_lines()
            first_event = next(lines_iter)
            first_data = next(lines_iter)
            assert first_event == "event: snapshot"
            assert first_data.startswith("data: ")

        with client.stream("GET", "/api/v1/runtimes/rt-test/logs/stream?lines=5") as rt_resp:
            assert rt_resp.status_code == 200
            rt_iter = rt_resp.iter_lines()
            ev = next(rt_iter)
            data_line = next(rt_iter)
            assert ev == "event: snapshot"
            payload = json.loads(data_line.split("data:", 1)[1].strip())
            assert payload["instance_id"] == "inst-test"
            assert payload["lines"] == ["booting llama-server", "ready on 8081"]
