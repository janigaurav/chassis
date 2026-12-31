"""Replaceable gateway interface and request telemetry records."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import asdict, dataclass
from threading import Lock
from typing import Any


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

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class GatewayMetricsBuffer:
    """Bounded in-memory buffer of recent gateway request metadata (no prompts)."""

    def __init__(self, maxlen: int = 50) -> None:
        self._lock = Lock()
        self._records: deque[GatewayRequestRecord] = deque(maxlen=maxlen)

    def record(self, item: GatewayRequestRecord) -> None:
        with self._lock:
            self._records.appendleft(item)

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._lock:
            return [item.to_dict() for item in list(self._records)[:limit]]


class InferenceGateway(ABC):
    """Contract keeping the gateway implementation replaceable (ADR-003)."""

    @abstractmethod
    def get_recent_requests(self, limit: int = 20) -> list[dict[str, Any]]:
        """Return recent gateway request metadata without prompt content."""
