"""Model registry and local import endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db
from app.services.model_service import (
    ModelImportError,
    delete_model,
    get_model,
    import_local_models,
    list_models,
    serialize_model,
)

router = APIRouter(prefix="/models", tags=["models"])


class ImportModelsRequest(BaseModel):
    path: str = Field(..., min_length=1, description="Local GGUF file or directory path")
    recursive: bool = True


@router.get("")
def read_models(db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    items = [serialize_model(item) for item in list_models(db)]
    return {"models": items}


@router.get("/{model_id}")
def read_model(model_id: str, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    model = get_model(db, model_id)
    if model is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Model '{model_id}' not found.",
        )
    return {"model": serialize_model(model)}


@router.post("/import")
def import_models(
    payload: ImportModelsRequest,
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    try:
        imported = import_local_models(
            db,
            target_path=Path(payload.path),
            recursive=payload.recursive,
        )
    except ModelImportError as exc:
        status_code = (
            status.HTTP_404_NOT_FOUND
            if exc.code in ("path_not_found", "no_models_found")
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=status_code, detail=exc.message) from exc

    return {
        "imported_count": len(imported),
        "models": [serialize_model(item) for item in imported],
    }


@router.delete("/{model_id}")
def remove_model(model_id: str, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    deleted = delete_model(db, model_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Model '{model_id}' not found.",
        )
    return {"deleted": True, "id": model_id}
