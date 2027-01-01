"""Local Ollama runtime adapter (connects to an existing Ollama server)."""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.core.exceptions import ChassisError
from app.runtimes.base import (
    RuntimeAdapter,
    RuntimeCapabilities,
    RuntimeHealth,
    RuntimeInfo,
    RuntimeInstanceHandle,
    RuntimeLaunchConfig,
    RuntimeState,
)

logger = logging.getLogger("chassis.runtime.ollama")

OLLAMA_RUNTIME_TYPE = "ollama"
DEFAULT_OLLAMA_ENDPOINT = "http://127.0.0.1:11434"


class OllamaRuntimeError(ChassisError):
    """Raised when the local Ollama server cannot be reached or used."""

    def __init__(self, message: str, code: str = "ollama_runtime_error") -> None:
        super().__init__(message, code=code)


def normalize_ollama_endpoint(raw: str) -> str:
    cleaned = (raw or DEFAULT_OLLAMA_ENDPOINT).strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise OllamaRuntimeError(
            "Ollama endpoint must be a valid http:// or https:// URL.",
            code="invalid_endpoint",
        )
    path = parsed.path.rstrip("/")
    if path.lower().endswith("/v1"):
        path = path[:-3].rstrip("/")
    return f"{parsed.scheme}://{parsed.netloc}{path}"


