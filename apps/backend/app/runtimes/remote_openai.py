"""Remote OpenAI-compatible runtime adapter (Colab, Kaggle, Hugging Face, etc.)."""

from __future__ import annotations

import ipaddress
import logging
import socket
import threading
from datetime import UTC, datetime
from pathlib import Path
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

logger = logging.getLogger("chassis.runtime.remote_openai")

REMOTE_RUNTIME_TYPE = "remote_openai"
_MAX_ENDPOINT_LENGTH = 240
_BLOCKED_METADATA_HOSTS = {
    "metadata.google.internal",
    "metadata.goog",
    "metadata.azure.com",
    "instance-data",
}


def _check_blocked_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    if ip.is_link_local or ip.is_unspecified or ip.is_multicast:
        raise RemoteRuntimeError(
            "Link-local, unspecified, and multicast addresses are not allowed as remote runtimes.",
            code="invalid_endpoint",
        )


def _validate_remote_host(hostname: str) -> None:
    """Block cloud metadata, link-local, unspecified, and multicast targets.

    Loopback (127.0.0.1 / ::1) and private LAN hosts remain allowed so users can
    connect local OpenAI-compatible servers (such as LM Studio, vLLM, or Ollama).
    """
    lowered = hostname.strip().lower().rstrip(".")
    if lowered in _BLOCKED_METADATA_HOSTS:
        raise RemoteRuntimeError(
            "Cloud metadata endpoints are not allowed as remote runtimes.",
            code="invalid_endpoint",
        )
    try:
        ip = ipaddress.ip_address(lowered)
        _check_blocked_ip(ip)
        return
    except ValueError:
        pass
    try:
        packed = socket.inet_aton(lowered)
        ip = ipaddress.ip_address(socket.inet_ntoa(packed))
        _check_blocked_ip(ip)
        return
    except OSError:
        pass
    try:
        infos = socket.getaddrinfo(lowered, None, proto=socket.IPPROTO_TCP)
    except OSError:
        return
    for info in infos:
        sockaddr = info[4]
        if not sockaddr:
            continue
        addr_str = str(sockaddr[0]).split("%", 1)[0]
        try:
            _check_blocked_ip(ipaddress.ip_address(addr_str))
        except ValueError:
            continue


class RemoteRuntimeError(ChassisError):
    """Raised when a remote OpenAI-compatible endpoint cannot be used."""

    def __init__(self, message: str, code: str = "remote_runtime_error") -> None:
        super().__init__(message, code=code)


def normalize_remote_endpoint(raw: str) -> str:
    """Validate and normalize a remote base URL (accepts an optional trailing /v1)."""
    cleaned = raw.strip()
    if not cleaned:
        raise RemoteRuntimeError("Endpoint URL cannot be empty.", code="invalid_endpoint")
    if len(cleaned) > _MAX_ENDPOINT_LENGTH:
        raise RemoteRuntimeError(
            f"Endpoint URL must be {_MAX_ENDPOINT_LENGTH} characters or fewer.",
            code="invalid_endpoint",
        )
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise RemoteRuntimeError(
            "Endpoint must be a valid http:// or https:// URL.",
            code="invalid_endpoint",
        )
    _validate_remote_host(parsed.hostname)
    if parsed.username or parsed.password:
        raise RemoteRuntimeError(
            "Credentials must be supplied via the API key field, not embedded in the URL.",
            code="invalid_endpoint",
        )
    if parsed.query or parsed.fragment:
        raise RemoteRuntimeError(
            "Endpoint URL must not include query strings or fragments.",
            code="invalid_endpoint",
        )

    path = parsed.path.rstrip("/")
    if path.lower().endswith("/v1"):
        path = path[:-3].rstrip("/")
    normalized = f"{parsed.scheme}://{parsed.netloc}{path}"
    if len(normalized) > _MAX_ENDPOINT_LENGTH:
        raise RemoteRuntimeError(
            f"Endpoint URL must be {_MAX_ENDPOINT_LENGTH} characters or fewer.",
            code="invalid_endpoint",
        )
    return normalized


