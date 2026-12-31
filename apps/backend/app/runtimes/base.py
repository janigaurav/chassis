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
class RuntimeCapabilities:
    """Declared runtime capabilities used for UI clarity and future routing."""

    streaming: bool = True
    tool_calling: bool = False
    vision: bool = False
    reasoning: bool = False
    embeddings: bool = False
    cancellation: bool = True
    managed_lifecycle: bool = False

    def to_dict(self) -> dict[str, bool]:
        return {
            "streaming": self.streaming,
            "tool_calling": self.tool_calling,
            "vision": self.vision,
            "reasoning": self.reasoning,
            "embeddings": self.embeddings,
            "cancellation": self.cancellation,
            "managed_lifecycle": self.managed_lifecycle,
        }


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
    capabilities: RuntimeCapabilities = field(default_factory=RuntimeCapabilities)


def format_url_host(host: str) -> str:
    """Wrap bare IPv6 hosts for use in URLs."""
    cleaned = host.strip()
    if ":" in cleaned and not cleaned.startswith("["):
        return f"[{cleaned}]"
    return cleaned


def format_http_endpoint(host: str, port: int) -> str:
    return f"http://{format_url_host(host)}:{port}"


@dataclass
class RuntimeLaunchConfig:
    instance_id: str
    runtime_id: str
    model_id: str
    model_path: Path | None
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
    endpoint: str | None = None
    api_key: str | None = None
    model_name: str | None = None


@dataclass
class RuntimeInstanceHandle:
    instance_id: str
    runtime_id: str
    model_id: str
    pid: int | None
    port: int | None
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

    def get_handle(self, instance_id: str) -> RuntimeInstanceHandle | None:
        """Return the in-memory handle for an instance, if tracked."""
        return None

    def get_auth_token(self, instance_id: str) -> str | None:
        """Return an upstream bearer token for an instance, if required."""
        return None

    def get_capabilities(self) -> RuntimeCapabilities:
        """Return the adapter's declared capability flags."""
        return RuntimeCapabilities()
