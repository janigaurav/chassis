"""Model registry, local import, and models.ini preset endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_config, get_db, get_download_manager
from app.core.config import ChassisConfig
from app.services.download_service import DownloadError, DownloadManager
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
    path: str | None = Field(
        default=None,
        description="Local GGUF file or directory path (defaults to configured models directory)",
    )
    recursive: bool = True


class ImportPresetsRequest(BaseModel):
    path: str | None = Field(default=None, description="Path to llama.cpp models.ini file")


class SearchModelsRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=200)
    limit: int = Field(default=12, ge=1, le=30)
    hf_token: str | None = Field(default=None, max_length=512)


class StartDownloadRequest(BaseModel):
    repo_id: str = Field(..., min_length=3, max_length=255)
    filename: str = Field(..., min_length=5, max_length=512)
    size_bytes: int | None = Field(default=None, ge=0)
    license: str | None = Field(default=None, max_length=128)
    hf_token: str | None = Field(default=None, max_length=512)


class ResumeDownloadRequest(BaseModel):
    hf_token: str | None = Field(default=None, max_length=512)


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


@router.post("/search")
def search_models_endpoint(
    payload: SearchModelsRequest,
    download_manager: Annotated[DownloadManager, Depends(get_download_manager)],
) -> dict[str, Any]:
    try:
        results = download_manager.search_hf_models(
            payload.query,
            limit=payload.limit,
            hf_token=payload.hf_token,
        )
    except DownloadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {"results": results}


@router.get("/hf/{repo_id:path}/files")
def list_hf_repo_files_endpoint(
    repo_id: str,
    download_manager: Annotated[DownloadManager, Depends(get_download_manager)],
    x_hf_token: Annotated[str | None, Header(alias="X-HF-Token")] = None,
) -> dict[str, Any]:
    try:
        return download_manager.list_repo_gguf_files(repo_id, hf_token=x_hf_token)
    except DownloadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.get("/downloads")
def list_downloads_endpoint(
    db: Annotated[Session, Depends(get_db)],
    download_manager: Annotated[DownloadManager, Depends(get_download_manager)],
    limit: int = Query(default=30, ge=1, le=100),
) -> dict[str, Any]:
    return {"downloads": download_manager.list_jobs(db, limit=limit)}


@router.get("/downloads/{job_id}")
def get_download_endpoint(
    job_id: str,
    db: Annotated[Session, Depends(get_db)],
    download_manager: Annotated[DownloadManager, Depends(get_download_manager)],
) -> dict[str, Any]:
    item = download_manager.get_job(db, job_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Download job '{job_id}' not found.",
        )
    return {"job": item}


@router.post("/download", status_code=status.HTTP_202_ACCEPTED)
def start_download_endpoint(
    payload: StartDownloadRequest,
    db: Annotated[Session, Depends(get_db)],
    download_manager: Annotated[DownloadManager, Depends(get_download_manager)],
) -> dict[str, Any]:
    try:
        return download_manager.start_download(
            db,
            repo_id=payload.repo_id,
            filename=payload.filename,
            expected_size_bytes=payload.size_bytes,
            license_id=payload.license,
            hf_token=payload.hf_token,
        )
    except DownloadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc


@router.post("/downloads/{job_id}/resume", status_code=status.HTTP_202_ACCEPTED)
def resume_download_endpoint(
    job_id: str,
    db: Annotated[Session, Depends(get_db)],
    download_manager: Annotated[DownloadManager, Depends(get_download_manager)],
    payload: ResumeDownloadRequest | None = None,
) -> dict[str, Any]:
    try:
        job = download_manager.resume_job(
            db,
            job_id,
            hf_token=payload.hf_token if payload else None,
        )
    except DownloadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {"job": job}


@router.delete("/downloads/{job_id}")
def cancel_download_endpoint(
    job_id: str,
    db: Annotated[Session, Depends(get_db)],
    download_manager: Annotated[DownloadManager, Depends(get_download_manager)],
    delete_partial: bool = Query(default=False),
    remove: bool = Query(default=False),
) -> dict[str, Any]:
    try:
        job = download_manager.cancel_job(
            db,
            job_id,
            delete_partial=delete_partial,
            remove=remove,
        )
    except DownloadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return {"job": job, "removed": remove}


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
    config: Annotated[ChassisConfig, Depends(get_config)],
    db: Annotated[Session, Depends(get_db)],
    payload: ImportModelsRequest | None = None,
) -> dict[str, Any]:
    raw_path = (payload.path or "").strip() if payload else ""
    recursive = payload.recursive if payload else True
    if raw_path:
        expanded = Path(raw_path).expanduser()
        target = expanded if expanded.is_absolute() else config.resolve_path(raw_path)
    else:
        target = config.models_dir
        target.mkdir(parents=True, exist_ok=True)
    try:
        imported = import_local_models(
            db,
            target_path=target,
            recursive=recursive,
        )
    except ModelImportError as exc:
        status_code = (
            status.HTTP_404_NOT_FOUND
            if exc.code in ("path_not_found", "no_models_found")
            else status.HTTP_400_BAD_REQUEST
        )
        raise HTTPException(status_code=status_code, detail=exc.message) from exc

    preset_summary: dict[str, Any] | None = None
    expanded_target = target.resolve()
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
def remove_model(
    model_id: str,
    config: Annotated[ChassisConfig, Depends(get_config)],
    db: Annotated[Session, Depends(get_db)],
    delete_file: bool = Query(default=False),
) -> dict[str, Any]:
    try:
        deleted = delete_model(
            db,
            model_id,
            delete_file=delete_file,
            allowed_dir=config.models_dir,
        )
    except ModelImportError as exc:
        status_code = (
            status.HTTP_400_BAD_REQUEST
            if exc.code in ("outside_models_dir", "delete_file_failed")
            else status.HTTP_409_CONFLICT
        )
        raise HTTPException(
            status_code=status_code,
            detail=exc.message,
        ) from exc
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Model '{model_id}' not found.",
        )
    return {"deleted": True, "id": model_id, "file_deleted": delete_file}
