"""System health and hardware baseline endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_config, get_db, get_started_at
from app.core.config import ChassisConfig
from app.services.system_service import get_system_health, get_system_info, read_control_plane_logs

router = APIRouter(prefix="/system", tags=["system"])


@router.get("/health")
def read_system_health(
    config: Annotated[ChassisConfig, Depends(get_config)],
    db: Annotated[Session, Depends(get_db)],
    started_at: Annotated[float, Depends(get_started_at)],
) -> dict[str, Any]:
    return get_system_health(config=config, db=db, started_at=started_at)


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
