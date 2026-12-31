"""Deterministic model alias CRUD and gateway target resolution."""

from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.core.exceptions import ChassisError
from app.models.alias import ModelAlias
from app.models.model import Model
from app.models.runtime import Runtime, RuntimeInstance
from app.runtimes.base import RuntimeState
from app.runtimes.remote_openai import REMOTE_RUNTIME_TYPE
from app.services.runtime_service import RuntimeManager, StartRuntimeParams

_ALIAS_NAME_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._:-]{0,127}$")


class AliasResolutionError(ChassisError):
    """Raised when an alias cannot be created, activated, or resolved."""

    def __init__(
        self,
        message: str,
        code: str = "alias_error",
        status_code: int = 400,
    ) -> None:
        super().__init__(message, code=code)
        self.status_code = status_code


@dataclass
class ResolvedAliasTarget:
    alias: str
    model_id: str
    model_name: str
    backend_type: str
    endpoint: str
    instance_id: str
    api_key: str | None = None


def _validate_alias_name(alias: str) -> str:
    cleaned = alias.strip()
    if not _ALIAS_NAME_RE.match(cleaned):
        raise AliasResolutionError(
            "Alias must start with an alphanumeric character and contain only "
            "letters, numbers, '.', '_', ':', or '-'.",
            code="invalid_alias",
            status_code=400,
        )
    return cleaned


def _serialize_alias(
    row: ModelAlias,
    model: Model | None,
    instance: RuntimeInstance | None,
    runtime: Runtime | None,
    endpoint: str | None,
) -> dict[str, Any]:
    return {
        "id": row.id,
        "alias": row.alias,
        "model_id": row.model_id,
        "model_name": model.name if model else None,
        "runtime_instance_id": row.runtime_instance_id,
        "runtime_type": runtime.type if runtime else None,
        "runtime_status": instance.status if instance else "unloaded",
        "endpoint": endpoint,
        "ready": bool(instance and instance.status == RuntimeState.READY.value and endpoint),
        "enabled": row.enabled,
        "priority": row.priority,
        "created_at": row.created_at.isoformat(),
    }


def list_aliases(db: Session, runtime_manager: RuntimeManager) -> list[dict[str, Any]]:
    rows = db.execute(
        select(ModelAlias).order_by(ModelAlias.priority, ModelAlias.alias)
    ).scalars().all()
    if not rows:
        return []

    models_by_id = {m.id: m for m in db.execute(select(Model)).scalars().all()}
    runtimes_by_id = {r.id: r for r in db.execute(select(Runtime)).scalars().all()}
    instances_by_id = {i.id: i for i in db.execute(select(RuntimeInstance)).scalars().all()}

    items: list[dict[str, Any]] = []
    for row in rows:
        model = models_by_id.get(row.model_id)
        instance = instances_by_id.get(row.runtime_instance_id) if row.runtime_instance_id else None
        if instance is not None and instance.status in (
            RuntimeState.STARTING.value,
            RuntimeState.LOADING.value,
            RuntimeState.READY.value,
        ):
            runtime_manager.check_health(db, instance.runtime_id, instance.id)
        if instance is None or instance.status not in (
            RuntimeState.STARTING.value,
            RuntimeState.LOADING.value,
            RuntimeState.READY.value,
        ):
            fallback_instance = _find_ready_instance_for_model(db, runtime_manager, row.model_id)
            if fallback_instance is not None:
                instance = fallback_instance

        runtime = runtimes_by_id.get(instance.runtime_id) if instance else None
        endpoint = runtime_manager.get_instance_endpoint(db, instance) if instance else None
        items.append(_serialize_alias(row, model, instance, runtime, endpoint))
    return items


def create_alias(
    db: Session,
    runtime_manager: RuntimeManager,
    alias: str,
    model_id: str,
    runtime_instance_id: str | None = None,
    enabled: bool = True,
    priority: int = 100,
) -> dict[str, Any]:
    cleaned_alias = _validate_alias_name(alias)
    existing = db.execute(
        select(ModelAlias).where(ModelAlias.alias == cleaned_alias)
    ).scalar_one_or_none()
    if existing is not None:
        raise AliasResolutionError(
            f"Alias '{cleaned_alias}' already exists.",
            code="alias_exists",
            status_code=409,
        )

    model = db.get(Model, model_id)
    if model is None:
        raise AliasResolutionError(
            f"Model '{model_id}' not found.",
            code="model_not_found",
            status_code=404,
        )

    if runtime_instance_id is not None:
        inst = db.get(RuntimeInstance, runtime_instance_id)
        if inst is None:
            raise AliasResolutionError(
                f"Runtime instance '{runtime_instance_id}' not found.",
                code="instance_not_found",
                status_code=404,
            )

    row = ModelAlias(
        alias=cleaned_alias,
        model_id=model.id,
        runtime_instance_id=runtime_instance_id,
        enabled=enabled,
        priority=priority,
    )
    db.add(row)
    db.commit()
    db.refresh(row)

    for item in list_aliases(db, runtime_manager):
        if item["id"] == row.id:
            return item
    raise AliasResolutionError("Failed to read created alias.", status_code=500)


