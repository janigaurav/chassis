"""Runtime discovery, lifecycle, health, and logs endpoints."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_db, get_runtime_manager
from app.core.exceptions import ChassisError
from app.services.colab_service import build_colab_notebook
from app.services.log_stream import stream_log_events
from app.services.runtime_service import RuntimeManager, StartRuntimeParams

router = APIRouter(prefix="/runtimes", tags=["runtimes"])


class StartRuntimeRequest(BaseModel):
    model_id: str | None = Field(default=None, min_length=1)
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
    image_max_tokens: int | None = Field(default=None, ge=64, le=32768)
    reasoning: Literal["on", "off", "auto"] | None = None
    embeddings: bool | None = None
    pooling: Literal["none", "mean", "cls", "last", "rank"] | None = None
    temp: float | None = Field(default=None, ge=0.0, le=5.0)
    top_p: float | None = Field(default=None, ge=0.0, le=1.0)
    top_k: int | None = Field(default=None, ge=0, le=10000)
    min_p: float | None = Field(default=None, ge=0.0, le=1.0)
    presence_penalty: float | None = Field(default=None, ge=-2.0, le=5.0)
    repeat_penalty: float | None = Field(default=None, ge=0.0, le=5.0)
    spec_type: str | None = Field(default=None, max_length=32)
    spec_ngram_mod_n_match: int | None = Field(default=None, ge=1, le=256)
    spec_ngram_mod_n_min: int | None = Field(default=None, ge=1, le=256)
    spec_ngram_mod_n_max: int | None = Field(default=None, ge=1, le=512)
    jinja: bool | None = None
    remote_model_name: str | None = Field(default=None, min_length=1, max_length=255)
    replace_active: bool = True
    save_profile: bool = False


class RegisterRemoteRuntimeRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    endpoint: str = Field(..., min_length=1, max_length=240)
    api_key: str | None = Field(default=None, max_length=512)


class StopRuntimeRequest(BaseModel):
    instance_id: str | None = None


class GenerateColabNotebookRequest(BaseModel):
    source_type: Literal["hf_repo", "gguf_url"]
    target: Literal["colab", "kaggle"] = "colab"
    hf_repo: str | None = Field(default=None, max_length=200)
    hf_quant: str | None = Field(default=None, max_length=32)
    gguf_url: str | None = Field(default=None, max_length=1000)
    gguf_filename: str | None = Field(default=None, max_length=128)
    hf_token: str | None = Field(default=None, max_length=512)
    model_name: str | None = Field(default=None, max_length=128)
    ctx_size: int = Field(default=8192, ge=512, le=131072)
    parallel: int = Field(default=2, ge=1, le=8)
    max_session_minutes: int = Field(default=180, ge=0, le=720)
    idle_timeout_minutes: int = Field(default=60, ge=0, le=720)


class CompletionProbeRequest(BaseModel):
    prompt: str = Field(..., min_length=1, max_length=8000)
    max_tokens: int = Field(default=64, ge=1, le=1024)


def _translate_runtime_error(exc: ChassisError) -> HTTPException:
    not_found_codes = (
        "runtime_not_found",
        "model_not_found",
        "instance_not_found",
        "model_file_missing",
        "preset_not_found",
    )
    if exc.code in not_found_codes:
        return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=exc.message)
    if exc.code in (
        "runtime_already_active",
        "no_free_runtime_port",
        "runtime_not_deletable",
        "runtime_name_conflict",
    ):
        return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=exc.message)
    if exc.code in ("runtime_not_installed", "runtime_not_ready"):
        return HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=exc.message)
    if exc.code in (
        "remote_auth_failed",
        "remote_unreachable",
        "remote_timeout",
        "remote_http_error",
    ):
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=exc.message)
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


@router.get("/ollama/models")
def list_ollama_models_endpoint(
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    try:
        return manager.list_ollama_models(db)
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc


@router.post("/ollama/sync-models")
def sync_ollama_models_endpoint(
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    try:
        return manager.sync_ollama_models(db)
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc


@router.post("/remote")
def register_remote_runtime(
    payload: RegisterRemoteRuntimeRequest,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    try:
        runtime = manager.register_remote_runtime(
            db,
            name=payload.name,
            endpoint=payload.endpoint,
            api_key=payload.api_key,
        )
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc
    return {"runtime": runtime}


@router.post("/colab/notebook")
def generate_colab_notebook(payload: GenerateColabNotebookRequest) -> dict[str, Any]:
    try:
        return build_colab_notebook(
            source_type=payload.source_type,
            target=payload.target,
            hf_repo=payload.hf_repo,
            hf_quant=payload.hf_quant,
            gguf_url=payload.gguf_url,
            gguf_filename=payload.gguf_filename,
            hf_token=payload.hf_token,
            model_name=payload.model_name,
            ctx_size=payload.ctx_size,
            parallel=payload.parallel,
            max_session_minutes=payload.max_session_minutes,
            idle_timeout_minutes=payload.idle_timeout_minutes,
        )
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc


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
                image_max_tokens=payload.image_max_tokens,
                reasoning=payload.reasoning,
                embeddings=payload.embeddings,
                pooling=payload.pooling,
                temp=payload.temp,
                top_p=payload.top_p,
                top_k=payload.top_k,
                min_p=payload.min_p,
                presence_penalty=payload.presence_penalty,
                repeat_penalty=payload.repeat_penalty,
                spec_type=payload.spec_type,
                spec_ngram_mod_n_match=payload.spec_ngram_mod_n_match,
                spec_ngram_mod_n_min=payload.spec_ngram_mod_n_min,
                spec_ngram_mod_n_max=payload.spec_ngram_mod_n_max,
                jinja=payload.jinja,
                remote_model_name=payload.remote_model_name,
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


@router.delete("/{runtime_id}")
def delete_runtime(
    runtime_id: str,
    db: Annotated[Session, Depends(get_db)],
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
) -> dict[str, Any]:
    try:
        deleted = manager.delete_remote_runtime(db, runtime_id)
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Runtime '{runtime_id}' not found.",
        )
    return {"deleted": True, "id": runtime_id}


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


@router.get("/{runtime_id}/logs/stream")
def stream_runtime_logs(
    runtime_id: str,
    request: Request,
    manager: Annotated[RuntimeManager, Depends(get_runtime_manager)],
    instance_id: str | None = Query(default=None),
    lines: int = Query(default=150, ge=1, le=1000),
) -> StreamingResponse:
    session_factory = request.app.state.session_factory

    def _resolve() -> tuple[str, Any]:
        with session_factory() as session:
            return manager.resolve_log_target(
                session,
                runtime_id=runtime_id,
                instance_id=instance_id,
            )

    try:
        _resolve()
    except ChassisError as exc:
        raise _translate_runtime_error(exc) from exc

    return StreamingResponse(
        stream_log_events(
            request=request,
            resolve_target=_resolve,
            lines=lines,
            recheck_target=instance_id is None,
        ),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store",
            "X-Accel-Buffering": "no",
        },
    )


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