class OllamaAdapter(RuntimeAdapter):
    """Connects Chassis to a locally running Ollama daemon without owning its lifecycle."""

    def __init__(
        self,
        endpoint: str = DEFAULT_OLLAMA_ENDPOINT,
        logs_dir: Path | None = None,
    ) -> None:
        self._endpoint = normalize_ollama_endpoint(endpoint)
        self._logs_dir = logs_dir or Path("logs")
        self._handles: dict[str, RuntimeInstanceHandle] = {}
        self._lock = threading.Lock()
        self._last_version: str | None = None

    @property
    def endpoint(self) -> str:
        return self._endpoint

    def set_endpoint(self, endpoint: str) -> str:
        normalized = normalize_ollama_endpoint(endpoint)
        with self._lock:
            self._endpoint = normalized
        return normalized

    def get_capabilities(self) -> RuntimeCapabilities:
        return RuntimeCapabilities(
            streaming=True,
            tool_calling=True,
            vision=True,
            reasoning=True,
            embeddings=True,
            cancellation=True,
            managed_lifecycle=False,
        )

    def _probe_version(self, endpoint: str | None = None) -> tuple[bool, str | None, str | None]:
        target = normalize_ollama_endpoint(endpoint or self._endpoint)
        timeout = httpx.Timeout(connect=0.5, read=1.5, write=1.0, pool=1.0)
        try:
            with httpx.Client(timeout=timeout) as client:
                res = client.get(f"{target}/api/version")
        except httpx.TimeoutException:
            return False, None, f"Ollama timed out at {target}"
        except httpx.RequestError:
            return False, None, f"Ollama is not reachable at {target}"

        if res.status_code != 200:
            return False, None, f"Ollama returned HTTP {res.status_code} at {target}"
        try:
            data = res.json()
        except ValueError:
            return False, None, f"Ollama returned non-JSON response at {target}"
        if not isinstance(data, dict) or "version" not in data:
            return False, None, f"Unexpected /api/version response from {target}"
        raw_version = data.get("version")
        version = str(raw_version).strip() if raw_version else None
        return True, version, None

    def detect(self) -> RuntimeInfo:
        available, version, _detail = self._probe_version()
        self._last_version = version
        return RuntimeInfo(
            name="Ollama",
            type=OLLAMA_RUNTIME_TYPE,
            available=available,
            version=version,
            endpoint=self._endpoint,
            backends=["ollama"],
            capabilities=self.get_capabilities(),
        )

    def get_version(self) -> str:
        return self._last_version or "unavailable"

    def list_models(self, endpoint: str | None = None) -> list[dict[str, Any]]:
        target = normalize_ollama_endpoint(endpoint or self._endpoint)
        timeout = httpx.Timeout(connect=1.0, read=3.0, write=1.0, pool=1.0)
        try:
            with httpx.Client(timeout=timeout) as client:
                res = client.get(f"{target}/api/tags")
        except httpx.TimeoutException as exc:
            raise OllamaRuntimeError(
                f"Ollama timed out listing models at {target}.",
                code="runtime_not_ready",
            ) from exc
        except httpx.RequestError as exc:
            raise OllamaRuntimeError(
                f"Ollama is not reachable at {target}.",
                code="runtime_not_installed",
            ) from exc

        if res.status_code != 200:
            raise OllamaRuntimeError(
                f"Ollama returned HTTP {res.status_code} from /api/tags.",
                code="runtime_not_ready",
            )
        try:
            payload = res.json()
        except ValueError as exc:
            raise OllamaRuntimeError(
                "Invalid JSON returned by Ollama /api/tags.",
                code="runtime_not_ready",
            ) from exc
        if not isinstance(payload, dict):
            raise OllamaRuntimeError(
                "Unexpected non-object JSON returned by Ollama /api/tags.",
                code="runtime_not_ready",
            )

        items: list[dict[str, Any]] = []
        for entry in payload.get("models") or []:
            if not isinstance(entry, dict):
                continue
            name = entry.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            details = entry.get("details") if isinstance(entry.get("details"), dict) else {}
            size = entry.get("size")
            items.append(
                {
                    "name": name.strip(),
                    "size_bytes": int(size) if isinstance(size, int) else None,
                    "quantization": details.get("quantization_level"),
                    "parameters": details.get("parameter_size"),
                    "family": details.get("family"),
                }
            )
        items.sort(key=lambda item: item["name"].lower())
        return items

    def register_handle(
        self,
        *,
        instance_id: str,
        runtime_id: str,
        model_id: str,
        endpoint: str,
        state: RuntimeState,
        started_at: datetime | None = None,
    ) -> RuntimeInstanceHandle:
        normalized = normalize_ollama_endpoint(endpoint)
        parsed = urlparse(normalized)
        handle = RuntimeInstanceHandle(
            instance_id=instance_id,
            runtime_id=runtime_id,
            model_id=model_id,
            pid=None,
            port=parsed.port or (443 if parsed.scheme == "https" else 80),
            host=parsed.hostname or "127.0.0.1",
            endpoint=normalized,
            log_path=self._logs_dir / f"ollama-{instance_id[:8]}.log",
            command_args=[],
            state=state,
            started_at=started_at or datetime.now(UTC),
        )
        with self._lock:
            self._handles[instance_id] = handle
        return handle

    def start(self, config: RuntimeLaunchConfig) -> RuntimeInstanceHandle:
        target = normalize_ollama_endpoint(config.endpoint or self._endpoint)
        available, version, detail = self._probe_version(target)
        if not available:
            raise OllamaRuntimeError(
                detail or f"Ollama is not reachable at {target}.",
                code="runtime_not_installed",
            )
        self._last_version = version

        model_name = (config.model_name or "").strip()
        if not model_name:
            raise OllamaRuntimeError(
                "Ollama model name is required.",
                code="invalid_ollama_model",
            )
        pulled = self.list_models(target)
        pulled_names = {item["name"] for item in pulled}
        if model_name not in pulled_names and f"{model_name}:latest" not in pulled_names:
            raise OllamaRuntimeError(
                f"Model '{model_name}' is not pulled in Ollama. "
                f"Run 'ollama pull {model_name}' first.",
                code="model_not_found",
            )

        return self.register_handle(
            instance_id=config.instance_id,
            runtime_id=config.runtime_id,
            model_id=config.model_id,
            endpoint=target,
            state=RuntimeState.READY,
        )

    def stop(self, instance_id: str, timeout_seconds: float = 10.0) -> bool:
        del timeout_seconds
        with self._lock:
            handle = self._handles.pop(instance_id, None)
        return handle is not None

    def health(self, instance_id: str) -> RuntimeHealth:
        with self._lock:
            handle = self._handles.get(instance_id)
        if handle is None:
            return RuntimeHealth(state=RuntimeState.STOPPED, detail="Not connected")
        available, _version, detail = self._probe_version(handle.endpoint)
        if available:
            handle.state = RuntimeState.READY
            return RuntimeHealth(
                state=RuntimeState.READY,
                http_status=200,
                detail="Connected to Ollama",
                port=handle.port,
            )
        handle.state = RuntimeState.UNHEALTHY
        return RuntimeHealth(
            state=RuntimeState.UNHEALTHY,
            detail=detail or "Ollama is unreachable",
            port=handle.port,
        )

    def get_endpoint(self, instance_id: str) -> str:
        with self._lock:
            handle = self._handles.get(instance_id)
        return handle.endpoint if handle is not None else self._endpoint

    def get_handle(self, instance_id: str) -> RuntimeInstanceHandle | None:
        with self._lock:
            return self._handles.get(instance_id)