def update_alias(
    db: Session,
    runtime_manager: RuntimeManager,
    alias_id: str,
    alias: str | None = None,
    model_id: str | None = None,
    runtime_instance_id: str | None = None,
    enabled: bool | None = None,
    priority: int | None = None,
) -> dict[str, Any]:
    row = db.get(ModelAlias, alias_id)
    if row is None:
        raise AliasResolutionError(
            f"Alias '{alias_id}' not found.",
            code="alias_not_found",
            status_code=404,
        )

    if alias is not None:
        cleaned = _validate_alias_name(alias)
        conflict = db.execute(
            select(ModelAlias).where(ModelAlias.alias == cleaned, ModelAlias.id != alias_id)
        ).scalar_one_or_none()
        if conflict is not None:
            raise AliasResolutionError(
                f"Alias '{cleaned}' already exists.",
                code="alias_exists",
                status_code=409,
            )
        row.alias = cleaned

    if model_id is not None:
        model = db.get(Model, model_id)
        if model is None:
            raise AliasResolutionError(
                f"Model '{model_id}' not found.",
                code="model_not_found",
                status_code=404,
            )
        row.model_id = model.id
        if runtime_instance_id is None:
            row.runtime_instance_id = None

    if runtime_instance_id is not None:
        inst = db.get(RuntimeInstance, runtime_instance_id)
        if inst is None:
            raise AliasResolutionError(
                f"Runtime instance '{runtime_instance_id}' not found.",
                code="instance_not_found",
                status_code=404,
            )
        row.runtime_instance_id = inst.id

    if enabled is not None:
        row.enabled = enabled
    if priority is not None:
        row.priority = priority

    db.commit()
    db.refresh(row)

    for item in list_aliases(db, runtime_manager):
        if item["id"] == row.id:
            return item
    raise AliasResolutionError("Failed to read updated alias.", status_code=500)


def delete_alias(db: Session, alias_id: str) -> bool:
    row = db.get(ModelAlias, alias_id)
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def _find_ready_instance_for_model(
    db: Session,
    runtime_manager: RuntimeManager,
    model_id: str,
) -> RuntimeInstance | None:
    candidates = db.execute(
        select(RuntimeInstance)
        .where(
            RuntimeInstance.model_id == model_id,
            RuntimeInstance.status.in_(
                [
                    RuntimeState.STARTING.value,
                    RuntimeState.LOADING.value,
                    RuntimeState.READY.value,
                    RuntimeState.UNHEALTHY.value,
                ]
            ),
        )
        .order_by(desc(RuntimeInstance.started_at))
    ).scalars().all()

    for candidate in candidates:
        health = runtime_manager.check_health(db, candidate.runtime_id, candidate.id)
        if health["state"] == RuntimeState.READY.value:
            return candidate
    return None


