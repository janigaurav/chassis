"""Single-target gateway routing for the default `chassis-default` model."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.exceptions import ChassisError
from app.models.model import Model
from app.models.runtime import Runtime, RuntimeInstance
from app.runtimes.base import RuntimeState
from app.runtimes.ollama import OLLAMA_RUNTIME_TYPE
from app.runtimes.remote_openai import REMOTE_RUNTIME_TYPE
from app.services.runtime_service import RuntimeManager

DEFAULT_GATEWAY_MODEL = "chassis-default"


class AliasResolutionError(ChassisError):
    """Raised when the gateway cannot resolve the target model."""

    def __init__(
        self,
        message: str,
        code: str = "routing_error",
        status_code: int = 400,
    ) -> None:
        super().__init__(message, code=code)
        self.status_code = status_code


@dataclass
class ResolvedGatewayTarget:
    alias: str
    model_id: str
    model_name: str
    backend_type: str
    endpoint: str
    instance_id: str
    api_key: str | None = None


ResolvedAliasTarget = ResolvedGatewayTarget


def _find_active_ready_instance(
    db: Session,
    runtime_manager: RuntimeManager,
) -> RuntimeInstance | None:
    candidates = db.execute(
        select(RuntimeInstance)
        .where(
            RuntimeInstance.status.in_(
                [
                    RuntimeState.READY.value,
                    RuntimeState.STARTING.value,
                    RuntimeState.LOADING.value,
                    RuntimeState.UNHEALTHY.value,
                ]
            )
        )
        .order_by(desc(RuntimeInstance.started_at))
    ).scalars().all()

    for candidate in candidates:
        health = runtime_manager.check_health(db, candidate.runtime_id, candidate.id)
        if health["state"] == RuntimeState.READY.value:
            return candidate
    return None


def _resolve_upstream_model_name(
    model: Model,
    runtime: Runtime,
    instance: RuntimeInstance,
) -> str:
    if runtime.type in (REMOTE_RUNTIME_TYPE, OLLAMA_RUNTIME_TYPE):
        configured = (instance.config_json or {}).get("remote_model_name")
        if isinstance(configured, str) and configured.strip():
            return configured.strip()
    return model.name


def get_default_gateway_status(
    db: Session,
    runtime_manager: RuntimeManager,
) -> dict[str, Any]:
    """Return readiness and active target metadata for `chassis-default`."""
    instance = _find_active_ready_instance(db, runtime_manager)
    if instance is None:
        return {
            "model": DEFAULT_GATEWAY_MODEL,
            "model_id": None,
            "model_name": None,
            "runtime_instance_id": None,
            "runtime_type": None,
            "runtime_status": "unloaded",
            "endpoint": None,
            "ready": False,
        }

    model = db.get(Model, instance.model_id)
    runtime = db.get(Runtime, instance.runtime_id)
    endpoint = runtime_manager.get_instance_endpoint(db, instance)
    ready = bool(model is not None and runtime is not None and endpoint)
    model_name = (
        _resolve_upstream_model_name(model, runtime, instance)
        if model is not None and runtime is not None
        else None
    )
    return {
        "model": DEFAULT_GATEWAY_MODEL,
        "model_id": model.id if model else None,
        "model_name": model_name,
        "runtime_instance_id": instance.id,
        "runtime_type": runtime.type if runtime else None,
        "runtime_status": instance.status,
        "endpoint": endpoint,
        "ready": ready,
    }


def resolve_default_target(
    db: Session,
    runtime_manager: RuntimeManager,
    requested_model: str,
) -> ResolvedGatewayTarget:
    """Resolve `chassis-default` to the currently active, ready runtime instance."""
    if requested_model != DEFAULT_GATEWAY_MODEL:
        raise AliasResolutionError(
            f"Unknown model '{requested_model}'. Use '{DEFAULT_GATEWAY_MODEL}'.",
            code="unknown_model",
            status_code=404,
        )

    instance = _find_active_ready_instance(db, runtime_manager)
    if instance is None:
        raise AliasResolutionError(
            "No model is currently loaded. Start a runtime first.",
            code="model_not_loaded",
            status_code=503,
        )

    model = db.get(Model, instance.model_id)
    runtime = db.get(Runtime, instance.runtime_id)
    endpoint = (
        runtime_manager.get_instance_endpoint(db, instance) if runtime is not None else None
    )
    if model is None or runtime is None or endpoint is None:
        raise AliasResolutionError(
            "Active runtime endpoint is unavailable.",
            code="runtime_unavailable",
            status_code=503,
        )

    return ResolvedGatewayTarget(
        alias=DEFAULT_GATEWAY_MODEL,
        model_id=model.id,
        model_name=_resolve_upstream_model_name(model, runtime, instance),
        backend_type=runtime.type,
        endpoint=endpoint,
        instance_id=instance.id,
        api_key=runtime_manager.get_instance_auth_token(db, instance),
    )