def _auth_headers(api_key: str | None) -> dict[str, str]:
    if not api_key:
        return {}
    return {"Authorization": f"Bearer {api_key}"}


class RemoteOpenAIAdapter(RuntimeAdapter):
    """Connects Chassis to an externally hosted OpenAI-compatible server.

    The adapter does not spawn or terminate cloud workers; it verifies reachability,
    tracks the endpoint/token, and injects upstream authentication for the gateway.
    """

    def __init__(self, logs_dir: Path | None = None) -> None:
        self.logs_dir = (logs_dir or Path("logs")) / "runtimes"
        self._lock = threading.Lock()
        self._handles: dict[str, RuntimeInstanceHandle] = {}
        self._secrets: dict[str, str] = {}

    def get_capabilities(self) -> RuntimeCapabilities:
        return RuntimeCapabilities(
            streaming=True,
            tool_calling=True,
            vision=False,
            reasoning=True,
            embeddings=False,
            cancellation=True,
            managed_lifecycle=False,
        )

    def detect(self) -> RuntimeInfo:
        return RuntimeInfo(
            name="remote_openai",
            type=REMOTE_RUNTIME_TYPE,
            available=False,
            version=None,
            backends=["remote"],
            capabilities=self.get_capabilities(),
        )

    def get_version(self) -> str:
        return "remote"

    def probe(self, endpoint: str, api_key: str | None = None) -> tuple[bool, int | None, str]:
        """Check whether an endpoint answers an authenticated GET /v1/models."""
        url = f"{endpoint}/v1/models"
        timeout = httpx.Timeout(connect=3.0, read=5.0, write=3.0, pool=3.0)
        try:
            response = httpx.get(url, headers=_auth_headers(api_key), timeout=timeout)
        except httpx.TimeoutException:
            return False, None, "Remote endpoint timed out."
        except httpx.RequestError as exc:
            return False, None, f"Remote endpoint is unreachable: {exc.__class__.__name__}"

        if response.status_code == 200:
            try:
                body = response.json()
            except ValueError:
                return False, 502, "Remote endpoint returned non-JSON from /v1/models."
            if not isinstance(body, dict) or not isinstance(body.get("data"), list):
                return False, 502, "Remote endpoint /v1/models response is missing a 'data' list."
            return True, 200, "ready"
        if response.status_code in (401, 403):
            return (
                False,
                response.status_code,
                "Remote endpoint rejected the API key.",
            )
        if response.status_code == 404:
            return (
                False,
                404,
                "Remote endpoint does not expose /v1/models. Confirm it is an "
                "OpenAI-compatible server.",
            )
        return (
            False,
            response.status_code,
            f"Remote endpoint returned HTTP {response.status_code}.",
        )

    def _raise_for_probe(self, endpoint: str, api_key: str | None) -> None:
        ok, status, detail = self.probe(endpoint, api_key)
        if ok:
            return
        if status in (401, 403):
            code = "remote_auth_failed"
        elif status is None:
            code = "remote_timeout" if "timed out" in detail.lower() else "remote_unreachable"
        else:
            code = "remote_http_error"
        raise RemoteRuntimeError(detail, code=code)

    def _append_log(self, instance_id: str, message: str) -> Path:
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        log_path = self.logs_dir / f"remote_openai-{instance_id}.log"
        stamp = datetime.now(UTC).isoformat()
        try:
            with log_path.open("a", encoding="utf-8") as fh:
                fh.write(f"{stamp} {message}\n")
        except OSError:
            pass
        return log_path

    def start(self, config: RuntimeLaunchConfig) -> RuntimeInstanceHandle:
        if not config.endpoint:
            raise RemoteRuntimeError(
                "Remote runtime has no endpoint configured.",
                code="invalid_endpoint",
            )
        endpoint = normalize_remote_endpoint(config.endpoint)
        self._raise_for_probe(endpoint, config.api_key)

        log_path = self._append_log(
            config.instance_id,
            f"Connected to remote endpoint {endpoint}"
            + (" (API key configured)" if config.api_key else ""),
        )
        handle = RuntimeInstanceHandle(
            instance_id=config.instance_id,
            runtime_id=config.runtime_id,
            model_id=config.model_id,
            pid=None,
            port=None,
            host=urlparse(endpoint).hostname or "",
            endpoint=endpoint,
            log_path=log_path,
            command_args=["remote", endpoint],
            state=RuntimeState.READY,
            started_at=datetime.now(UTC),
        )
        with self._lock:
            self._handles[config.instance_id] = handle
            if config.api_key:
                self._secrets[config.instance_id] = config.api_key
            else:
                self._secrets.pop(config.instance_id, None)
        logger.info(
            "Connected remote runtime instance=%s endpoint=%s",
            config.instance_id,
            endpoint,
        )
        return handle

    def restore(
        self,
        *,
        instance_id: str,
        runtime_id: str,
        model_id: str,
        endpoint: str,
        api_key: str | None,
    ) -> RuntimeInstanceHandle:
        """Rebuild an in-memory handle for a persisted remote instance after restart."""
        normalized = normalize_remote_endpoint(endpoint)
        log_path = self._append_log(
            instance_id,
            f"Reattached persisted remote endpoint {normalized}",
        )
        handle = RuntimeInstanceHandle(
            instance_id=instance_id,
            runtime_id=runtime_id,
            model_id=model_id,
            pid=None,
            port=None,
            host=urlparse(normalized).hostname or "",
            endpoint=normalized,
            log_path=log_path,
            command_args=["remote", normalized],
            state=RuntimeState.UNHEALTHY,
            started_at=datetime.now(UTC),
        )
        with self._lock:
            self._handles[instance_id] = handle
            if api_key:
                self._secrets[instance_id] = api_key
            else:
                self._secrets.pop(instance_id, None)
        return handle

    def stop(self, instance_id: str, timeout_seconds: float = 10.0) -> bool:
        with self._lock:
            handle = self._handles.pop(instance_id, None)
            self._secrets.pop(instance_id, None)
        if handle is None:
            return False
        handle.state = RuntimeState.STOPPED
        self._append_log(instance_id, "Disconnected from remote endpoint (worker not terminated)")
        return True

    def clear(self) -> None:
        with self._lock:
            self._handles.clear()
            self._secrets.clear()

    def health(self, instance_id: str) -> RuntimeHealth:
        with self._lock:
            handle = self._handles.get(instance_id)
            secret = self._secrets.get(instance_id)
        if handle is None:
            return RuntimeHealth(state=RuntimeState.STOPPED, detail="Instance not tracked")
        if handle.state == RuntimeState.STOPPED:
            return RuntimeHealth(state=RuntimeState.STOPPED, detail="Disconnected")

        ok, status, detail = self.probe(handle.endpoint, secret)
        if ok:
            handle.state = RuntimeState.READY
            handle.last_error = None
            return RuntimeHealth(
                state=RuntimeState.READY,
                http_status=status,
                detail="ready",
            )
        handle.state = RuntimeState.UNHEALTHY
        handle.last_error = detail
        return RuntimeHealth(
            state=RuntimeState.UNHEALTHY,
            http_status=status,
            detail=detail,
        )

    def get_endpoint(self, instance_id: str) -> str:
        with self._lock:
            handle = self._handles.get(instance_id)
        if handle is None:
            raise RemoteRuntimeError(
                f"Runtime instance '{instance_id}' not found",
                code="instance_not_found",
            )
        return handle.endpoint

    def get_handle(self, instance_id: str) -> RuntimeInstanceHandle | None:
        with self._lock:
            return self._handles.get(instance_id)

    def get_auth_token(self, instance_id: str) -> str | None:
        with self._lock:
            return self._secrets.get(instance_id)
