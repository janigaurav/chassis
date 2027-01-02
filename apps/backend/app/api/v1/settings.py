"""Configuration, persisted settings, and local API key endpoints."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Annotated, Any, Literal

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

ALLOWED_SETTINGS = {
    "defaults.runtime",
    "defaults.context_length",
    "defaults.parallel_slots",
    "runtimes.llama_cpp.enabled",
}


class SettingsUpdateRequest(BaseModel):
    settings: dict[str, Any] = Field(default_factory=dict)

    @field_validator("settings")
    @classmethod
    def validate_settings(cls, value: dict[str, Any]) -> dict[str, Any]:
        for key, setting_value in value.items():
            if key not in ALLOWED_SETTINGS:
                raise ValueError(
                    f"Unsupported setting key '{key}'. "
                    f"Allowed keys: {', '.join(sorted(ALLOWED_SETTINGS))}"
                )
            if key == "defaults.runtime":
                if setting_value not in ("llama_cpp", "ollama"):
                    raise ValueError("defaults.runtime must be 'llama_cpp' or 'ollama'.")
            elif key == "defaults.context_length":
                if (
                    isinstance(setting_value, bool)
                    or not isinstance(setting_value, int)
                    or not 256 <= setting_value <= 1048576
                ):
                    raise ValueError(
                        "defaults.context_length must be an integer between 256 and 1048576."
                    )
            elif key == "defaults.parallel_slots":
                if (
                    isinstance(setting_value, bool)
                    or not isinstance(setting_value, int)
                    or not 1 <= setting_value <= 64
                ):
                    raise ValueError("defaults.parallel_slots must be an integer between 1 and 64.")
            elif key == "runtimes.llama_cpp.enabled":
                if not isinstance(setting_value, bool):
                    raise ValueError("runtimes.llama_cpp.enabled must be a boolean.")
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


class ConfigureOpenCodeRequest(BaseModel):
    scope: Literal["global", "project"] = "global"
    project_dir: str | None = Field(default=None, max_length=1024)
    alias: str = Field(default="chassis-default", min_length=1, max_length=128)
    context_limit: int = Field(default=8192, ge=256, le=1048576)
    output_limit: int = Field(default=2048, ge=64, le=131072)
    set_default_model: bool = True


def _resolve_opencode_config_path(scope: str, project_dir: str | None) -> Path:
    if scope == "global":
        return Path.home() / ".config" / "opencode" / "opencode.json"
    raw = (project_dir or "").strip()
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Project folder path is required for project scope.",
        )
    target_dir = Path(raw).expanduser().resolve()
    if not target_dir.is_dir():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Project folder does not exist: {target_dir}",
        )
    return target_dir / "opencode.json"


@router.post("/integrations/opencode")
def configure_opencode_endpoint(
    payload: ConfigureOpenCodeRequest,
    config: Annotated[ChassisConfig, Depends(get_config)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    alias = payload.alias.strip()
    if not alias:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Alias name cannot be empty.",
        )

    api_key = reveal_local_api_key(db, config)
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Local API key file is missing or out of sync. Rotate the key first.",
        )

    target = _resolve_opencode_config_path(payload.scope, payload.project_dir)
    gateway_url = f"http://{config.gateway.host}:{config.gateway.port}/v1"

    data: dict[str, Any] = {}
    backup_path: Path | None = None
    updated_existing = target.is_file()
    if updated_existing:
        try:
            loaded = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    "Existing opencode.json could not be parsed as strict JSON. "
                    "Use the manual snippet below to avoid overwriting custom comments."
                ),
            ) from exc
        if not isinstance(loaded, dict):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Existing opencode.json must contain a JSON object.",
            )
        data = loaded
        backup_path = target.with_name("opencode.json.chassis.bak")
        shutil.copy2(target, backup_path)

    data.setdefault("$schema", "https://opencode.ai/config.json")
    existing_providers = data.get("provider")
    if existing_providers is None:
        providers: dict[str, Any] = {}
        data["provider"] = providers
    elif isinstance(existing_providers, dict):
        providers = existing_providers
    else:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Existing opencode.json field 'provider' must be an object.",
        )

    existing_chassis = providers.get("chassis")
    models_map: dict[str, Any] = {}
    if isinstance(existing_chassis, dict) and isinstance(existing_chassis.get("models"), dict):
        models_map = dict(existing_chassis["models"])
    models_map[alias] = {
        "name": alias,
        "limit": {
            "context": payload.context_limit,
            "output": payload.output_limit,
        },
    }
    providers["chassis"] = {
        "npm": "@ai-sdk/openai-compatible",
        "name": "Chassis Local",
        "options": {
            "baseURL": gateway_url,
            "apiKey": api_key,
        },
        "models": models_map,
    }
    if payload.set_default_model:
        data["model"] = f"chassis/{alias}"

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if os.name != "nt":
        os.chmod(tmp_path, 0o600)
    os.replace(tmp_path, target)

    return {
        "path": str(target),
        "backup_path": str(backup_path) if backup_path else None,
        "updated_existing": updated_existing,
        "alias": alias,
        "model": f"chassis/{alias}",
        "gateway_url": gateway_url,
    }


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
