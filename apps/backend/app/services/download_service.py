"""Hugging Face GGUF search, metadata inspection, and resumable downloads."""

from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import time
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import ChassisConfig
from app.core.exceptions import ChassisError
from app.models.download_job import DownloadJob
from app.models.model import Model
from app.services.model_service import _PARAMS_RE, _QUANT_RE, is_valid_gguf_file

logger = logging.getLogger("chassis.downloads")

DEFAULT_HF_BASE_URL = "https://huggingface.co"
_REPO_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._-]*/[a-zA-Z0-9][a-zA-Z0-9._-]*$")
_SEGMENT_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._+-]*$")
_FREE_SPACE_MARGIN_BYTES = 64 * 1024 * 1024
_CHUNK_SIZE = 1024 * 1024
_DB_UPDATE_INTERVAL_S = 0.4


class DownloadError(ChassisError):
    """Raised when a Hugging Face search or model download operation fails."""

    def __init__(
        self,
        message: str,
        code: str = "download_error",
        status_code: int = 400,
    ) -> None:
        super().__init__(message, code=code)
        self.status_code = status_code


def _validate_repo_id(repo_id: str) -> str:
    cleaned = repo_id.strip()
    if ".." in cleaned or not _REPO_ID_RE.match(cleaned):
        raise DownloadError(
            "Invalid Hugging Face repository ID. Expected 'owner/repo'.",
            code="invalid_repo_id",
            status_code=400,
        )
    return cleaned


def _validate_gguf_filename(filename: str) -> str:
    cleaned = filename.strip().replace("\\", "/")
    if not cleaned or cleaned.startswith("/") or ".." in cleaned:
        raise DownloadError(
            "Invalid GGUF filename.",
            code="invalid_filename",
            status_code=400,
        )
    posix = PurePosixPath(cleaned)
    if not posix.name.lower().endswith(".gguf"):
        raise DownloadError(
            "Only .gguf model files can be downloaded.",
            code="invalid_model_format",
            status_code=400,
        )
    for part in posix.parts:
        if not _SEGMENT_RE.match(part):
            raise DownloadError(
                f"Unsafe path segment '{part}' in filename.",
                code="invalid_filename",
                status_code=400,
            )
    return str(posix)


def _extract_license(tags: Any) -> str | None:
    if not isinstance(tags, list):
        return None
    for tag in tags:
        if isinstance(tag, str) and tag.startswith("license:"):
            lic = tag.split(":", 1)[1].strip()
            if lic:
                return lic
    return None


def _extract_file_meta(filename: str) -> tuple[str | None, str | None, bool]:
    stem = Path(filename).stem
    quant_match = _QUANT_RE.search(stem)
    params_match = _PARAMS_RE.search(stem)
    is_mmproj = "mmproj" in Path(filename).name.lower()
    return (
        quant_match.group(1).upper() if quant_match else None,
        params_match.group(1).upper() if params_match else None,
        is_mmproj,
    )


def _parse_content_range_total(header_value: str | None) -> int | None:
    if not header_value or "/" not in header_value:
        return None
    total_str = header_value.rsplit("/", 1)[1].strip()
    if total_str.isdigit():
        return int(total_str)
    return None


def _safe_destination_path(models_dir: Path, repo_id: str, filename: str) -> Path:
    root = models_dir.resolve()
    owner, repo = repo_id.split("/", 1)
    dest = (root / owner / repo / Path(*PurePosixPath(filename).parts)).resolve()
    try:
        dest.relative_to(root)
    except ValueError as exc:
        raise DownloadError(
            "Resolved download path escapes models directory.",
            code="invalid_path",
            status_code=400,
        ) from exc
    return dest


def _check_disk_space(models_dir: Path, required_bytes: int | None) -> dict[str, int]:
    models_dir.mkdir(parents=True, exist_ok=True)
    usage = shutil.disk_usage(models_dir)
    if required_bytes is not None and required_bytes > 0:
        needed = required_bytes + _FREE_SPACE_MARGIN_BYTES
        if usage.free < needed:
            free_gb = usage.free / (1024**3)
            need_gb = needed / (1024**3)
            raise DownloadError(
                f"Insufficient disk space: {free_gb:.2f} GiB free, "
                f"need at least {need_gb:.2f} GiB.",
                code="insufficient_disk_space",
                status_code=507,
            )
    return {"total_bytes": usage.total, "free_bytes": usage.free, "used_bytes": usage.used}


