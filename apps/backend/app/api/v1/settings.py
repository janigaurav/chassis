"""Configuration, persisted settings, and local API key endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.orm import Session

from app.api.deps import get_config, get_db
from app.core.config import ChassisConfig
from app.core.security import (
    get_api_key_metadata,
    reveal_local_api_key,
    rotate_local_api_key,
)
from app.services.system_service import get_persisted_settings, upsert_persisted_settings

router = APIRouter(prefix="/settings", tags=["settings"])

ALLOWED_SETTING_PREFIXES = ("defaults.", "runtimes.", "gateway.", "ui.")


class SettingsUpdateRequest(BaseModel):
    settings: dict[str, Any] = Field(default_factory=dict)

    @field_validator("settings")
    @classmethod
    def validate_keys(cls, value: dict[str, Any]) -> dict[str, Any]:
        for key in value:
            if not key or not key.startswith(ALLOWED_SETTING_PREFIXES):
                raise ValueError(
                    f"Unsupported setting key '{key}'. "
                    f"Allowed prefixes: {', '.join(ALLOWED_SETTING_PREFIXES)}"
                )
        return value


@router.get("")
def read_settings(
    config: Annotated[ChassisConfig, Depends(get_config)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    persisted = get_persisted_settings(db)
    return {
        "config": {
            "app": config.app.model_dump(),
            "gateway": config.gateway.model_dump(),
            "storage": {
                "database": str(config.database_path),
                "models_directory": str(config.models_dir),
                "logs_directory": str(config.logs_dir),
            },
            "runtimes": config.runtimes.model_dump(),
            "defaults": config.defaults.model_dump(),
            "security": config.security.model_dump(),
        },
        "persisted": persisted,
    }


@router.put("")
def update_settings(
    payload: SettingsUpdateRequest,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    if not payload.settings:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="At least one setting key must be provided.",
        )
    persisted = upsert_persisted_settings(db, payload.settings)
    return {"persisted": persisted}


@router.get("/api-key")
def read_api_key(
    config: Annotated[ChassisConfig, Depends(get_config)],
    db: Annotated[Session, Depends(get_db)],
    reveal: bool = Query(default=False),
) -> dict[str, Any]:
    meta = get_api_key_metadata(db)
    result: dict[str, Any] = {
        "configured": meta["configured"],
        "prefix": meta["prefix"],
        "api_key_required": config.gateway.api_key_required,
        "gateway_url": f"http://{config.gateway.host}:{config.gateway.port}/v1",
    }
    if reveal:
        result["api_key"] = reveal_local_api_key(db, config)
    return result


@router.post("/api-key/rotate")
def rotate_api_key_endpoint(
    config: Annotated[ChassisConfig, Depends(get_config)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    rotated = rotate_local_api_key(db, config)
    return {
        "api_key": rotated["api_key"],
        "prefix": rotated["prefix"],
        "api_key_required": config.gateway.api_key_required,
        "gateway_url": f"http://{config.gateway.host}:{config.gateway.port}/v1",
    }
