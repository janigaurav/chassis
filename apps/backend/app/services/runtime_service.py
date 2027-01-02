"""Runtime discovery, supervision, health polling, and log retrieval."""

from __future__ import annotations

import logging
import os
import socket
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import psutil
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.config import ChassisConfig
from app.core.exceptions import ChassisError
from app.models.model import Model
from app.models.runtime import Runtime, RuntimeInstance
from app.models.setting import Setting
from app.runtimes.base import (
    RuntimeAdapter,
    RuntimeInfo,
    RuntimeLaunchConfig,
    RuntimeState,
    format_http_endpoint,
)
from app.runtimes.llama_cpp import LlamaCppAdapter
from app.runtimes.ollama import OLLAMA_RUNTIME_TYPE, OllamaAdapter, normalize_ollama_endpoint
from app.runtimes.remote_openai import (
    REMOTE_RUNTIME_TYPE,
    RemoteOpenAIAdapter,
    normalize_remote_endpoint,
)
from app.services.model_service import find_sibling_mmproj
from app.services.preset_service import ModelRuntimeProfile, get_model_profile, save_model_profile

logger = logging.getLogger("chassis.runtime.service")

_ACTIVE_STATES = {
    RuntimeState.STARTING.value,
    RuntimeState.LOADING.value,
    RuntimeState.READY.value,
    RuntimeState.UNHEALTHY.value,
    RuntimeState.RESTARTING.value,
}


class RuntimeServiceError(ChassisError):
    """Raised on runtime lifecycle validation or execution errors."""

    def __init__(self, message: str, code: str = "runtime_service_error") -> None:
        super().__init__(message, code=code)


@dataclass
class StartRuntimeParams:
    model_id: str | None = None
    preset_name: str | None = None
    ctx_size: int | None = None
    n_gpu_layers: str | None = None
    parallel: int | None = None
    flash_attn: str | None = None
    cache_type_k: str | None = None
    cache_type_v: str | None = None
    device: str | None = None
    threads: int | None = None
    fit: str | None = None
    fit_target: int | None = None
    fit_ctx: int | None = None
    mmproj_offload: bool | None = None
    image_max_tokens: int | None = None
    reasoning: str | None = None
    embeddings: bool | None = None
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
    jinja: bool | None = None
    remote_model_name: str | None = None
    replace_active: bool = True
    save_profile: bool = False


def _find_available_port(host: str, start_port: int, attempts: int = 50) -> int:
    for candidate in range(start_port, start_port + attempts):
        try:
            addr_infos = socket.getaddrinfo(host, candidate, type=socket.SOCK_STREAM)
        except socket.gaierror:
            continue
        family, socktype, proto, _, sockaddr = addr_infos[0]
        with socket.socket(family, socktype, proto) as sock:
            if os.name == "nt":
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            else:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind(sockaddr)
                return candidate
            except OSError:
                continue
    raise RuntimeServiceError(
        f"No free port available starting at {start_port}",
        code="no_free_runtime_port",
    )


def _terminate_orphaned_llama_pid(
    pid: int | None,
    expected_model_path: Path | None = None,
) -> None:
    """Terminate a persisted llama-server PID only if it still runs our model."""
    if not pid or pid <= 0 or expected_model_path is None:
        return
    try:
        proc = psutil.Process(pid)
        proc_name = proc.name().lower()
        cmdline_parts = proc.cmdline()
    except psutil.Error:
        return

    cmdline = " ".join(cmdline_parts).lower()
    expected = os.path.normpath(str(expected_model_path)).lower()
    if "llama" not in proc_name and "llama-server" not in cmdline:
        return
    if expected and expected not in cmdline:
        return

    try:
        proc.terminate()
        proc.wait(timeout=2.0)
    except psutil.TimeoutExpired:
        try:
            proc.kill()
            proc.wait(timeout=2.0)
        except psutil.Error:
            pass
    except psutil.Error:
        pass


