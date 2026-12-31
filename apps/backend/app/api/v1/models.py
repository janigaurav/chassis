"""Model registry, local import, and models.ini preset endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_config, get_db
from app.core.config import ChassisConfig
from app.services.model_service import (
    ModelImportError,
    delete_model,
    get_model,
    import_local_models,
    list_models,
    serialize_model,
)
from app.services.preset_service import (
    ModelRuntimeProfile,
    PresetImportError,
    get_model_profile,
    import_models_ini,
    list_presets,
    save_model_profile,
)

router = APIRouter(prefix="/models", tags=["models"])


class ImportModelsRequest(BaseModel):
    path: str = Field(..., min_length=1, description="Local GGUF file or directory path")
    recursive: bool = True


class ImportPresetsRequest(BaseModel):
    path: str | None = Field(default=None, description="Path to llama.cpp models.ini file")


@router.get("")
def read_models(db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    items = [serialize_model(item, get_model_profile(db, item.id)) for item in list_models(db)]
    return {"models": items}


@router.get("/presets")
def read_presets(
    db: Annotated[Session, Depends(get_db)],
    model_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return {"presets": list_presets(db, model_id=model_id)}


@router.post("/import-presets")
def import_presets_endpoint(
    config: Annotated[ChassisConfig, Depends(get_config)],
    db: Annotated[Session, Depends(get_db)],
    payload: ImportPresetsRequest | None = None,
) -> dict[str, Any]:
    raw_path = (payload.path if payload else None) or config.runtimes.llama_cpp.presets_file
    if not raw_path:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Provide a models.ini path or set runtimes.llama_cpp.presets_file.",
        )

    resolved = config.resolve_path(raw_path)
    try:
        return import_models_ini(db, resolved)
    except PresetImportError as exc:
        code = (
            status.HTTP_404_NOT_FOUND
            if exc.code == "preset_file_missing"
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=code, detail=exc.message) from exc


@router.get("/{model_id}")
def read_model(model_id: str, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    model = get_model(db, model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Model '{model_id}' not found.",
        )
    return {"model": serialize_model(model, get_model_profile(db, model.id))}


@router.get("/{model_id}/profile")
def read_model_profile(model_id: str, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    model = get_model(db, model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Model '{model_id}' not found.",
        )
    return {"model_id": model_id, "profile": get_model_profile(db, model_id)}


@router.put("/{model_id}/profile")
def update_model_profile(
    model_id: str,
    profile: ModelRuntimeProfile,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    model = get_model(db, model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Model '{model_id}' not found.",
        )
    saved = save_model_profile(db, model_id, profile)
    return {"model_id": model_id, "profile": saved}


@router.post("/import")
def import_models(
    payload: ImportModelsRequest,
    config: Annotated[ChassisConfig, Depends(get_config)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    target = Path(payload.path)
    try:
        imported = import_local_models(
            db,
            target_path=target,
            recursive=payload.recursive,
        )
    except ModelImportError as exc:
        status_code = (
            status.HTTP_404_NOT_FOUND
            if exc.code in ("path_not_found", "no_models_found")
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=status_code, detail=exc.message) from exc

    preset_summary: dict[str, Any] | None = None
    expanded_target = target.expanduser().resolve()
    candidate_ini = expanded_target / "models.ini" if expanded_target.is_dir() else None
    try:
        if candidate_ini is not None and candidate_ini.is_file():
            preset_summary = import_models_ini(db, candidate_ini)
        elif config.runtimes.llama_cpp.presets_file:
            configured_ini = config.resolve_path(config.runtimes.llama_cpp.presets_file)
            if configured_ini.is_file():
                preset_summary = import_models_ini(db, configured_ini)
    except PresetImportError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.message) from exc

    return {
        "imported_count": len(imported),
        "presets": preset_summary,
        "models": [serialize_model(item, get_model_profile(db, item.id)) for item in imported],
    }


@router.delete("/{model_id}")
def remove_model(model_id: str, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    try:
        deleted = delete_model(db, model_id)
    except ModelImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=exc.message,
        ) from exc
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Model '{model_id}' not found.",
        )
    return {"deleted": True, "id": model_id}
