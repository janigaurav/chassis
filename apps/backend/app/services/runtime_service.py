"""Runtime discovery, supervision, health polling, and log retrieval."""

from __future__ import annotations

import logging
import socket
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.config import ChassisConfig
from app.core.exceptions import ChassisError
from app.models.model import Model
from app.models.runtime import Runtime, RuntimeInstance
from app.models.setting import Setting
from app.runtimes.base import RuntimeInfo, RuntimeLaunchConfig, RuntimeState
from app.runtimes.llama_cpp import LlamaCppAdapter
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
    model_id: str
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
    replace_active: bool = True
    save_profile: bool = False


def _find_available_port(host: str, start_port: int, attempts: int = 50) -> int:
    for candidate in range(start_port, start_port + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((host, candidate))
                return candidate
            except OSError:
                continue
    raise RuntimeServiceError(
        f"No free port available starting at {start_port}",
        code="no_free_runtime_port",
    )


class RuntimeManager:
    """Coordinates runtime adapters with SQLite persistence."""

    def __init__(self, config: ChassisConfig) -> None:
        self.config = config
        self.llama_cpp = LlamaCppAdapter(
            configured_executable=config.runtimes.llama_cpp.executable,
            logs_dir=config.logs_dir,
        )
        self._last_info: dict[str, RuntimeInfo] = {}

    def reconcile_orphaned_db_instances(self, db: Session) -> None:
        """Mark stale DB instances from previous runs as stopped on startup."""
        rows = db.execute(
            select(RuntimeInstance).where(RuntimeInstance.status.in_(_ACTIVE_STATES))
        ).scalars().all()
        changed = False
        for row in rows:
            if self.llama_cpp.get_handle(row.id) is None:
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
        return self.list_runtimes(db)

    def _get_runtime_info(self, runtime_name: str) -> RuntimeInfo | None:
        cached = self._last_info.get(runtime_name)
        if cached is not None:
            return cached
        if runtime_name == "llama.cpp":
            info = self.llama_cpp.detect()
            self._last_info["llama.cpp"] = info
            return info
        return None

    def _serialize_instance(
        self,
        instance: RuntimeInstance,
        model_name: str | None = None,
    ) -> dict[str, Any]:
        handle = self.llama_cpp.get_handle(instance.id)
        return {
            "id": instance.id,
            "runtime_id": instance.runtime_id,
            "model_id": instance.model_id,
            "model_name": model_name,
            "pid": instance.pid,
            "port": instance.port,
            "endpoint": (
                handle.endpoint
                if handle is not None
                else (
                    f"http://{self.config.runtimes.llama_cpp.default_host}:{instance.port}"
                    if instance.port
                    else None
                )
            ),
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
        runtimes = db.execute(select(Runtime).order_by(Runtime.name)).scalars().all()
        if not runtimes:
            return []

        models_by_id = {m.id: m.name for m in db.execute(select(Model)).scalars().all()}
        result: list[dict[str, Any]] = []
        for rt in runtimes:
            instances = db.execute(
                select(RuntimeInstance)
                .where(RuntimeInstance.runtime_id == rt.id)
                .order_by(desc(RuntimeInstance.started_at))
                .limit(5)
            ).scalars().all()

            active_instance = next(
                (inst for inst in instances if inst.status in _ACTIVE_STATES),
                None,
            )
            if active_instance is not None:
                self._refresh_instance_health(db, active_instance)

            info = self._get_runtime_info(rt.name)
            result.append(
                {
                    "id": rt.id,
                    "name": rt.name,
                    "type": rt.type,
                    "version": rt.version,
                    "build": info.build if info else None,
                    "executable_path": rt.executable_path,
                    "status": rt.status,
                    "managed": rt.managed,
                    "available": info.available if info else bool(rt.executable_path),
                    "devices": info.devices if info else [],
                    "backends": info.backends if info else ["cpu"],
                    "active_instance": (
                        self._serialize_instance(
                            active_instance,
                            models_by_id.get(active_instance.model_id),
                        )
                        if active_instance
                        else None
                    ),
                    "recent_instances": [
                        self._serialize_instance(inst, models_by_id.get(inst.model_id))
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

    def _refresh_instance_health(self, db: Session, instance: RuntimeInstance) -> dict[str, Any]:
        health = self.llama_cpp.health(instance.id)
        instance.status = health.state.value
        instance.last_health_check = datetime.now(UTC)
        if health.detail and health.state in (RuntimeState.FAILED, RuntimeState.UNHEALTHY):
            instance.last_error = health.detail
        db.commit()
        db.refresh(instance)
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
    ) -> dict[str, Any]:
        runtime = db.get(Runtime, runtime_id)
        if runtime is None:
            raise RuntimeServiceError(f"Runtime '{runtime_id}' not found", code="runtime_not_found")
        if runtime.type != "llama.cpp":
            raise RuntimeServiceError(
                f"Runtime type '{runtime.type}' is not supported in Phase 1",
                code="unsupported_runtime",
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
            if preset_row and isinstance(preset_row.value_json, dict):
                profile = dict(preset_row.value_json.get("profile") or {})
        if not profile:
            profile = get_model_profile(db, model.id)

        host = self.config.runtimes.llama_cpp.default_host
        port = _find_available_port(host, self.config.runtimes.llama_cpp.port_range_start)
        ctx_size = (
            params.ctx_size
            or profile.get("ctx_size")
            or model.context_length
            or self.config.defaults.context_length
        )
        parallel = params.parallel or profile.get("parallel") or self.config.defaults.parallel_slots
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

        return self._serialize_instance(instance, model.name)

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
        instance = self._resolve_target_instance(
            db, runtime_id, instance_id=instance_id, active_only=instance_id is None
        )
        self.llama_cpp.stop(
            instance.id,
            timeout_seconds=self.config.runtimes.llama_cpp.shutdown_timeout_seconds,
        )
        instance.status = RuntimeState.STOPPED.value
        db.commit()
        db.refresh(instance)
        return self._serialize_instance(instance)

    def restart_instance(
        self,
        db: Session,
        runtime_id: str,
        instance_id: str | None = None,
    ) -> dict[str, Any]:
        previous = self._resolve_target_instance(
            db, runtime_id, instance_id=instance_id, active_only=False
        )
        cfg = previous.config_json or {}
        if previous.status in _ACTIVE_STATES:
            self.stop_instance(db, runtime_id, previous.id)

        params = StartRuntimeParams(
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
            replace_active=True,
        )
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

    def read_logs(
        self,
        db: Session,
        runtime_id: str,
        instance_id: str | None = None,
        lines: int = 100,
    ) -> dict[str, Any]:
        instance = self._resolve_target_instance(
            db, runtime_id, instance_id=instance_id, active_only=False
        )
        handle = self.llama_cpp.get_handle(instance.id)
        log_path = (
            handle.log_path
            if handle is not None
            else (self.config.logs_dir / "runtimes" / f"llama_cpp-{instance.id}.log")
        )
        if not log_path.is_file():
            return {"instance_id": instance.id, "log_path": str(log_path), "lines": []}

        all_lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
        clamped = max(1, min(lines, 1000))
        return {
            "instance_id": instance.id,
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

        endpoint = self.llama_cpp.get_endpoint(instance.id)
        try:
            response = httpx.post(
                f"{endpoint}/v1/chat/completions",
                json={
                    "messages": [{"role": "user", "content": prompt}],
                    "max_tokens": max_tokens,
                    "temperature": 0.2,
                    "stream": False,
                },
                timeout=60.0,
            )
            response.raise_for_status()
        except httpx.HTTPError as exc:
            raise RuntimeServiceError(
                f"Completion request failed: {exc}",
                code="completion_probe_failed",
            ) from exc

        payload = response.json()
        choices = payload.get("choices") or []
        content = ""
        if choices:
            message = choices[0].get("message") or {}
            content = message.get("content") or ""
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