def activate_alias(
    db: Session,
    runtime_manager: RuntimeManager,
    alias_id: str,
    device: str | None = None,
    ctx_size: int | None = None,
    wait_seconds: float = 30.0,
) -> dict[str, Any]:
    """Ensure the alias target model is ready before binding runtime_instance_id."""
    row = db.get(ModelAlias, alias_id)
    if row is None:
        raise AliasResolutionError(
            f"Alias '{alias_id}' not found.",
            code="alias_not_found",
            status_code=404,
        )

    ready_instance = _find_ready_instance_for_model(db, runtime_manager, row.model_id)
    if ready_instance is None:
        model = db.get(Model, row.model_id)
        target_runtime: Runtime | None = None
        if model is not None and model.local_path:
            target_runtime = db.execute(
                select(Runtime).where(Runtime.type == "llama.cpp")
            ).scalar_one_or_none()
        if target_runtime is None:
            target_runtime = db.execute(
                select(Runtime).where(Runtime.type == REMOTE_RUNTIME_TYPE).order_by(Runtime.name)
            ).scalars().first()
        if target_runtime is None:
            raise AliasResolutionError(
                "No llama.cpp or remote runtime registered to load model.",
                code="runtime_unavailable",
                status_code=503,
            )

        try:
            started = runtime_manager.start_instance(
                db,
                runtime_id=target_runtime.id,
                params=StartRuntimeParams(
                    model_id=row.model_id,
                    ctx_size=ctx_size,
                    device=device,
                    replace_active=True,
                ),
            )
        except ChassisError as exc:
            raise AliasResolutionError(
                exc.message,
                code=exc.code,
                status_code=503 if exc.code == "runtime_not_ready" else 400,
            ) from exc
        deadline = time.monotonic() + wait_seconds
        state = started["status"]
        while time.monotonic() < deadline:
            health = runtime_manager.check_health(db, target_runtime.id, started["id"])
            state = health["state"]
            if state == RuntimeState.READY.value:
                ready_instance = db.get(RuntimeInstance, started["id"])
                break
            if state == RuntimeState.FAILED.value:
                raise AliasResolutionError(
                    health.get("detail") or "Model failed while loading.",
                    code="model_load_failed",
                    status_code=503,
                )
            time.sleep(0.4)

        if ready_instance is None:
            raise AliasResolutionError(
                f"Model is still '{state}' after {wait_seconds:.0f}s.",
                code="model_not_ready",
                status_code=503,
            )

    row.runtime_instance_id = ready_instance.id
    row.enabled = True
    db.commit()
    db.refresh(row)

    for item in list_aliases(db, runtime_manager):
        if item["id"] == row.id:
            return item
    raise AliasResolutionError("Activated alias not found.", status_code=500)


def resolve_alias_target(
    db: Session,
    runtime_manager: RuntimeManager,
    requested_alias: str,
) -> ResolvedAliasTarget:
    """Resolve a public API model alias to an active, ready backend endpoint."""
    row = db.execute(
        select(ModelAlias).where(
            ModelAlias.alias == requested_alias,
            ModelAlias.enabled.is_(True),
        )
    ).scalar_one_or_none()
    if row is None:
        raise AliasResolutionError(
            f"Unknown model alias '{requested_alias}'.",
            code="unknown_model",
            status_code=404,
        )

    model = db.get(Model, row.model_id)
    if model is None:
        raise AliasResolutionError(
            f"Model referenced by alias '{requested_alias}' no longer exists.",
            code="unknown_model",
            status_code=404,
        )

    instance: RuntimeInstance | None = None
    if row.runtime_instance_id:
        candidate = db.get(RuntimeInstance, row.runtime_instance_id)
        if (
            candidate is not None
            and candidate.model_id == row.model_id
            and candidate.status
            in (
                RuntimeState.STARTING.value,
                RuntimeState.LOADING.value,
                RuntimeState.READY.value,
                RuntimeState.UNHEALTHY.value,
            )
        ):
            health = runtime_manager.check_health(db, candidate.runtime_id, candidate.id)
            if health["state"] == RuntimeState.READY.value:
                instance = candidate

    if instance is None:
        instance = _find_ready_instance_for_model(db, runtime_manager, row.model_id)

    if instance is None:
        raise AliasResolutionError(
            f"Model '{model.name}' for alias '{requested_alias}' is not currently loaded.",
            code="model_not_loaded",
            status_code=503,
        )

    runtime = db.get(Runtime, instance.runtime_id)
    endpoint = (
        runtime_manager.get_instance_endpoint(db, instance) if runtime is not None else None
    )
    if runtime is None or endpoint is None:
        raise AliasResolutionError(
            f"Runtime for alias '{requested_alias}' is unavailable.",
            code="runtime_unavailable",
            status_code=503,
        )

    upstream_model_name = model.name
    if runtime.type == REMOTE_RUNTIME_TYPE:
        configured = (instance.config_json or {}).get("remote_model_name")
        if isinstance(configured, str) and configured.strip():
            upstream_model_name = configured.strip()

    return ResolvedAliasTarget(
        alias=row.alias,
        model_id=model.id,
        model_name=upstream_model_name,
        backend_type=runtime.type,
        endpoint=endpoint,
        instance_id=instance.id,
        api_key=runtime_manager.get_instance_auth_token(db, instance),
    )
