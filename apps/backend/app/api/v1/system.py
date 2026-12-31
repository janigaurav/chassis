"""System health, metrics, logs, and hardware baseline endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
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