def _persisted_bool(value: Any, fallback: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in ("1", "true", "yes", "on"):
            return True
        if lowered in ("0", "false", "no", "off"):
            return False
    return fallback


def _persisted_int(value: Any, fallback: int) -> int:
    if isinstance(value, bool):
        return fallback
    try:
        return int(value)
    except (TypeError, ValueError):
        return fallback


MAX_RECOVERY_ATTEMPTS = 3
RECOVERY_BACKOFF_BASE_S = 2.0


@dataclass
class _RecoveryState:
    attempts: int = 0
    next_retry_at: float = 0.0
    last_reason: str | None = None


class RuntimeManager:
    """Coordinates runtime adapters with SQLite persistence."""

    def __init__(self, config: ChassisConfig) -> None:
        self.config = config
        self.llama_cpp = LlamaCppAdapter(
            configured_executable=config.runtimes.llama_cpp.executable,
            logs_dir=config.logs_dir,
        )
        self.ollama = OllamaAdapter(
            endpoint=config.runtimes.ollama.endpoint,
            logs_dir=config.logs_dir,
        )
        self.remote_openai = RemoteOpenAIAdapter(logs_dir=config.logs_dir)
        self._last_info: dict[str, RuntimeInfo] = {}
        self._recovery_by_runtime: dict[str, _RecoveryState] = {}
        self._user_stopped_instances: set[str] = set()
        self._locks_guard = threading.Lock()
        self._runtime_locks: dict[str, threading.RLock] = {}

    def _get_runtime_lock(self, runtime_id: str) -> threading.RLock:
        with self._locks_guard:
            lock = self._runtime_locks.get(runtime_id)
            if lock is None:
                lock = threading.RLock()
                self._runtime_locks[runtime_id] = lock
            return lock

    def _adapter_for(self, runtime_type: str) -> RuntimeAdapter:
        if runtime_type == "llama.cpp":
            return self.llama_cpp
        if runtime_type == OLLAMA_RUNTIME_TYPE:
            return self.ollama
        if runtime_type == REMOTE_RUNTIME_TYPE:
            return self.remote_openai
        raise RuntimeServiceError(
            f"Runtime type '{runtime_type}' is not supported.",
            code="unsupported_runtime",
        )

    def _get_persisted_setting(self, db: Session, key: str, fallback: Any) -> Any:
        row = db.get(Setting, key)
        if row is not None and row.value_json is not None:
            return row.value_json
        return fallback

    def _remote_secret(self, db: Session, runtime_id: str) -> str | None:
        row = db.get(Setting, f"runtime_secret.{runtime_id}")
        if row is not None and isinstance(row.value_json, str) and row.value_json:
            return row.value_json
        return None

    def _ensure_remote_handle(
        self,
        db: Session,
        instance: RuntimeInstance,
        runtime: Runtime,
    ) -> None:
        if runtime.type != REMOTE_RUNTIME_TYPE:
            return
        if instance.status not in _ACTIVE_STATES:
            return
        if self.remote_openai.get_handle(instance.id) is not None:
            return
        if not runtime.endpoint:
            return
        try:
            self.remote_openai.restore(
                instance_id=instance.id,
                runtime_id=runtime.id,
                model_id=instance.model_id,
                endpoint=runtime.endpoint,
                api_key=self._remote_secret(db, runtime.id),
            )
        except ChassisError as exc:
            logger.warning(
                "Could not reattach remote runtime instance=%s: %s",
                instance.id,
                exc.message,
            )

    def _set_runtime_secret(self, db: Session, runtime_id: str, api_key: str | None) -> None:
        key = f"runtime_secret.{runtime_id}"
        row = db.get(Setting, key)
        if api_key is None:
            return
        cleaned = api_key.strip()
        if not cleaned:
            if row is not None:
                db.delete(row)
            return
        if row is None:
            db.add(Setting(key=key, value_json=cleaned))
        else:
            row.value_json = cleaned

    def _ensure_ollama_handle(
        self,
        db: Session,
        instance: RuntimeInstance,
        runtime: Runtime | None = None,
    ) -> None:
        if self.ollama.get_handle(instance.id) is not None:
            return
        rt = runtime or db.get(Runtime, instance.runtime_id)
        endpoint = (instance.config_json or {}).get("endpoint") or (
            rt.endpoint if rt is not None else self.config.runtimes.ollama.endpoint
        )
        if not endpoint:
            return
        self.ollama.register_handle(
            instance_id=instance.id,
            runtime_id=instance.runtime_id,
            model_id=instance.model_id,
            endpoint=str(endpoint),
            state=RuntimeState(instance.status)
            if instance.status in RuntimeState._value2member_map_
            else RuntimeState.STOPPED,
            started_at=instance.started_at,
        )

    def get_instance_endpoint(self, db: Session, instance: RuntimeInstance) -> str | None:
        runtime = db.get(Runtime, instance.runtime_id)
        if runtime is None:
            return None
        if runtime.type == REMOTE_RUNTIME_TYPE:
            self._ensure_remote_handle(db, instance, runtime)
            handle = self.remote_openai.get_handle(instance.id)
            if instance.status in _ACTIVE_STATES and handle is not None:
                return handle.endpoint
            return runtime.endpoint
        if runtime.type == OLLAMA_RUNTIME_TYPE:
            self._ensure_ollama_handle(db, instance, runtime)
            handle = self.ollama.get_handle(instance.id)
            if handle is not None:
                return handle.endpoint
            return runtime.endpoint
        adapter = self._adapter_for(runtime.type)
        handle = adapter.get_handle(instance.id)
        return handle.endpoint if handle is not None else None

    def get_instance_auth_token(self, db: Session, instance: RuntimeInstance) -> str | None:
        runtime = db.get(Runtime, instance.runtime_id)
        if runtime is None or runtime.type != REMOTE_RUNTIME_TYPE:
            return None
        self._ensure_remote_handle(db, instance, runtime)
        token = self.remote_openai.get_auth_token(instance.id)
        if token is not None:
            return token
        if instance.status in _ACTIVE_STATES:
            return self._remote_secret(db, runtime.id)
        return None

    def register_remote_runtime(
        self,
        db: Session,
        *,
        name: str,
        endpoint: str,
        api_key: str | None = None,
    ) -> dict[str, Any]:
        """Create or update a remote OpenAI-compatible runtime and its API key."""
        cleaned_name = name.strip()
        if not cleaned_name or len(cleaned_name) > 128:
            raise RuntimeServiceError(
                "Runtime name must be between 1 and 128 characters.",
                code="invalid_runtime_name",
            )
        normalized = normalize_remote_endpoint(endpoint)
        existing = db.execute(
            select(Runtime).where(Runtime.name == cleaned_name)
        ).scalar_one_or_none()
        if existing is not None and existing.type != REMOTE_RUNTIME_TYPE:
            raise RuntimeServiceError(
                f"Runtime name '{cleaned_name}' is already used by a local runtime.",
                code="runtime_name_conflict",
            )

        if existing is None:
            runtime = Runtime(
                name=cleaned_name,
                type=REMOTE_RUNTIME_TYPE,
                version="remote",
                executable_path=None,
                endpoint=normalized,
                status=RuntimeState.DISCOVERED.value,
                managed=False,
            )
            db.add(runtime)
            db.flush()
        else:
            runtime = existing
            endpoint_changed = runtime.endpoint != normalized
            if endpoint_changed or api_key is not None:
                active_instances = db.execute(
                    select(RuntimeInstance).where(
                        RuntimeInstance.runtime_id == runtime.id,
                        RuntimeInstance.status.in_(_ACTIVE_STATES),
                    )
                ).scalars().all()
                for active in active_instances:
                    self.stop_instance(db, runtime.id, active.id)
            if endpoint_changed and api_key is None:
                # Never forward a previous host's API key to a newly configured endpoint.
                self._set_runtime_secret(db, runtime.id, "")
            runtime.endpoint = normalized
            runtime.status = RuntimeState.DISCOVERED.value

        self._set_runtime_secret(db, runtime.id, api_key)
        db.commit()
        db.refresh(runtime)
        item = self.get_runtime(db, runtime.id)
        if item is None:
            raise RuntimeServiceError("Failed to load remote runtime.", code="runtime_not_found")
        return item

    def delete_remote_runtime(self, db: Session, runtime_id: str) -> bool:
        runtime = db.get(Runtime, runtime_id)
        if runtime is None:
            return False
        if runtime.type != REMOTE_RUNTIME_TYPE:
            raise RuntimeServiceError(
                "Only remote runtimes can be deleted from the registry.",
                code="runtime_not_deletable",
            )
        active_instances = db.execute(
            select(RuntimeInstance).where(
                RuntimeInstance.runtime_id == runtime.id,
                RuntimeInstance.status.in_(_ACTIVE_STATES),
            )
        ).scalars().all()
        for active in active_instances:
            self.stop_instance(db, runtime.id, active.id)
        secret_row = db.get(Setting, f"runtime_secret.{runtime.id}")
        if secret_row is not None:
            db.delete(secret_row)
        db.delete(runtime)
        db.commit()
        return True

    def reconcile_orphaned_db_instances(self, db: Session) -> None:
        """Mark stale local instances stopped; reattach persisted remote instances."""
        rows = db.execute(
            select(RuntimeInstance).where(RuntimeInstance.status.in_(_ACTIVE_STATES))
        ).scalars().all()
        changed = False
        for row in rows:
            runtime = db.get(Runtime, row.runtime_id)
            if runtime is not None and runtime.type == REMOTE_RUNTIME_TYPE:
                if runtime.endpoint:
                    self._ensure_remote_handle(db, row, runtime)
                else:
                    row.status = RuntimeState.STOPPED.value
                    changed = True
                continue
            if self.llama_cpp.get_handle(row.id) is None:
                model = db.get(Model, row.model_id)
                expected_path = Path(model.local_path) if model and model.local_path else None
                _terminate_orphaned_llama_pid(row.pid, expected_path)
                row.status = RuntimeState.STOPPED.value
                changed = True
        if changed:
            db.commit()

    def detect_runtimes(self, db: Session) -> list[dict[str, Any]]:
        """Discover installed runtimes and upsert them into SQLite."""
        info = self.llama_cpp.detect()
        self._last_info["llama.cpp"] = info

        existing = db.execute(
            select(Runtime).where(Runtime.name == "llama.cpp")
        ).scalar_one_or_none()
        status_val = RuntimeState.DISCOVERED.value if info.available else "unavailable"

        if existing is None:
            runtime = Runtime(
                name="llama.cpp",
                type="llama.cpp",
                version=info.version,
                executable_path=info.executable_path,
                endpoint=None,
                status=status_val,
                managed=True,
            )
            db.add(runtime)
        else:
            existing.version = info.version
            existing.executable_path = info.executable_path
            existing.status = status_val
            runtime = existing

        db.commit()
        db.refresh(runtime)

        ollama_enabled = _persisted_bool(
            self._get_persisted_setting(
                db,
                "runtimes.ollama.enabled",
                self.config.runtimes.ollama.enabled,
            ),
            self.config.runtimes.ollama.enabled,
        )
        if ollama_enabled:
            ollama_endpoint = normalize_ollama_endpoint(
                str(
                    self._get_persisted_setting(
                        db,
                        "runtimes.ollama.endpoint",
                        self.config.runtimes.ollama.endpoint,
                    )
                )
            )
            self.ollama.set_endpoint(ollama_endpoint)
            ollama_info = self.ollama.detect()
            self._last_info["Ollama"] = ollama_info
            ollama_status = (
                RuntimeState.DISCOVERED.value if ollama_info.available else "unavailable"
            )
            existing_ollama = db.execute(
                select(Runtime).where(Runtime.type == OLLAMA_RUNTIME_TYPE)
            ).scalar_one_or_none()
            if existing_ollama is None:
                db.add(
                    Runtime(
                        name="Ollama",
                        type=OLLAMA_RUNTIME_TYPE,
                        version=ollama_info.version,
                        executable_path=None,
                        endpoint=ollama_endpoint,
                        status=ollama_status,
                        managed=False,
                    )
                )
            else:
                existing_ollama.version = ollama_info.version
                existing_ollama.endpoint = ollama_endpoint
                existing_ollama.status = ollama_status
            db.commit()

        return self.list_runtimes(db)

    def list_ollama_models(self, db: Session) -> dict[str, Any]:
        endpoint = normalize_ollama_endpoint(
            str(
                self._get_persisted_setting(
                    db,
                    "runtimes.ollama.endpoint",
                    self.config.runtimes.ollama.endpoint,
                )
            )
        )
        self.ollama.set_endpoint(endpoint)
        info = self.ollama.detect()
        if not info.available:
            return {"endpoint": endpoint, "available": False, "version": None, "models": []}
        return {
            "endpoint": endpoint,
            "available": True,
            "version": info.version,
            "models": self.ollama.list_models(endpoint),
        }

    def sync_ollama_models(self, db: Session) -> dict[str, Any]:
        payload = self.list_ollama_models(db)
        if not payload["available"]:
            raise RuntimeServiceError(
                f"Ollama is not reachable at {payload['endpoint']}.",
                code="runtime_not_installed",
            )
        synced: list[dict[str, Any]] = []
        for entry in payload["models"]:
            tag = entry["name"]
            existing = db.execute(
                select(Model).where(Model.provider == "ollama", Model.name == tag)
            ).scalar_one_or_none()
            if existing is None:
                row = Model(
                    name=tag,
                    provider="ollama",
                    repository=None,
                    filename=tag,
                    local_path=None,
                    format="Ollama",
                    quantization=entry.get("quantization"),
                    architecture=entry.get("family"),
                    parameters=entry.get("parameters"),
                    file_size_bytes=entry.get("size_bytes"),
                    download_status="completed",
                )
                db.add(row)
                db.flush()
                synced.append({"id": row.id, "name": row.name})
            else:
                existing.quantization = entry.get("quantization")
                existing.architecture = entry.get("family")
                existing.parameters = entry.get("parameters")
                existing.file_size_bytes = entry.get("size_bytes")
                existing.download_status = "completed"
                synced.append({"id": existing.id, "name": existing.name})
        db.commit()
        return {
            "endpoint": payload["endpoint"],
            "synced_count": len(synced),
            "models": synced,
        }

    def _get_runtime_info(self, runtime: Runtime) -> RuntimeInfo | None:
        if runtime.type == REMOTE_RUNTIME_TYPE:
            return RuntimeInfo(
                name=runtime.name,
                type=REMOTE_RUNTIME_TYPE,
                available=bool(runtime.endpoint),
                version=runtime.version,
                endpoint=runtime.endpoint,
                backends=["remote"],
            )
        cached = self._last_info.get(runtime.name)
        if cached is not None:
            return cached
        if runtime.type == "llama.cpp":
            info = self.llama_cpp.detect()
            self._last_info[runtime.name] = info
            return info
        if runtime.type == OLLAMA_RUNTIME_TYPE:
            info = self.ollama.detect()
            self._last_info[runtime.name] = info
            return info
        return None

    def _serialize_instance(
        self,
        db: Session,
        instance: RuntimeInstance,
        model_name: str | None = None,
    ) -> dict[str, Any]:
        runtime = db.get(Runtime, instance.runtime_id)
        endpoint = self.get_instance_endpoint(db, instance)
        if (
            endpoint is None
            and runtime is not None
            and runtime.type == "llama.cpp"
            and instance.port
        ):
            endpoint = format_http_endpoint(
                self.config.runtimes.llama_cpp.default_host,
                instance.port,
            )
        adapter = self._adapter_for(runtime.type) if runtime is not None else self.llama_cpp
        handle = adapter.get_handle(instance.id)
        return {
            "id": instance.id,
            "runtime_id": instance.runtime_id,
            "model_id": instance.model_id,
            "model_name": model_name,
            "pid": instance.pid,
            "port": instance.port,
            "endpoint": endpoint,
            "status": instance.status,
            "config": instance.config_json,
            "started_at": instance.started_at.isoformat() if instance.started_at else None,
            "last_health_check": (
                instance.last_health_check.isoformat() if instance.last_health_check else None
            ),
            "last_error": instance.last_error,
            "log_path": str(handle.log_path) if handle else None,
        }

    def list_runtimes(self, db: Session) -> list[dict[str, Any]]:
        runtimes = sorted(
            db.execute(select(Runtime)).scalars().all(),
            key=lambda rt: (
                0 if rt.type == "llama.cpp" else (1 if rt.type == OLLAMA_RUNTIME_TYPE else 2),
                rt.name.lower(),
            ),
        )
        if not runtimes:
            return []

        models_by_id = {m.id: m.name for m in db.execute(select(Model)).scalars().all()}
        result: list[dict[str, Any]] = []
        for rt in runtimes:
            active_instance = db.execute(
                select(RuntimeInstance)
                .where(
                    RuntimeInstance.runtime_id == rt.id,
                    RuntimeInstance.status.in_(_ACTIVE_STATES),
                )
                .order_by(desc(RuntimeInstance.started_at))
            ).scalars().first()
            instances = db.execute(
                select(RuntimeInstance)
                .where(RuntimeInstance.runtime_id == rt.id)
                .order_by(desc(RuntimeInstance.started_at))
                .limit(5)
            ).scalars().all()
            if active_instance is not None and all(
                inst.id != active_instance.id for inst in instances
            ):
                instances = [active_instance, *instances[:4]]
            if active_instance is not None:
                health = self._refresh_instance_health(db, active_instance)
                if health.get("instance_id") and health["instance_id"] != active_instance.id:
                    replacement = db.get(RuntimeInstance, health["instance_id"])
                    if replacement is not None:
                        active_instance = replacement
                        if all(inst.id != replacement.id for inst in instances):
                            instances = [replacement, *instances[:4]]

            info = self._get_runtime_info(rt)
            try:
                adapter_caps = self._adapter_for(rt.type).get_capabilities().to_dict()
            except RuntimeServiceError:
                adapter_caps = None
            result.append(
                {
                    "id": rt.id,
                    "name": rt.name,
                    "type": rt.type,
                    "version": rt.version,
                    "build": info.build if info else None,
                    "executable_path": rt.executable_path,
                    "endpoint": rt.endpoint,
                    "status": rt.status,
                    "managed": rt.managed,
                    "available": info.available if info else bool(rt.executable_path),
                    "devices": info.devices if info else [],
                    "backends": info.backends if info else ["cpu"],
                    "capabilities": (
                        info.capabilities.to_dict() if info is not None else adapter_caps
                    ),
                    "recovery": self._serialize_recovery(rt.id),
                    "active_instance": (
                        self._serialize_instance(
                            db,
                            active_instance,
                            models_by_id.get(active_instance.model_id),
                        )
                        if active_instance
                        else None
                    ),
                    "recent_instances": [
                        self._serialize_instance(db, inst, models_by_id.get(inst.model_id))
                        for inst in instances
                    ],
                }
            )
        return result

    def get_runtime(self, db: Session, runtime_id: str) -> dict[str, Any] | None:
        for item in self.list_runtimes(db):
            if item["id"] == runtime_id:
                return item
        return None

    def _serialize_recovery(self, runtime_id: str) -> dict[str, Any]:
        state = self._recovery_by_runtime.get(runtime_id)
        if state is None:
            return {
                "attempts": 0,
                "max_attempts": MAX_RECOVERY_ATTEMPTS,
                "exhausted": False,
                "retry_in_seconds": 0.0,
                "last_reason": None,
            }
        remaining = max(0.0, round(state.next_retry_at - time.monotonic(), 2))
        return {
            "attempts": state.attempts,
            "max_attempts": MAX_RECOVERY_ATTEMPTS,
            "exhausted": state.attempts >= MAX_RECOVERY_ATTEMPTS,
            "retry_in_seconds": remaining,
            "last_reason": state.last_reason,
        }

    def _build_restart_params(self, previous: RuntimeInstance) -> StartRuntimeParams:
        cfg = previous.config_json or {}
        return StartRuntimeParams(
            model_id=previous.model_id,
            preset_name=cfg.get("preset_name"),
            ctx_size=cfg.get("ctx_size"),
            n_gpu_layers=cfg.get("n_gpu_layers"),
            parallel=cfg.get("parallel"),
            flash_attn=cfg.get("flash_attn"),
            cache_type_k=cfg.get("cache_type_k"),
            cache_type_v=cfg.get("cache_type_v"),
            device=cfg.get("device"),
            threads=cfg.get("threads"),
            fit=cfg.get("fit"),
            fit_target=cfg.get("fit_target"),
            fit_ctx=cfg.get("fit_ctx"),
            mmproj_offload=cfg.get("mmproj_offload"),
            image_max_tokens=cfg.get("image_max_tokens"),
            reasoning=cfg.get("reasoning"),
            embeddings=cfg.get("embeddings"),
            pooling=cfg.get("pooling"),
            temp=cfg.get("temp"),
            top_p=cfg.get("top_p"),
            top_k=cfg.get("top_k"),
            min_p=cfg.get("min_p"),
            presence_penalty=cfg.get("presence_penalty"),
            repeat_penalty=cfg.get("repeat_penalty"),
            spec_type=cfg.get("spec_type"),
            spec_ngram_mod_n_match=cfg.get("spec_ngram_mod_n_match"),
            spec_ngram_mod_n_min=cfg.get("spec_ngram_mod_n_min"),
            spec_ngram_mod_n_max=cfg.get("spec_ngram_mod_n_max"),
            jinja=cfg.get("jinja"),
            remote_model_name=cfg.get("remote_model_name"),
            replace_active=True,
        )

    def _maybe_recover_instance(
        self,
        db: Session,
        instance: RuntimeInstance,
        reason: str | None,
    ) -> dict[str, Any] | None:
        with self._get_runtime_lock(instance.runtime_id):
            if instance.id in self._user_stopped_instances:
                return None

            state = self._recovery_by_runtime.setdefault(instance.runtime_id, _RecoveryState())
            if state.attempts >= MAX_RECOVERY_ATTEMPTS:
                base_err = reason or instance.last_error or "Process crashed"
                instance.last_error = (
                    f"Auto-recovery exhausted after {MAX_RECOVERY_ATTEMPTS} attempts: {base_err}"
                )
                db.commit()
                return None

            now = time.monotonic()
            if now < state.next_retry_at:
                instance.status = RuntimeState.RESTARTING.value
                db.commit()
                return None

            state.attempts += 1
            backoff_s = RECOVERY_BACKOFF_BASE_S * (2 ** (state.attempts - 1))
            state.next_retry_at = now + backoff_s
            state.last_reason = reason
            logger.warning(
                "Auto-recovering crashed llama.cpp instance=%s (attempt %d/%d, next backoff %.1fs)",
                instance.id,
                state.attempts,
                MAX_RECOVERY_ATTEMPTS,
                backoff_s,
            )
            try:
                params = self._build_restart_params(instance)
                return self.start_instance(db, instance.runtime_id, params, reset_recovery=False)
            except ChassisError as exc:
                instance.last_error = (
                    f"Auto-recovery attempt {state.attempts}/{MAX_RECOVERY_ATTEMPTS} "
                    f"failed: {exc.message}"
                )
                db.commit()
                return None

    def _refresh_instance_health(self, db: Session, instance: RuntimeInstance) -> dict[str, Any]:
        runtime = db.get(Runtime, instance.runtime_id)
        runtime_type = runtime.type if runtime is not None else "llama.cpp"
        if runtime is not None and runtime.type == REMOTE_RUNTIME_TYPE:
            self._ensure_remote_handle(db, instance, runtime)
        elif runtime is not None and runtime.type == OLLAMA_RUNTIME_TYPE:
            self._ensure_ollama_handle(db, instance, runtime)
        try:
            adapter = self._adapter_for(runtime_type)
        except RuntimeServiceError:
            return {
                "instance_id": instance.id,
                "state": instance.status,
                "http_status": None,
                "detail": f"Unsupported runtime type '{runtime_type}'",
                "pid": instance.pid,
                "port": instance.port,
                "exit_code": None,
            }
        previous_status = instance.status
        health = adapter.health(instance.id)
        instance.status = health.state.value
        instance.last_health_check = datetime.now(UTC)
        if health.detail and health.state in (RuntimeState.FAILED, RuntimeState.UNHEALTHY):
            instance.last_error = health.detail
        db.commit()
        db.refresh(instance)

        if health.state == RuntimeState.READY:
            self._recovery_by_runtime.pop(instance.runtime_id, None)
        elif (
            runtime_type == "llama.cpp"
            and health.state == RuntimeState.FAILED
            and previous_status in _ACTIVE_STATES
        ):
            recovered = self._maybe_recover_instance(db, instance, health.detail)
            if recovered is not None:
                return {
                    "instance_id": recovered["id"],
                    "state": RuntimeState.RESTARTING.value,
                    "http_status": None,
                    "detail": (
                        f"Auto-recovered crashed instance "
                        f"(attempt {self._recovery_by_runtime[instance.runtime_id].attempts}"
                        f"/{MAX_RECOVERY_ATTEMPTS})"
                    ),
                    "pid": recovered["pid"],
                    "port": recovered["port"],
                    "exit_code": health.exit_code,
                    "recovery": self._serialize_recovery(instance.runtime_id),
                }

        return {
            "instance_id": instance.id,
            "state": health.state.value,
            "http_status": health.http_status,
            "detail": health.detail,
            "pid": health.pid,
            "port": health.port,
            "exit_code": health.exit_code,
        }

    def start_instance(
        self,
        db: Session,
        runtime_id: str,
        params: StartRuntimeParams,
        reset_recovery: bool = True,
    ) -> dict[str, Any]:
        with self._get_runtime_lock(runtime_id):
            return self._start_instance_unlocked(
                db,
                runtime_id,
                params,
                reset_recovery=reset_recovery,
            )

    def _start_instance_unlocked(
        self,
        db: Session,
        runtime_id: str,
        params: StartRuntimeParams,
        reset_recovery: bool = True,
    ) -> dict[str, Any]:
        if reset_recovery:
            self._recovery_by_runtime.pop(runtime_id, None)
        runtime = db.get(Runtime, runtime_id)
        if runtime is None:
            raise RuntimeServiceError(f"Runtime '{runtime_id}' not found", code="runtime_not_found")
        if runtime.type == REMOTE_RUNTIME_TYPE:
            return self._start_remote_instance(db, runtime, params)
        if runtime.type == OLLAMA_RUNTIME_TYPE:
            return self._start_ollama_instance(db, runtime, params)
        if runtime.type != "llama.cpp":
            raise RuntimeServiceError(
                f"Runtime type '{runtime.type}' is not supported.",
                code="unsupported_runtime",
            )
        llama_enabled = _persisted_bool(
            self._get_persisted_setting(
                db, "runtimes.llama_cpp.enabled", self.config.runtimes.llama_cpp.enabled
            ),
            self.config.runtimes.llama_cpp.enabled,
        )
        if not llama_enabled:
            raise RuntimeServiceError(
                "llama.cpp runtime is currently disabled in settings.",
                code="runtime_disabled",
            )

        if not params.model_id:
            raise RuntimeServiceError(
                "Model ID is required for llama.cpp.",
                code="model_id_required",
            )
        model = db.get(Model, params.model_id)
        if model is None:
            raise RuntimeServiceError(
                f"Model '{params.model_id}' not found",
                code="model_not_found",
            )
        if not model.local_path:
            raise RuntimeServiceError("Model has no local file path", code="model_path_missing")
        model_path = Path(model.local_path)
        if not model_path.is_file():
            raise RuntimeServiceError(
                f"Model file no longer exists on disk: {model_path}",
                code="model_file_missing",
            )

        active_instances = db.execute(
            select(RuntimeInstance).where(
                RuntimeInstance.runtime_id == runtime.id,
                RuntimeInstance.status.in_(_ACTIVE_STATES),
            )
        ).scalars().all()

        if active_instances:
            if not params.replace_active:
                raise RuntimeServiceError(
                    "Another llama.cpp instance is already running. Stop it first.",
                    code="runtime_already_active",
                )
            for active in active_instances:
                self.stop_instance(db, runtime.id, active.id)

        profile: dict[str, Any] = {}
        if params.preset_name:
            preset_row = db.get(Setting, f"llama_preset.{params.preset_name}")
            if preset_row is None or not isinstance(preset_row.value_json, dict):
                raise RuntimeServiceError(
                    f"Preset '{params.preset_name}' not found.",
                    code="preset_not_found",
                )
            profile = dict(preset_row.value_json.get("profile") or {})
        if not profile:
            profile = get_model_profile(db, model.id)

        default_ctx = _persisted_int(
            self._get_persisted_setting(
                db, "defaults.context_length", self.config.defaults.context_length
            ),
            self.config.defaults.context_length,
        )
        default_parallel = _persisted_int(
            self._get_persisted_setting(
                db, "defaults.parallel_slots", self.config.defaults.parallel_slots
            ),
            self.config.defaults.parallel_slots,
        )

        host = self.config.runtimes.llama_cpp.default_host
        port = _find_available_port(host, self.config.runtimes.llama_cpp.port_range_start)
        ctx_size = (
            params.ctx_size
            or profile.get("ctx_size")
            or model.context_length
            or default_ctx
        )
        parallel = params.parallel or profile.get("parallel") or default_parallel
        device = (
            params.device
            or profile.get("device")
            or self.config.runtimes.llama_cpp.default_device
        )
        n_gpu_layers = str(params.n_gpu_layers or profile.get("n_gpu_layers") or "auto")
        flash_attn = str(params.flash_attn or profile.get("flash_attn") or "auto")
        cache_type_k = params.cache_type_k or profile.get("cache_type_k") or "q8_0"
        cache_type_v = params.cache_type_v or profile.get("cache_type_v") or "q8_0"
        threads = params.threads if params.threads is not None else profile.get("threads")
        fit = params.fit or profile.get("fit") or "on"
        fit_target = (
            params.fit_target if params.fit_target is not None else profile.get("fit_target")
        )
        fit_ctx = params.fit_ctx if params.fit_ctx is not None else profile.get("fit_ctx")
        mmproj_offload = (
            params.mmproj_offload
            if params.mmproj_offload is not None
            else profile.get("mmproj_offload")
        )
        image_max_tokens = (
            params.image_max_tokens
            if params.image_max_tokens is not None
            else profile.get("image_max_tokens")
        )
        reasoning = params.reasoning or profile.get("reasoning")
        embeddings = bool(
            params.embeddings
            if params.embeddings is not None
            else profile.get("embeddings", False)
        )
        pooling = params.pooling or profile.get("pooling")
        temp = params.temp if params.temp is not None else profile.get("temp")
        top_p = params.top_p if params.top_p is not None else profile.get("top_p")
        top_k = params.top_k if params.top_k is not None else profile.get("top_k")
        min_p = params.min_p if params.min_p is not None else profile.get("min_p")
        presence_penalty = (
            params.presence_penalty
            if params.presence_penalty is not None
            else profile.get("presence_penalty")
        )
        repeat_penalty = (
            params.repeat_penalty
            if params.repeat_penalty is not None
            else profile.get("repeat_penalty")
        )
        spec_type = params.spec_type or profile.get("spec_type")
        spec_ngram_match = (
            params.spec_ngram_mod_n_match
            if params.spec_ngram_mod_n_match is not None
            else profile.get("spec_ngram_mod_n_match")
        )
        spec_ngram_min = (
            params.spec_ngram_mod_n_min
            if params.spec_ngram_mod_n_min is not None
            else profile.get("spec_ngram_mod_n_min")
        )
        spec_ngram_max = (
            params.spec_ngram_mod_n_max
            if params.spec_ngram_mod_n_max is not None
            else profile.get("spec_ngram_mod_n_max")
        )
        jinja = bool(
            params.jinja if params.jinja is not None else profile.get("jinja", True)
        )
        mmproj_path = find_sibling_mmproj(model_path)

        instance_id = str(uuid4())
        launch_cfg = RuntimeLaunchConfig(
            instance_id=instance_id,
            runtime_id=runtime.id,
            model_id=model.id,
            model_path=model_path,
            mmproj_path=mmproj_path,
            host=host,
            port=port,
            ctx_size=ctx_size,
            n_gpu_layers=n_gpu_layers,
            parallel=parallel,
            flash_attn=flash_attn,
            cache_type_k=cache_type_k,
            cache_type_v=cache_type_v,
            device=device,
            threads=threads,
            fit=fit,
            fit_target=fit_target,
            fit_ctx=fit_ctx,
            jinja=jinja,
            mmproj_offload=mmproj_offload,
            image_max_tokens=image_max_tokens,
            reasoning=reasoning,
            embeddings=embeddings,
            pooling=pooling,
            temp=temp,
            top_p=top_p,
            top_k=top_k,
            min_p=min_p,
            presence_penalty=presence_penalty,
            repeat_penalty=repeat_penalty,
            spec_type=spec_type,
            spec_ngram_mod_n_match=spec_ngram_match,
            spec_ngram_mod_n_min=spec_ngram_min,
            spec_ngram_mod_n_max=spec_ngram_max,
        )

        config_snapshot = {
            "preset_name": params.preset_name or profile.get("preset_name"),
            "ctx_size": ctx_size,
            "n_gpu_layers": n_gpu_layers,
            "parallel": parallel,
            "flash_attn": flash_attn,
            "cache_type_k": cache_type_k,
            "cache_type_v": cache_type_v,
            "device": device,
            "threads": threads,
            "fit": fit,
            "fit_target": fit_target,
            "fit_ctx": fit_ctx,
            "jinja": jinja,
            "mmproj_path": str(mmproj_path) if mmproj_path else None,
            "mmproj_offload": mmproj_offload,
            "image_max_tokens": image_max_tokens,
            "reasoning": reasoning,
            "embeddings": embeddings,
            "pooling": pooling,
            "temp": temp,
            "top_p": top_p,
            "top_k": top_k,
            "min_p": min_p,
            "presence_penalty": presence_penalty,
            "repeat_penalty": repeat_penalty,
            "spec_type": spec_type,
            "spec_ngram_mod_n_match": spec_ngram_match,
            "spec_ngram_mod_n_min": spec_ngram_min,
            "spec_ngram_mod_n_max": spec_ngram_max,
        }

        if params.save_profile:
            merged_profile = dict(profile)
            for key, val in config_snapshot.items():
                if key != "mmproj_path" and val is not None:
                    merged_profile[key] = val
            save_model_profile(db, model.id, ModelRuntimeProfile(**merged_profile))

        instance = RuntimeInstance(
            id=instance_id,
            runtime_id=runtime.id,
            model_id=model.id,
            status=RuntimeState.STARTING.value,
            config_json=config_snapshot,
        )
        db.add(instance)
        db.commit()

        try:
            handle = self.llama_cpp.start(launch_cfg)
        except ChassisError as exc:
            instance.status = RuntimeState.FAILED.value
            instance.last_error = exc.message
            db.commit()
            raise

        instance.pid = handle.pid
        instance.port = handle.port
        instance.started_at = handle.started_at
        instance.status = handle.state.value
        db.commit()
        db.refresh(instance)

        return self._serialize_instance(db, instance, model.name)

    def _resolve_or_register_remote_model(
        self,
        db: Session,
        runtime: Runtime,
        params: StartRuntimeParams,
    ) -> tuple[Model, str]:
        if params.model_id:
            model = db.get(Model, params.model_id)
            if model is None:
                raise RuntimeServiceError(
                    f"Model '{params.model_id}' not found",
                    code="model_not_found",
                )
            remote_model_name = (params.remote_model_name or model.name).strip()
            if not remote_model_name or len(remote_model_name) > 255:
                raise RuntimeServiceError(
                    "Remote model name must be between 1 and 255 characters.",
                    code="invalid_remote_model",
                )
            return model, remote_model_name

        remote_model_name = (params.remote_model_name or "").strip()
        if not remote_model_name or len(remote_model_name) > 255:
            raise RuntimeServiceError(
                "Provide either model_id or a remote_model_name (1 to 255 characters).",
                code="invalid_remote_model",
            )
        existing = (
            db.execute(
                select(Model).where(
                    Model.provider == REMOTE_RUNTIME_TYPE,
                    Model.repository == runtime.name,
                    Model.name == remote_model_name,
                )
            )
            .scalars()
            .first()
        )
        if existing is not None:
            return existing, remote_model_name

        created = Model(
            name=remote_model_name,
            provider=REMOTE_RUNTIME_TYPE,
            repository=runtime.name,
            filename=None,
            local_path=None,
            format="OpenAI",
            download_status="completed",
        )
        db.add(created)
        db.flush()
        return created, remote_model_name

    def _start_remote_instance(
        self,
        db: Session,
        runtime: Runtime,
        params: StartRuntimeParams,
    ) -> dict[str, Any]:
        if not runtime.endpoint:
            raise RuntimeServiceError(
                "Remote runtime has no endpoint configured.",
                code="invalid_endpoint",
            )
        model, remote_model_name = self._resolve_or_register_remote_model(db, runtime, params)

        active_instances = db.execute(
            select(RuntimeInstance).where(
                RuntimeInstance.runtime_id == runtime.id,
                RuntimeInstance.status.in_(_ACTIVE_STATES),
            )
        ).scalars().all()
        if active_instances:
            if not params.replace_active:
                raise RuntimeServiceError(
                    "Another instance is already active on this remote runtime. Stop it first.",
                    code="runtime_already_active",
                )
            for active in active_instances:
                self.stop_instance(db, runtime.id, active.id)

        instance_id = str(uuid4())
        config_snapshot = {
            "preset_name": params.preset_name,
            "remote_model_name": remote_model_name,
            "endpoint": runtime.endpoint,
        }
        launch_cfg = RuntimeLaunchConfig(
            instance_id=instance_id,
            runtime_id=runtime.id,
            model_id=model.id,
            model_path=Path(model.local_path) if model.local_path else None,
            host="",
            port=0,
            endpoint=runtime.endpoint,
            api_key=self._remote_secret(db, runtime.id),
            model_name=remote_model_name,
        )
        instance = RuntimeInstance(
            id=instance_id,
            runtime_id=runtime.id,
            model_id=model.id,
            status=RuntimeState.STARTING.value,
            config_json=config_snapshot,
        )
        db.add(instance)
        db.commit()

        try:
            handle = self.remote_openai.start(launch_cfg)
        except ChassisError as exc:
            instance.status = RuntimeState.FAILED.value
            instance.last_error = exc.message
            db.commit()
            raise

        instance.started_at = handle.started_at
        instance.status = handle.state.value
        instance.last_error = None
        db.commit()
        db.refresh(instance)
        return self._serialize_instance(db, instance, model.name)

    def _start_ollama_instance(
        self,
        db: Session,
        runtime: Runtime,
        params: StartRuntimeParams,
    ) -> dict[str, Any]:
        endpoint = normalize_ollama_endpoint(
            runtime.endpoint or self.config.runtimes.ollama.endpoint
        )
        if not params.model_id:
            raise RuntimeServiceError(
                "Model ID is required for Ollama.",
                code="model_id_required",
            )
        model = db.get(Model, params.model_id)
        if model is None:
            raise RuntimeServiceError(
                f"Model '{params.model_id}' not found",
                code="model_not_found",
            )
        target_name = (params.remote_model_name or model.name).strip()
        active_instances = db.execute(
            select(RuntimeInstance).where(
                RuntimeInstance.runtime_id == runtime.id,
                RuntimeInstance.status.in_(_ACTIVE_STATES),
            )
        ).scalars().all()
        if active_instances:
            if not params.replace_active:
                raise RuntimeServiceError(
                    "Another instance is already active on Ollama. Stop it first.",
                    code="runtime_already_active",
                )
            for active in active_instances:
                self.stop_instance(db, runtime.id, active.id)

        instance_id = str(uuid4())
        config_snapshot = {
            "preset_name": params.preset_name,
            "remote_model_name": target_name,
            "endpoint": endpoint,
        }
        launch_cfg = RuntimeLaunchConfig(
            instance_id=instance_id,
            runtime_id=runtime.id,
            model_id=model.id,
            model_path=None,
            host="",
            port=0,
            endpoint=endpoint,
            model_name=target_name,
        )
        instance = RuntimeInstance(
            id=instance_id,
            runtime_id=runtime.id,
            model_id=model.id,
            status=RuntimeState.STARTING.value,
            config_json=config_snapshot,
        )
        db.add(instance)
        db.commit()

        try:
            handle = self.ollama.start(launch_cfg)
        except ChassisError as exc:
            instance.status = RuntimeState.FAILED.value
            instance.last_error = exc.message
            db.commit()
            raise

        instance.started_at = handle.started_at
        instance.status = handle.state.value
        instance.last_error = None
        db.commit()
        db.refresh(instance)
        return self._serialize_instance(db, instance, model.name)

    def _resolve_target_instance(
        self,
        db: Session,
        runtime_id: str,
        instance_id: str | None = None,
        active_only: bool = False,
    ) -> RuntimeInstance:
        runtime = db.get(Runtime, runtime_id)
        if runtime is None:
            raise RuntimeServiceError(f"Runtime '{runtime_id}' not found", code="runtime_not_found")

        if instance_id:
            instance = db.get(RuntimeInstance, instance_id)
            if instance is None or instance.runtime_id != runtime_id:
                raise RuntimeServiceError(
                    f"Runtime instance '{instance_id}' not found",
                    code="instance_not_found",
                )
            return instance

        query = select(RuntimeInstance).where(RuntimeInstance.runtime_id == runtime_id)
        if active_only:
            query = query.where(RuntimeInstance.status.in_(_ACTIVE_STATES))
        instance = db.execute(query.order_by(desc(RuntimeInstance.started_at))).scalars().first()
        if instance is None:
            raise RuntimeServiceError(
                "No matching runtime instance found.",
                code="instance_not_found",
            )
        return instance

    def stop_instance(
        self,
        db: Session,
        runtime_id: str,
        instance_id: str | None = None,
    ) -> dict[str, Any]:
        with self._get_runtime_lock(runtime_id):
            instance = self._resolve_target_instance(
                db, runtime_id, instance_id=instance_id, active_only=instance_id is None
            )
            self._user_stopped_instances.add(instance.id)
            self._recovery_by_runtime.pop(instance.runtime_id, None)
            runtime = db.get(Runtime, instance.runtime_id)
            if runtime is not None:
                adapter = self._adapter_for(runtime.type)
                adapter.stop(
                    instance.id,
                    timeout_seconds=self.config.runtimes.llama_cpp.shutdown_timeout_seconds,
                )
            instance.status = RuntimeState.STOPPED.value
            db.commit()
            db.refresh(instance)
            model = db.get(Model, instance.model_id)
            return self._serialize_instance(db, instance, model.name if model else None)

    def restart_instance(
        self,
        db: Session,
        runtime_id: str,
        instance_id: str | None = None,
    ) -> dict[str, Any]:
        with self._get_runtime_lock(runtime_id):
            previous = self._resolve_target_instance(
                db, runtime_id, instance_id=instance_id, active_only=False
            )
            if previous.status in _ACTIVE_STATES:
                self.stop_instance(db, runtime_id, previous.id)

            params = self._build_restart_params(previous)
            return self.start_instance(db, runtime_id, params)

    def check_health(
        self,
        db: Session,
        runtime_id: str,
        instance_id: str | None = None,
    ) -> dict[str, Any]:
        instance = self._resolve_target_instance(
            db, runtime_id, instance_id=instance_id, active_only=False
        )
        return self._refresh_instance_health(db, instance)

    def resolve_log_target(
        self,
        db: Session,
        runtime_id: str,
        instance_id: str | None = None,
    ) -> tuple[str, Path]:
        """Resolve the `(instance_id, log_path)` pair for a runtime log query."""
        instance = self._resolve_target_instance(
            db, runtime_id, instance_id=instance_id, active_only=False
        )
        runtime = db.get(Runtime, instance.runtime_id)
        runtime_type = runtime.type if runtime is not None else "llama.cpp"
        try:
            adapter = self._adapter_for(runtime_type)
        except RuntimeServiceError:
            adapter = self.llama_cpp
        handle = adapter.get_handle(instance.id)
        if runtime_type == REMOTE_RUNTIME_TYPE:
            fallback_name = f"remote_openai-{instance.id}.log"
        elif runtime_type == OLLAMA_RUNTIME_TYPE:
            fallback_name = f"ollama-{instance.id[:8]}.log"
        else:
            fallback_name = f"llama_cpp-{instance.id}.log"
        log_path = (
            handle.log_path
            if handle is not None
            else (self.config.logs_dir / "runtimes" / fallback_name)
        )
        return instance.id, log_path

    def read_logs(
        self,
        db: Session,
        runtime_id: str,
        instance_id: str | None = None,
        lines: int = 100,
    ) -> dict[str, Any]:
        resolved_instance_id, log_path = self.resolve_log_target(
            db, runtime_id=runtime_id, instance_id=instance_id
        )
        if not log_path.is_file():
            return {"instance_id": resolved_instance_id, "log_path": str(log_path), "lines": []}

        all_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        clamped = max(1, min(lines, 1000))
        return {
            "instance_id": resolved_instance_id,
            "log_path": str(log_path),
            "lines": all_lines[-clamped:],
        }

    def test_completion(
        self,
        db: Session,
        runtime_id: str,
        prompt: str,
        max_tokens: int = 64,
    ) -> dict[str, Any]:
        """Run a direct non-streaming completion probe against the ready runtime."""
        instance = self._resolve_target_instance(db, runtime_id, active_only=True)
        health = self._refresh_instance_health(db, instance)
        if health["state"] != RuntimeState.READY.value:
            raise RuntimeServiceError(
                f"Runtime instance is '{health['state']}', not ready.",
                code="runtime_not_ready",
            )

        runtime = db.get(Runtime, instance.runtime_id)
        runtime_type = runtime.type if runtime is not None else "llama.cpp"
        endpoint = self.get_instance_endpoint(db, instance)
        if endpoint is None:
            raise RuntimeServiceError(
                "Runtime endpoint is unavailable.",
                code="runtime_unavailable",
            )
        token = self.get_instance_auth_token(db, instance)
        headers = {"Authorization": f"Bearer {token}"} if token else None
        probe_payload: dict[str, Any] = {
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": 0.2,
            "stream": False,
        }
        if runtime_type in ("llama.cpp", REMOTE_RUNTIME_TYPE):
            # Thinking models (for example Qwen3.5) otherwise spend the whole
            # probe token budget on reasoning_content and return empty content.
            probe_payload["chat_template_kwargs"] = {"enable_thinking": False}
        remote_model_name = (instance.config_json or {}).get("remote_model_name")
        if runtime_type in (REMOTE_RUNTIME_TYPE, OLLAMA_RUNTIME_TYPE):
            model = db.get(Model, instance.model_id)
            probe_payload["model"] = remote_model_name or (model.name if model else "default")
        try:
            response = httpx.post(
                f"{endpoint}/v1/chat/completions",
                json=probe_payload,
                headers=headers,
                timeout=60.0,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Completion probe failed for instance=%s: %s", instance.id, exc)
            raise RuntimeServiceError(
                "Completion request to the runtime failed.",
                code="completion_probe_failed",
            ) from exc

        payload = response.json()
        choices = payload.get("choices") or []
        content = ""
        if choices:
            message = choices[0].get("message") or {}
            content = (message.get("content") or "").strip()
            if not content:
                content = (message.get("reasoning_content") or "").strip()
        return {
            "instance_id": instance.id,
            "model_id": instance.model_id,
            "content": content,
            "usage": payload.get("usage"),
        }

    def shutdown(self) -> None:
        self.llama_cpp.stop_all(
            timeout_seconds=self.config.runtimes.llama_cpp.shutdown_timeout_seconds
        )
        self.remote_openai.clear()
