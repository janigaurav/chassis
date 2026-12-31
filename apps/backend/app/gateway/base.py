"""Replaceable gateway interface and request telemetry records."""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import asdict, dataclass
from threading import Lock
from typing import Any


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 2)


def _percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, math.ceil((pct / 100.0) * len(ordered)) - 1))
    return round(ordered[index], 2)


@dataclass
class GatewayRequestRecord:
    request_id: str
    timestamp: str
    alias: str
    backend_type: str
    status_code: int
    duration_ms: float
    stream: bool
    error_code: str | None = None
    ttft_ms: float | None = None
    prompt_tokens: int | None = None
    completion_tokens: int | None = None
    tokens_per_second: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class GatewayMetricsBuffer:
    """Bounded in-memory buffer of recent gateway request metadata (no prompts)."""

    def __init__(self, maxlen: int = 200) -> None:
        self._lock = Lock()
        self._records: deque[GatewayRequestRecord] = deque(maxlen=maxlen)
        self._active_requests = 0

    def begin_request(self) -> None:
        with self._lock:
            self._active_requests += 1

    def end_request(self) -> None:
        with self._lock:
            self._active_requests = max(0, self._active_requests - 1)

    @property
    def active_requests(self) -> int:
        with self._lock:
            return self._active_requests

    def record(self, item: GatewayRequestRecord) -> None:
        with self._lock:
            self._records.appendleft(item)

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            return [item.to_dict() for item in list(self._records)[:limit]]

    def summary(self) -> dict[str, Any]:
        with self._lock:
            items = list(self._records)
            in_flight = self._active_requests

        total = len(items)
        cancelled = sum(1 for item in items if item.status_code == 499)
        errors = sum(1 for item in items if item.status_code >= 400 and item.status_code != 499)
        successes = sum(1 for item in items if 200 <= item.status_code < 400)
        denom = total - cancelled
        error_rate = round((errors / denom) * 100.0, 2) if denom > 0 else 0.0

        durations = [item.duration_ms for item in items if item.status_code < 400]
        ttfts = [item.ttft_ms for item in items if item.ttft_ms is not None]
        tps_vals = [item.tokens_per_second for item in items if item.tokens_per_second is not None]
        prompt_tokens = sum(item.prompt_tokens or 0 for item in items)
        completion_tokens = sum(item.completion_tokens or 0 for item in items)

        alias_buckets: dict[str, list[GatewayRequestRecord]] = {}
        backend_buckets: dict[str, list[GatewayRequestRecord]] = {}
        for item in items:
            alias_key = item.alias or "(missing)"
            alias_buckets.setdefault(alias_key, []).append(item)
            backend_buckets.setdefault(item.backend_type or "none", []).append(item)

        by_alias = [
            {
                "alias": alias_key,
                "requests": len(bucket),
                "errors": sum(1 for x in bucket if x.status_code >= 400 and x.status_code != 499),
                "avg_duration_ms": _mean([x.duration_ms for x in bucket if x.status_code < 400]),
                "avg_ttft_ms": _mean([x.ttft_ms for x in bucket if x.ttft_ms is not None]),
                "avg_tokens_per_second": _mean(
                    [x.tokens_per_second for x in bucket if x.tokens_per_second is not None]
                ),
                "completion_tokens": sum(x.completion_tokens or 0 for x in bucket),
            }
            for alias_key, bucket in sorted(
                alias_buckets.items(), key=lambda pair: len(pair[1]), reverse=True
            )
        ]

        by_backend = [
            {
                "backend_type": backend_key,
                "requests": len(bucket),
                "errors": sum(1 for x in bucket if x.status_code >= 400 and x.status_code != 499),
                "avg_duration_ms": _mean([x.duration_ms for x in bucket if x.status_code < 400]),
                "avg_tokens_per_second": _mean(
                    [x.tokens_per_second for x in bucket if x.tokens_per_second is not None]
                ),
            }
            for backend_key, bucket in sorted(
                backend_buckets.items(), key=lambda pair: len(pair[1]), reverse=True
            )
        ]

        return {
            "window_size": self._records.maxlen,
            "active_requests": in_flight,
            "total_requests": total,
            "success_count": successes,
            "error_count": errors,
            "cancelled_count": cancelled,
            "error_rate_percent": error_rate,
            "avg_duration_ms": _mean(durations),
            "p95_duration_ms": _percentile(durations, 95.0),
            "avg_ttft_ms": _mean(ttfts),
            "avg_tokens_per_second": _mean(tps_vals),
            "total_prompt_tokens": prompt_tokens,
            "total_completion_tokens": completion_tokens,
            "by_alias": by_alias,
            "by_backend": by_backend,
        }


class InferenceGateway(ABC):
    """Contract keeping the gateway implementation replaceable (ADR-003)."""

    @abstractmethod
    def get_recent_requests(self, limit: int = 20) -> list[dict[str, Any]]:
        """Return recent gateway request metadata without prompt content."""
