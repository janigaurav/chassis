"""System health, metrics, logs, and hardware baseline endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.orm import Session

from app.api.deps import (
    get_config,
    get_db,
    get_gateway_metrics,
    get_runtime_manager,
    get_started_at,
)
from app.core.config import ChassisConfig
from app.gateway.base import GatewayMetricsBuffer
from app.services.runtime_service import RuntimeManager
from app.services.system_service import (
    get_system_health,
    get_system_info,
    get_system_metrics,
    read_control_plane_logs,
)
from app.services.update_service import (
    UpdateError,
    apply_update,
    check_for_updates,
    get_local_version_info,
)

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health")
def read_system_health(
    request: Request,
    config: Annotated[ChassisConfig, Depends(get_config)],
    db: Annotated[Session, Depends(get_db)],
    started_at: Annotated[float, Depends(get_started_at)],
) -> dict[str, Any]:
    gateway_active = bool(getattr(request.app.state, "gateway_active", False))
    return get_system_health(
        config=config,
        db=db,
        started_at=started_at,
        gateway_active=gateway_active,
    )


@router.get("/requests")
def read_recent_requests(
    metrics: Annotated[GatewayMetricsBuffer, Depends(get_gateway_metrics)],
    limit: int = Query(default=20, ge=1, le=100),
) -> dict[str, Any]:
    return {"requests": metrics.recent(limit=limit)}


@router.get("/metrics")
def read_system_metrics(
    db: Annotated[Session, Depends(get_db)],
    metrics: Annotated[GatewayMetricsBuffer, Depends(get_gateway_metrics)],
    started_at: Annotated[float, Depends(get_started_at)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, Any]:
    return get_system_metrics(
        metrics=metrics,
        started_at=started_at,
        runtimes=manager.list_runtimes(db),
        limit=limit,
    )


@router.get("/info")
def read_system_info(
    config: Annotated[ChassisConfig, Depends(get_config)],
) -> dict[str, Any]:
    return get_system_info(config=config)


@router.get("/logs")
def read_system_logs(
    config: Annotated[ChassisConfig, Depends(get_config)],
    lines: int = Query(default=100, ge=1, le=1000),
) -> dict[str, Any]:
    return read_control_plane_logs(config.logs_dir, lines=lines)


@router.get("/update")
def read_local_version(
    config: Annotated[ChassisConfig, Depends(get_config)],
) -> dict[str, Any]:
    return get_local_version_info(config)


@router.get("/update/check")
def check_system_updates(
    config: Annotated[ChassisConfig, Depends(get_config)],
) -> dict[str, Any]:
    try:
        return check_for_updates(config)
    except UpdateError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=exc.message,
        ) from exc


@router.post("/update/apply")
def apply_system_update(
    config: Annotated[ChassisConfig, Depends(get_config)],
) -> dict[str, Any]:
    try:
        return apply_update(config)
    except UpdateError as exc:
        code = (
            status.HTTP_409_CONFLICT
            if exc.code in ("dirty_working_tree", "detached_head", "update_in_progress")
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=code, detail=exc.message) from exc
