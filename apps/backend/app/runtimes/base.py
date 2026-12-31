"""Base runtime adapter contracts and state definitions."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any


class RuntimeState(StrEnum):
    DISCOVERED = "discovered"
    CONFIGURED = "configured"
    STARTING = "starting"
    LOADING = "loading"
    READY = "ready"
    UNHEALTHY = "unhealthy"
    RESTARTING = "restarting"
    STOPPING = "stopping"
    STOPPED = "stopped"
    FAILED = "failed"


@dataclass
class RuntimeInfo:
    name: str
    type: str
    available: bool
    version: str | None = None
    build: str | None = None
    executable_path: str | None = None
    endpoint: str | None = None
    devices: list[dict[str, Any]] = field(default_factory=list)
    backends: list[str] = field(default_factory=lambda: ["cpu"])
    supported_flags: list[str] = field(default_factory=list)


@dataclass
class RuntimeLaunchConfig:
    instance_id: str
    runtime_id: str
    model_id: str
    model_path: Path
    host: str
    port: int
    ctx_size: int = 8192
    n_gpu_layers: str = "auto"
    parallel: int = 1
    flash_attn: str = "auto"
    cache_type_k: str | None = "q8_0"
    cache_type_v: str | None = "q8_0"
    device: str | None = None
    threads: int | None = None
    fit: str | None = "on"
    fit_target: int | None = None
    fit_ctx: int | None = None
    jinja: bool = True
    mmproj_path: Path | None = None
    mmproj_offload: bool | None = None
    image_max_tokens: int | None = None
    reasoning: str | None = None
    embeddings: bool = False
    pooling: str | None = None
    temp: float | None = None
    top_p: float | None = None
    top_k: int | None = None
    min_p: float | None = None
    presence_penalty: float | None = None
    repeat_penalty: float | None = None
    spec_type: str | None = None
    spec_ngram_mod_n_match: int | None = None
    spec_ngram_mod_n_min: int | None = None
    spec_ngram_mod_n_max: int | None = None


@dataclass
class RuntimeInstanceHandle:
    instance_id: str
    runtime_id: str
    model_id: str
    pid: int
    port: int
    host: str
    endpoint: str
    log_path: Path
    command_args: list[str]
    state: RuntimeState
    started_at: datetime
    exit_code: int | None = None
    last_error: str | None = None


@dataclass
class RuntimeHealth:
    state: RuntimeState
    http_status: int | None = None
    detail: str | None = None
    pid: int | None = None
    port: int | None = None
    exit_code: int | None = None


class RuntimeAdapter(ABC):
    """Contract implemented by each local inference runtime adapter."""

    @abstractmethod
    def detect(self) -> RuntimeInfo:
        """Discover runtime binary, version, and available devices."""

    @abstractmethod
    def get_version(self) -> str:
        """Return detected version string or 'unavailable'."""

    @abstractmethod
    def start(self, config: RuntimeLaunchConfig) -> RuntimeInstanceHandle:
        """Start a supervised runtime instance."""

    @abstractmethod
    def stop(self, instance_id: str, timeout_seconds: float = 10.0) -> bool:
        """Stop a supervised runtime instance gracefully."""

    @abstractmethod
    def health(self, instance_id: str) -> RuntimeHealth:
        """Check live process and HTTP readiness of a runtime instance."""

    @abstractmethod
    def get_endpoint(self, instance_id: str) -> str:
        """Return the backend HTTP endpoint for an instance."""
