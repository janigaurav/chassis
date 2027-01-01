"""Model alias management endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_runtime_manager
from app.services.routing_service import (
    _UNSET,
    AliasResolutionError,
    activate_alias,
    create_alias,
    delete_alias,
    list_aliases,
    update_alias,
)
from app.services.runtime_service import RuntimeManager

router = APIRouter(prefix="/aliases", tags=["aliases"])


class CreateAliasRequest(BaseModel):
    alias: str = Field(..., min_length=1, max_length=128)
    model_id: str = Field(..., min_length=1)
    runtime_instance_id: str | None = None
    enabled: bool = True
    priority: int = Field(default=100, ge=0, le=10000)
    fallback_alias: str | None = Field(default=None, max_length=128)


class UpdateAliasRequest(BaseModel):
    alias: str | None = Field(default=None, min_length=1, max_length=128)
    model_id: str | None = None
    runtime_instance_id: str | None = None
    enabled: bool | None = None
    priority: int | None = Field(default=None, ge=0, le=10000)
    fallback_alias: str | None = Field(default=None, max_length=128)


class ActivateAliasRequest(BaseModel):
    device: str | None = None
    ctx_size: int | None = Field(default=None, ge=256, le=1048576)


@router.get("")
def get_aliases(
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    return {"aliases": list_aliases(db, manager)}


@router.post("", status_code=status.HTTP_201_CREATED)
def post_alias(
    payload: CreateAliasRequest,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    try:
        item = create_alias(
            db,
            manager,
            alias=payload.alias,
            model_id=payload.model_id,
            runtime_instance_id=payload.runtime_instance_id,
            enabled=payload.enabled,
            priority=payload.priority,
            fallback_alias=payload.fallback_alias,
        )
    except AliasResolutionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {"alias": item}


@router.put("/{alias_id}")
def put_alias(
    alias_id: str,
    payload: UpdateAliasRequest,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    try:
        fallback_arg = (
            payload.fallback_alias if "fallback_alias" in payload.model_fields_set else _UNSET
        )
        runtime_instance_arg = (
            payload.runtime_instance_id
            if "runtime_instance_id" in payload.model_fields_set
            else _UNSET
        )
        item = update_alias(
            db,
            manager,
            alias_id=alias_id,
            alias=payload.alias,
            model_id=payload.model_id,
            runtime_instance_id=runtime_instance_arg,
            enabled=payload.enabled,
            priority=payload.priority,
            fallback_alias=fallback_arg,
        )
    except AliasResolutionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {"alias": item}


@router.delete("/{alias_id}")
def remove_alias(alias_id: str, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
    deleted = delete_alias(db, alias_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alias '{alias_id}' not found.",
        )
    return {"deleted": True, "id": alias_id}


@router.post("/{alias_id}/activate")
def activate_alias_endpoint(
    alias_id: str,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
    payload: ActivateAliasRequest | None = None,
) -> dict[str, Any]:
    try:
        item = activate_alias(
            db,
            manager,
            alias_id=alias_id,
            device=payload.device if payload else None,
            ctx_size=payload.ctx_size if payload else None,
        )
    except AliasResolutionError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {"alias": item}