class DownloadManager:
    """Manages Hugging Face GGUF discovery and resumable background downloads."""

    def __init__(
        self,
        config: ChassisConfig,
        session_factory: sessionmaker[Session],
        hf_base_url: str = DEFAULT_HF_BASE_URL,
    ) -> None:
        self._config = config
        self._session_factory = session_factory
        self._hf_base_url = hf_base_url.rstrip("/")
        self._lock = threading.Lock()
        self._cancel_events: dict[str, threading.Event] = {}
        self._threads: dict[str, threading.Thread] = {}

    def _build_headers(self, hf_token: str | None = None) -> dict[str, str]:
        headers = {"User-Agent": "chassis-local-orchestrator/0.1"}
        token = (hf_token or "").strip()
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    def search_hf_models(
        self,
        query: str,
        limit: int = 12,
        hf_token: str | None = None,
    ) -> list[dict[str, Any]]:
        cleaned_query = query.strip()
        if not cleaned_query:
            raise DownloadError("Search query cannot be empty.", code="invalid_query")
        bounded_limit = max(1, min(limit, 30))
        params = {
            "search": cleaned_query,
            "filter": "gguf",
            "sort": "downloads",
            "direction": "-1",
            "limit": str(bounded_limit),
            "full": "false",
        }
        try:
            with httpx.Client(timeout=20.0, follow_redirects=True) as client:
                res = client.get(
                    f"{self._hf_base_url}/api/models",
                    params=params,
                    headers=self._build_headers(hf_token),
                )
        except httpx.TimeoutException as exc:
            raise DownloadError(
                "Hugging Face search timed out.",
                code="hf_timeout",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            raise DownloadError(
                f"Unable to reach Hugging Face Hub: {exc}",
                code="hf_unreachable",
                status_code=502,
            ) from exc

        if res.status_code >= 400:
            raise DownloadError(
                f"Hugging Face returned HTTP {res.status_code} during search.",
                code="hf_error",
                status_code=502,
            )

        try:
            raw_items = res.json()
        except ValueError as exc:
            raise DownloadError(
                "Invalid JSON response from Hugging Face search.",
                code="hf_invalid_response",
                status_code=502,
            ) from exc

        if not isinstance(raw_items, list):
            return []

        results: list[dict[str, Any]] = []
        for item in raw_items:
            if not isinstance(item, dict):
                continue
            repo_id = item.get("id")
            if not isinstance(repo_id, str) or not _REPO_ID_RE.match(repo_id):
                continue
            tags = item.get("tags") or []
            results.append(
                {
                    "id": repo_id,
                    "author": item.get("author") or repo_id.split("/", 1)[0],
                    "downloads": int(item.get("downloads") or 0),
                    "likes": int(item.get("likes") or 0),
                    "last_modified": item.get("lastModified"),
                    "pipeline_tag": item.get("pipeline_tag"),
                    "license": _extract_license(tags),
                    "gated": bool(item.get("gated", False)),
                }
            )
        return results

    def list_repo_gguf_files(
        self,
        repo_id: str,
        hf_token: str | None = None,
    ) -> dict[str, Any]:
        safe_repo = _validate_repo_id(repo_id)
        headers = self._build_headers(hf_token)
        try:
            with httpx.Client(timeout=20.0, follow_redirects=True) as client:
                meta_res = client.get(
                    f"{self._hf_base_url}/api/models/{safe_repo}",
                    headers=headers,
                )
                if meta_res.status_code == 404:
                    raise DownloadError(
                        f"Repository '{safe_repo}' was not found on Hugging Face.",
                        code="repo_not_found",
                        status_code=404,
                    )
                if meta_res.status_code >= 400:
                    raise DownloadError(
                        f"Hugging Face returned HTTP {meta_res.status_code} for '{safe_repo}'.",
                        code="hf_error",
                        status_code=502,
                    )
                repo_meta = meta_res.json()

                tree_res = client.get(
                    f"{self._hf_base_url}/api/models/{safe_repo}/tree/main",
                    params={"recursive": "true"},
                    headers=headers,
                )
                tree_items = tree_res.json() if tree_res.status_code == 200 else []
        except DownloadError:
            raise
        except httpx.TimeoutException as exc:
            raise DownloadError(
                "Timed out fetching repository files from Hugging Face.",
                code="hf_timeout",
                status_code=504,
            ) from exc
        except httpx.RequestError as exc:
            raise DownloadError(
                f"Unable to reach Hugging Face Hub: {exc}",
                code="hf_unreachable",
                status_code=502,
            ) from exc
        except ValueError as exc:
            raise DownloadError(
                "Invalid JSON response from Hugging Face.",
                code="hf_invalid_response",
                status_code=502,
            ) from exc

        sizes_by_path: dict[str, int | None] = {}
        if isinstance(tree_items, list):
            for entry in tree_items:
                if not isinstance(entry, dict) or entry.get("type") != "file":
                    continue
                path = entry.get("path")
                if not isinstance(path, str):
                    continue
                lfs = entry.get("lfs")
                lfs_size = lfs.get("size") if isinstance(lfs, dict) else None
                raw_size = lfs_size if isinstance(lfs_size, int) else entry.get("size")
                sizes_by_path[path] = int(raw_size) if isinstance(raw_size, int) else None

        if not sizes_by_path and isinstance(repo_meta, dict):
            for sib in repo_meta.get("siblings") or []:
                if isinstance(sib, dict) and isinstance(sib.get("rfilename"), str):
                    sizes_by_path[sib["rfilename"]] = None

        files: list[dict[str, Any]] = []
        for path, size_bytes in sizes_by_path.items():
            if not path.lower().endswith(".gguf"):
                continue
            quant, params, is_mmproj = _extract_file_meta(path)
            files.append(
                {
                    "filename": path,
                    "size_bytes": size_bytes,
                    "quantization": quant,
                    "parameters": params,
                    "is_mmproj": is_mmproj,
                }
            )
        files.sort(key=lambda item: (item["is_mmproj"], item["size_bytes"] or 0, item["filename"]))

        tags = repo_meta.get("tags") if isinstance(repo_meta, dict) else []
        disk = _check_disk_space(self._config.models_dir, None)
        return {
            "repo_id": safe_repo,
            "license": _extract_license(tags),
            "gated": bool(repo_meta.get("gated", False)) if isinstance(repo_meta, dict) else False,
            "downloads": int(repo_meta.get("downloads") or 0)
            if isinstance(repo_meta, dict)
            else 0,
            "files": files,
            "disk": disk,
        }

    def reconcile_interrupted_jobs(self, db: Session) -> int:
        rows = db.execute(
            select(DownloadJob).where(DownloadJob.status.in_(("queued", "downloading")))
        ).scalars().all()
        for job in rows:
            part_path = Path(f"{job.destination_path}.part")
            if part_path.is_file():
                job.downloaded_bytes = part_path.stat().st_size
            job.status = "failed"
            job.error = "Interrupted when Chassis stopped. Resume to continue."
        if rows:
            db.commit()
        return len(rows)

    def _serialize_job(self, db: Session, job: DownloadJob) -> dict[str, Any]:
        model = db.get(Model, job.model_id)
        total = job.total_bytes
        downloaded = job.downloaded_bytes
        progress_percent: float | None = None
        if total and total > 0:
            progress_percent = round(min(100.0, (downloaded / total) * 100.0), 1)
        part_path = Path(f"{job.destination_path}.part")
        try:
            part_size = part_path.stat().st_size
            part_exists = True
        except OSError:
            part_size = 0
            part_exists = False
        part_valid = (
            not part_exists
            or part_size < 4
            or is_valid_gguf_file(part_path)
        )
        return {
            "id": job.id,
            "model_id": job.model_id,
            "model_name": model.name if model else Path(job.destination_path).stem,
            "repository": model.repository if model else None,
            "filename": model.filename if model else Path(job.destination_path).name,
            "source_url": job.source_url,
            "destination_path": job.destination_path,
            "total_bytes": total,
            "downloaded_bytes": downloaded,
            "progress_percent": progress_percent,
            "status": job.status,
            "error": job.error,
            "resumable": (
                job.status in ("cancelled", "failed")
                and (part_exists or downloaded == 0)
                and part_valid
            ),
        }

    def list_jobs(self, db: Session, limit: int = 30) -> list[dict[str, Any]]:
        clamped = max(1, min(limit, 100))
        active_rows = db.execute(
            select(DownloadJob).where(DownloadJob.status.in_(("downloading", "queued")))
        ).scalars().all()
        active_ids = {row.id for row in active_rows}
        remaining = max(0, clamped - len(active_rows))
        other_rows: list[DownloadJob] = []
        if remaining > 0:
            stmt = select(DownloadJob)
            if active_ids:
                stmt = stmt.where(DownloadJob.id.notin_(active_ids))
            other_rows = db.execute(
                stmt.order_by(desc(DownloadJob.id)).limit(remaining)
            ).scalars().all()
        order = {"downloading": 0, "queued": 1, "failed": 2, "cancelled": 3, "completed": 4}
        rows_sorted = sorted([*active_rows, *other_rows], key=lambda r: order.get(r.status, 5))
        return [self._serialize_job(db, row) for row in rows_sorted]

    def get_job(self, db: Session, job_id: str) -> dict[str, Any] | None:
        row = db.get(DownloadJob, job_id)
        if row is None:
            return None
        return self._serialize_job(db, row)

    def start_download(
        self,
        db: Session,
        repo_id: str,
        filename: str,
        expected_size_bytes: int | None = None,
        license_id: str | None = None,
        hf_token: str | None = None,
    ) -> dict[str, Any]:
        safe_repo = _validate_repo_id(repo_id)
        safe_file = _validate_gguf_filename(filename)
        dest_path = _safe_destination_path(self._config.models_dir, safe_repo, safe_file)
        part_path = Path(f"{dest_path}.part")

        with self._lock:
            existing_job = db.execute(
                select(DownloadJob).where(
                    DownloadJob.destination_path == str(dest_path),
                    DownloadJob.status.in_(("queued", "downloading")),
                )
            ).scalars().first()
            if existing_job is not None:
                return {"job": self._serialize_job(db, existing_job), "already_exists": False}

            quant, params, _is_mmproj = _extract_file_meta(safe_file)
            stem = Path(safe_file).stem
            existing_model = db.execute(
                select(Model).where(Model.local_path == str(dest_path))
            ).scalar_one_or_none()

            # Already downloaded and valid on disk
            if is_valid_gguf_file(dest_path) and (
                expected_size_bytes is None or dest_path.stat().st_size == expected_size_bytes
            ):
                actual_size = dest_path.stat().st_size
                if existing_model is None:
                    existing_model = Model(
                        name=stem,
                        provider="huggingface",
                        repository=safe_repo,
                        filename=Path(safe_file).name,
                        local_path=str(dest_path),
                        format="GGUF",
                        quantization=quant,
                        parameters=params,
                        file_size_bytes=actual_size,
                        license=license_id,
                        download_status="completed",
                    )
                    db.add(existing_model)
                else:
                    existing_model.download_status = "completed"
                    existing_model.file_size_bytes = actual_size
                    if license_id and not existing_model.license:
                        existing_model.license = license_id
                db.flush()
                done_job = db.execute(
                    select(DownloadJob)
                    .where(
                        DownloadJob.destination_path == str(dest_path),
                        DownloadJob.status == "completed",
                    )
                    .order_by(desc(DownloadJob.id))
                ).scalars().first()
                if done_job is None:
                    done_job = DownloadJob(
                        model_id=existing_model.id,
                        source_url=self._build_download_url(safe_repo, safe_file),
                        destination_path=str(dest_path),
                        total_bytes=actual_size,
                        downloaded_bytes=actual_size,
                        status="completed",
                    )
                    db.add(done_job)
                db.commit()
                return {"job": self._serialize_job(db, done_job), "already_exists": True}

            existing_part = part_path.stat().st_size if part_path.is_file() else 0
            remaining = (
                max(0, expected_size_bytes - existing_part)
                if expected_size_bytes is not None
                else None
            )
            _check_disk_space(self._config.models_dir, remaining)

            if existing_model is None:
                existing_model = Model(
                    name=stem,
                    provider="huggingface",
                    repository=safe_repo,
                    filename=Path(safe_file).name,
                    local_path=str(dest_path),
                    format="GGUF",
                    quantization=quant,
                    parameters=params,
                    file_size_bytes=expected_size_bytes,
                    license=license_id,
                    download_status="downloading",
                )
                db.add(existing_model)
                db.flush()
            else:
                existing_model.repository = safe_repo
                existing_model.quantization = quant
                existing_model.parameters = params
                existing_model.download_status = "downloading"
                if expected_size_bytes is not None:
                    existing_model.file_size_bytes = expected_size_bytes
                if license_id:
                    existing_model.license = license_id

            job = DownloadJob(
                model_id=existing_model.id,
                source_url=self._build_download_url(safe_repo, safe_file),
                destination_path=str(dest_path),
                total_bytes=expected_size_bytes,
                downloaded_bytes=existing_part,
                status="queued",
            )
            db.add(job)
            db.commit()
            db.refresh(job)

        self._spawn_worker(job.id, hf_token=hf_token)
        return {"job": self._serialize_job(db, job), "already_exists": False}

    def resume_job(
        self,
        db: Session,
        job_id: str,
        hf_token: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            job = db.get(DownloadJob, job_id)
            if job is None:
                raise DownloadError(
                    f"Download job '{job_id}' not found.",
                    code="job_not_found",
                    status_code=404,
                )
            if job.status in ("queued", "downloading"):
                return self._serialize_job(db, job)
            if job.status == "completed":
                raise DownloadError(
                    "Download job is already completed.",
                    code="job_completed",
                    status_code=409,
                )
            conflicting = db.execute(
                select(DownloadJob).where(
                    DownloadJob.destination_path == job.destination_path,
                    DownloadJob.id != job.id,
                    DownloadJob.status.in_(("queued", "downloading")),
                )
            ).scalars().first()
            if conflicting is not None:
                raise DownloadError(
                    "Another download for this file is already in progress.",
                    code="download_in_progress",
                    status_code=409,
                )
            part_path = Path(f"{job.destination_path}.part")
            try:
                existing_part = part_path.stat().st_size
                part_exists = True
            except OSError:
                existing_part = 0
                part_exists = False
            if part_exists and existing_part >= 4 and not is_valid_gguf_file(part_path):
                raise DownloadError(
                    "Partial download file is corrupt. Delete or start a fresh download.",
                    code="corrupt_partial_download",
                    status_code=409,
                )
            remaining = (
                max(0, job.total_bytes - existing_part) if job.total_bytes is not None else None
            )
            _check_disk_space(self._config.models_dir, remaining)

            job.downloaded_bytes = existing_part
            job.status = "queued"
            job.error = None
            model = db.get(Model, job.model_id)
            if model is not None:
                model.download_status = "downloading"
            db.commit()
            db.refresh(job)

        self._spawn_worker(job.id, hf_token=hf_token)
        return self._serialize_job(db, job)

    def cancel_job(
        self,
        db: Session,
        job_id: str,
        delete_partial: bool = False,
        remove: bool = False,
    ) -> dict[str, Any]:
        job = db.get(DownloadJob, job_id)
        if job is None:
            raise DownloadError(
                f"Download job '{job_id}' not found.",
                code="job_not_found",
                status_code=404,
            )

        with self._lock:
            event = self._cancel_events.get(job_id)
            thread = self._threads.get(job_id)
        if event is not None:
            event.set()
        if thread is not None and thread.is_alive():
            thread.join(timeout=5.0)

        db.refresh(job)
        if job.status in ("queued", "downloading"):
            job.status = "cancelled"
            job.error = "Cancelled by user."
        part_path = Path(f"{job.destination_path}.part")
        try:
            if delete_partial and part_path.is_file():
                part_path.unlink()
                job.downloaded_bytes = 0
            elif part_path.is_file():
                job.downloaded_bytes = part_path.stat().st_size
        except OSError:
            try:
                if part_path.is_file():
                    job.downloaded_bytes = part_path.stat().st_size
            except OSError:
                pass

        model = db.get(Model, job.model_id)
        if model is not None and job.status != "completed":
            model.download_status = job.status

        serialized = self._serialize_job(db, job)
        if remove:
            model_id = job.model_id
            db.delete(job)
            db.flush()
            if (
                model is not None
                and model.provider == "huggingface"
                and model.download_status != "completed"
                and (not model.local_path or not Path(model.local_path).is_file())
            ):
                other_job = db.execute(
                    select(DownloadJob).where(DownloadJob.model_id == model_id)
                ).scalars().first()
                if other_job is None:
                    db.delete(model)

        db.commit()
        return serialized

    def _build_download_url(self, repo_id: str, filename: str) -> str:
        quoted = quote(filename, safe="/")
        return f"{self._hf_base_url}/{repo_id}/resolve/main/{quoted}"

    def _spawn_worker(self, job_id: str, hf_token: str | None = None) -> None:
        with self._lock:
            prev = self._cancel_events.get(job_id)
            prev_thread = self._threads.get(job_id)
            if prev is not None:
                prev.set()
        if prev_thread is not None and prev_thread.is_alive():
            prev_thread.join(timeout=2.0)

        cancel_event = threading.Event()
        with self._lock:
            self._cancel_events[job_id] = cancel_event
            thread = threading.Thread(
                target=self._run_download,
                args=(job_id, cancel_event, hf_token),
                name=f"chassis-dl-{job_id[:8]}",
                daemon=True,
            )
            self._threads[job_id] = thread
        thread.start()

    def _run_download(
        self,
        job_id: str,
        cancel_event: threading.Event,
        hf_token: str | None,
    ) -> None:
        try:
            with self._session_factory() as db:
                job = db.get(DownloadJob, job_id)
                if job is None or job.status == "cancelled" or cancel_event.is_set():
                    return
                source_url = job.source_url
                expected_job_total = job.total_bytes
                dest_path = Path(job.destination_path)
                part_path = Path(f"{dest_path}.part")
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                existing_bytes = part_path.stat().st_size if part_path.is_file() else 0
                job.status = "downloading"
                job.downloaded_bytes = existing_bytes
                job.error = None
                db.commit()

            headers = self._build_headers(hf_token)
            if existing_bytes > 0:
                headers["Range"] = f"bytes={existing_bytes}-"

            with httpx.Client(
                timeout=httpx.Timeout(connect=20.0, read=60.0, write=30.0, pool=20.0),
                follow_redirects=True,
            ) as client:
                with client.stream("GET", source_url, headers=headers) as res:
                    if res.status_code == 416 and part_path.is_file():
                        total_416 = _parse_content_range_total(res.headers.get("Content-Range"))
                        part_size = part_path.stat().st_size
                        matches_expected = (
                            total_416 is not None and part_size == total_416
                        ) or (
                            total_416 is None
                            and expected_job_total is not None
                            and part_size == expected_job_total
                            and is_valid_gguf_file(part_path)
                        )
                        if matches_expected:
                            self._finalize_download(job_id, part_path, dest_path, cancel_event)
                        else:
                            self._mark_job_error(
                                job_id,
                                "Range resume rejected (file size mismatch). Restart download.",
                                status="failed",
                                downloaded_bytes=part_size,
                            )
                        return

                    if res.status_code in (401, 403):
                        self._mark_job_error(
                            job_id,
                            "Access denied by Hugging Face (gated or private model). "
                            "Provide a token to download.",
                            status="failed",
                        )
                        return
                    if res.status_code == 404:
                        self._mark_job_error(
                            job_id,
                            "Model file not found on Hugging Face.",
                            status="failed",
                        )
                        return
                    if res.status_code not in (200, 206):
                        self._mark_job_error(
                            job_id,
                            f"Hugging Face returned HTTP {res.status_code}.",
                            status="failed",
                        )
                        return

                    is_resume = res.status_code == 206 and existing_bytes > 0
                    mode = "ab" if is_resume else "wb"
                    written = existing_bytes if is_resume else 0
                    total_bytes: int | None = None
                    if is_resume:
                        cr_header = (res.headers.get("Content-Range") or "").strip()
                        if not cr_header.lower().startswith("bytes "):
                            self._mark_job_error(
                                job_id,
                                "Upstream 206 response missing valid Content-Range header.",
                                status="failed",
                                downloaded_bytes=existing_bytes,
                            )
                            return
                        range_part = cr_header[6:].split("/", 1)[0]
                        start_str = range_part.split("-", 1)[0].strip()
                        if not start_str.isdigit() or int(start_str) != existing_bytes:
                            self._mark_job_error(
                                job_id,
                                "Upstream Content-Range offset did not match local .part file.",
                                status="failed",
                                downloaded_bytes=existing_bytes,
                            )
                            return
                        total_bytes = _parse_content_range_total(cr_header)
                    else:
                        cl = res.headers.get("Content-Length")
                        if cl and cl.isdigit():
                            total_bytes = int(cl)

                    if total_bytes is not None:
                        _check_disk_space(self._config.models_dir, max(0, total_bytes - written))
                        with self._session_factory() as db:
                            job = db.get(DownloadJob, job_id)
                            if job is not None:
                                job.total_bytes = total_bytes
                                job.downloaded_bytes = written
                                db.commit()

                    last_update = time.monotonic()
                    with part_path.open(mode) as fh:
                        for chunk in res.iter_bytes(chunk_size=_CHUNK_SIZE):
                            if cancel_event.is_set():
                                self._mark_job_error(
                                    job_id,
                                    "Cancelled by user.",
                                    status="cancelled",
                                    downloaded_bytes=written,
                                )
                                return
                            if not chunk:
                                continue
                            fh.write(chunk)
                            written += len(chunk)
                            now = time.monotonic()
                            if now - last_update >= _DB_UPDATE_INTERVAL_S:
                                last_update = now
                                with self._session_factory() as db:
                                    job = db.get(DownloadJob, job_id)
                                    if job is not None:
                                        job.downloaded_bytes = written
                                        db.commit()

            if cancel_event.is_set():
                self._mark_job_error(
                    job_id,
                    "Cancelled by user.",
                    status="cancelled",
                    downloaded_bytes=written,
                )
                return

            if total_bytes is not None and written != total_bytes:
                self._mark_job_error(
                    job_id,
                    f"Download ended early ({written}/{total_bytes} bytes). Resume to continue.",
                    status="failed",
                    downloaded_bytes=written,
                )
                return

            self._finalize_download(job_id, part_path, dest_path, cancel_event)
        except DownloadError as exc:
            self._mark_job_error(job_id, exc.message, status="failed")
        except httpx.TimeoutException:
            self._mark_job_error(
                job_id,
                "Download timed out. Resume to continue from saved bytes.",
                status="failed",
            )
        except httpx.RequestError as exc:
            self._mark_job_error(
                job_id,
                f"Network error during download: {exc}. Resume to continue.",
                status="failed",
            )
        except OSError as exc:
            self._mark_job_error(job_id, f"Disk error during download: {exc}", status="failed")
        finally:
            with self._lock:
                if self._cancel_events.get(job_id) is cancel_event:
                    self._cancel_events.pop(job_id, None)
                    self._threads.pop(job_id, None)

    def _finalize_download(
        self,
        job_id: str,
        part_path: Path,
        dest_path: Path,
        cancel_event: threading.Event | None = None,
    ) -> None:
        if cancel_event is not None and cancel_event.is_set():
            return
        with self._session_factory() as db:
            existing = db.get(DownloadJob, job_id)
            if existing is None or existing.status == "cancelled":
                return

        if not is_valid_gguf_file(part_path):
            self._mark_job_error(
                job_id,
                "Downloaded file failed GGUF header validation.",
                status="failed",
                downloaded_bytes=part_path.stat().st_size if part_path.is_file() else 0,
            )
            return

        os.replace(part_path, dest_path)
        final_size = dest_path.stat().st_size
        with self._session_factory() as db:
            job = db.get(DownloadJob, job_id)
            if job is None:
                return
            job.downloaded_bytes = final_size
            job.total_bytes = final_size
            job.status = "completed"
            job.error = None
            model = db.get(Model, job.model_id)
            if model is not None:
                model.local_path = str(dest_path)
                model.file_size_bytes = final_size
                model.download_status = "completed"
            db.commit()
        logger.info("Completed download job %s -> %s (%d bytes)", job_id, dest_path, final_size)

    def _mark_job_error(
        self,
        job_id: str,
        error: str,
        status: str,
        downloaded_bytes: int | None = None,
    ) -> None:
        with self._session_factory() as db:
            job = db.get(DownloadJob, job_id)
            if job is None:
                return
            if job.status == "cancelled" and status != "cancelled":
                return
            if downloaded_bytes is not None:
                job.downloaded_bytes = downloaded_bytes
            else:
                part_path = Path(f"{job.destination_path}.part")
                if part_path.is_file():
                    job.downloaded_bytes = part_path.stat().st_size
            job.status = status
            job.error = error
            model = db.get(Model, job.model_id)
            if model is not None and model.download_status != "completed":
                model.download_status = status
            db.commit()

    def shutdown(self) -> None:
        with self._lock:
            events = list(self._cancel_events.values())
            threads = list(self._threads.values())
        for ev in events:
            ev.set()
        for th in threads:
            if th.is_alive():
                th.join(timeout=3.0)
