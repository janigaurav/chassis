"""Runtime discovery, lifecycle, health, and logs endpoints."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_runtime_manager
from app.core.exceptions import ChassisError
from app.services.runtime_service import RuntimeManager, StartRuntimeParams

router = APIRouter(prefix="/runtimes", tags=["runtimes"])


class StartRuntimeRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    preset_name: str | None = Field(default=None, max_length=128)
    ctx_size: int | None = Field(default=None, ge=256, le=1048576)
    n_gpu_layers: str | None = Field(default=None, min_length=1, max_length=16)
    parallel: int | None = Field(default=None, ge=1, le=64)
    flash_attn: Literal["auto", "on", "off"] | None = None
    cache_type_k: str | None = Field(default=None, max_length=16)
    cache_type_v: str | None = Field(default=None, max_length=16)
    device: str | None = Field(default=None, max_length=64)
    threads: int | None = Field(default=None, ge=1, le=256)
    fit: Literal["on", "off"] | None = None
    fit_target: int | None = Field(default=None, ge=0, le=65536)
    fit_ctx: int | None = Field(default=None, ge=256, le=1048576)
    mmproj_offload: bool | None = None
    reasoning: Literal["on", "off", "auto"] | None = None
    spec_type: str | None = Field(default=None, max_length=32)
    jinja: bool | None = None
    replace_active: bool = True
    save_profile: bool = False


class StopRuntimeRequest(BaseModel):
    instance_id: str | None = None


class CompletionProbeRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=8000)
    max_tokens: int = Field(default=64, ge=1, le=1024)


def _translate_runtime_error(exc: ChassisError) -> HTTPException:
    not_found_codes = (
        "runtime_not_found",
        "model_not_found",
        "instance_not_found",
        "model_file_missing",
    )
    if exc.code in not_found_codes:
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message)
    if exc.code in ("runtime_already_active", "no_free_runtime_port"):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=exc.message)
    if exc.code in ("runtime_not_installed", "runtime_not_ready"):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message)
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.message)


@router.get("")
def list_runtimes(
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    return {"runtimes": manager.list_runtimes(db)}


@router.post("/detect")
def detect_runtimes(
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    return {"runtimes": manager.detect_runtimes(db)}


@router.get("/{runtime_id}")
def get_runtime(
    runtime_id: str,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    item = manager.get_runtime(db, runtime_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Runtime '{runtime_id}' not found.",
        )
    return {"runtime": item}


@router.post("/{runtime_id}/start")
def start_runtime(
    runtime_id: str,
    payload: StartRuntimeRequest,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    try:
        instance = manager.start_instance(
            db,
            runtime_id=runtime_id,
            params=StartRuntimeParams(
                model_id=payload.model_id,
                preset_name=payload.preset_name,
                ctx_size=payload.ctx_size,
                n_gpu_layers=payload.n_gpu_layers,
                parallel=payload.parallel,
                flash_attn=payload.flash_attn,
                cache_type_k=payload.cache_type_k,
                cache_type_v=payload.cache_type_v,
                device=payload.device,
                threads=payload.threads,
                fit=payload.fit,
                fit_target=payload.fit_target,
                fit_ctx=payload.fit_ctx,
                mmproj_offload=payload.mmproj_offload,
                reasoning=payload.reasoning,
                spec_type=payload.spec_type,
                jinja=payload.jinja,
                replace_active=payload.replace_active,
                save_profile=payload.save_profile,
            ),
        )
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc
    return {"instance": instance}


@router.post("/{runtime_id}/stop")
def stop_runtime(
    runtime_id: str,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
    payload: StopRuntimeRequest | None = None,
) -> dict[str, Any]:
    try:
        instance = manager.stop_instance(
            db,
            runtime_id=runtime_id,
            instance_id=payload.instance_id if payload else None,
        )
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc
    return {"instance": instance}


@router.post("/{runtime_id}/restart")
def restart_runtime(
    runtime_id: str,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
    payload: StopRuntimeRequest | None = None,
) -> dict[str, Any]:
    try:
        instance = manager.restart_instance(
            db,
            runtime_id=runtime_id,
            instance_id=payload.instance_id if payload else None,
        )
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc
    return {"instance": instance}


@router.get("/{runtime_id}/health")
def runtime_health(
    runtime_id: str,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
    instance_id: str | None = Query(default=None),
) -> dict[str, Any]:
    try:
        return manager.check_health(db, runtime_id=runtime_id, instance_id=instance_id)
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc


@router.get("/{runtime_id}/logs")
def runtime_logs(
    runtime_id: str,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
    instance_id: str | None = Query(default=None),
    lines: int = Query(default=100, ge=1, le=1000),
) -> dict[str, Any]:
    try:
        return manager.read_logs(
            db,
            runtime_id=runtime_id,
            instance_id=instance_id,
            lines=lines,
        )
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc


@router.post("/{runtime_id}/test-completion")
def test_runtime_completion(
    runtime_id: str,
    payload: CompletionProbeRequest,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    try:
        return manager.test_completion(
            db,
            runtime_id=runtime_id,
            prompt=payload.prompt,
            max_tokens=payload.max_tokens,
        )
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc
