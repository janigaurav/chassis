"""Model registry and local GGUF import service."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ChassisError
from app.models.download_job import DownloadJob
from app.models.model import Model
from app.models.runtime import RuntimeInstance
from app.models.setting import Setting

_GGUF_MAGIC = b"GGUF"
_SHARD_RE = re.compile(
    r"^(?P<prefix>.+)-(?P<index>\d{5})-of-(?P<total>\d{5})\.gguf$",
    re.IGNORECASE,
)
_QUANT_RE = re.compile(
    r"(IQ\d_[A-Z0-9_]+|Q\d+_[K0-9A-Z_]+|Q\d_0|F16|BF16|F32)",
    re.IGNORECASE,
)
_PARAMS_RE = re.compile(r"(?:^|[-_])(\d+(?:\.\d+)?[BM])(?:[-_.]|$)", re.IGNORECASE)


class ModelImportError(ChassisError):
    """Raised when a local model path cannot be validated or imported."""

    def __init__(self, message: str, code: str = "model_import_error") -> None:
        super().__init__(message, code=code)


def is_valid_gguf_file(path: Path) -> bool:
    """Verify the file exists and starts with the GGUF magic header."""
    if not path.is_file():
        return False
    try:
        with path.open("rb") as fh:
            return fh.read(4) == _GGUF_MAGIC
    except OSError:
        return False


def _mmproj_match_tokens(stem: str) -> set[str]:
    without_quant = _QUANT_RE.sub(" ", stem.lower())
    tokens: set[str] = set()
    for token in re.split(r"[-_.]+", without_quant):
        if len(token) < 2:
            continue
        if re.fullmatch(r"(?:iq|q)\d+[a-z0-9]*", token):
            continue
        tokens.add(token)
    return tokens


def find_sibling_mmproj(model_path: Path) -> Path | None:
    """Locate a multimodal projector GGUF in the same folder when present."""
    parent = model_path.parent
    if not parent.is_dir():
        return None
    candidates = [
        candidate
        for candidate in sorted(parent.glob("*.gguf"))
        if "mmproj" in candidate.name.lower() and is_valid_gguf_file(candidate)
    ]
    if not candidates:
        return None
    model_tokens = _mmproj_match_tokens(model_path.stem)
    if len(candidates) == 1:
        only_tokens = _mmproj_match_tokens(candidates[0].stem)
        generic_only = only_tokens <= {"mmproj", "model", "f16", "bf16", "q8", "q8_0", "f32"}
        return candidates[0] if (generic_only or (model_tokens & only_tokens)) else None

    best_candidate: Path | None = None
    best_score = 0
    tied = False
    for candidate in candidates:
        score = len(model_tokens & _mmproj_match_tokens(candidate.stem))
        if score > best_score:
            best_score = score
            best_candidate = candidate
            tied = False
        elif score == best_score and score > 0:
            tied = True
    if best_score == 0 or tied:
        return None
    return best_candidate


def _compute_model_size(model_path: Path) -> int:
    shard_match = _SHARD_RE.match(model_path.name)
    if not shard_match:
        return model_path.stat().st_size

    prefix = shard_match.group("prefix")
    total = shard_match.group("total")
    pattern = re.compile(
        rf"^{re.escape(prefix)}-\d{{5}}-of-{re.escape(total)}\.gguf$",
        re.IGNORECASE,
    )
    total_bytes = 0
    for sibling in model_path.parent.iterdir():
        if sibling.is_file() and pattern.match(sibling.name):
            total_bytes += sibling.stat().st_size
    return total_bytes or model_path.stat().st_size


def _extract_metadata(model_path: Path) -> dict[str, Any]:
    stem = model_path.stem
    shard_match = _SHARD_RE.match(model_path.name)
    if shard_match:
        stem = shard_match.group("prefix")

    quant_match = _QUANT_RE.search(stem)
    quantization = quant_match.group(1).upper() if quant_match else None

    params_match = _PARAMS_RE.search(stem)
    parameters = params_match.group(1).upper() if params_match else None

    return {
        "name": stem,
        "quantization": quantization,
        "parameters": parameters,
        "file_size_bytes": _compute_model_size(model_path),
    }


def _should_skip_gguf(path: Path) -> bool:
    name_lower = path.name.lower()
    if "mmproj" in name_lower:
        return True
    shard_match = _SHARD_RE.match(path.name)
    if shard_match and shard_match.group("index") != "00001":
        return True
    return False


def discover_gguf_files(target: Path, recursive: bool = True) -> list[Path]:
    """Resolve a single GGUF file or scan a directory for primary GGUF files."""
    resolved = target.expanduser().resolve()
    if not resolved.exists():
        raise ModelImportError(f"Path does not exist: {resolved}", code="path_not_found")

    if resolved.is_file():
        if resolved.suffix.lower() != ".gguf":
            raise ModelImportError(
                f"Expected a .gguf file, got: {resolved.name}",
                code="invalid_model_format",
            )
        if _should_skip_gguf(resolved):
            raise ModelImportError(
                f"File '{resolved.name}' is a projector or secondary shard, not a primary model.",
                code="invalid_primary_model",
            )
        if not is_valid_gguf_file(resolved):
            raise ModelImportError(
                f"File '{resolved.name}' does not have a valid GGUF header.",
                code="invalid_gguf_header",
            )
        return [resolved]

    if not resolved.is_dir():
        raise ModelImportError(f"Unsupported path type: {resolved}", code="invalid_path")

    iterator = resolved.rglob("*.gguf") if recursive else resolved.glob("*.gguf")
    discovered: list[Path] = []
    for candidate in sorted(iterator):
        if _should_skip_gguf(candidate):
            continue
        if is_valid_gguf_file(candidate):
            discovered.append(candidate.resolve())
    return discovered


def import_local_models(
    db: Session,
    target_path: Path,
    recursive: bool = True,
) -> list[Model]:
    """Import or refresh local GGUF model files into the SQLite registry."""
    gguf_files = discover_gguf_files(target_path, recursive=recursive)
    if not gguf_files:
        raise ModelImportError(
            f"No valid GGUF model files found in {target_path}",
            code="no_models_found",
        )

    imported: list[Model] = []
    for file_path in gguf_files:
        meta = _extract_metadata(file_path)
        local_path_str = str(file_path)
        existing = db.execute(
            select(Model).where(Model.local_path == local_path_str)
        ).scalar_one_or_none()

        if existing is None:
            model = Model(
                name=meta["name"],
                provider="local_filesystem",
                repository=None,
                filename=file_path.name,
                local_path=local_path_str,
                format="GGUF",
                quantization=meta["quantization"],
                parameters=meta["parameters"],
                file_size_bytes=meta["file_size_bytes"],
                download_status="completed",
            )
            db.add(model)
            imported.append(model)
        else:
            existing.name = meta["name"]
            existing.filename = file_path.name
            existing.quantization = meta["quantization"]
            existing.parameters = meta["parameters"]
            existing.file_size_bytes = meta["file_size_bytes"]
            existing.download_status = "completed"
            imported.append(existing)

    db.commit()
    for item in imported:
        db.refresh(item)
    return imported


def list_models(db: Session) -> list[Model]:
    return list(db.execute(select(Model).order_by(Model.name)).scalars().all())


def get_model(db: Session, model_id: str) -> Model | None:
    return db.get(Model, model_id)


def _delete_model_files(model_path: Path, allowed_dir: Path | None) -> None:
    resolved_target = model_path.resolve()
    if allowed_dir is not None:
        resolved_root = allowed_dir.resolve()
        if not resolved_target.is_relative_to(resolved_root):
            raise ModelImportError(
                f"Refusing to delete file outside configured models directory ({resolved_root}). "
                "Remove the entry instead to keep external files intact.",
                code="outside_models_dir",
            )
    else:
        resolved_root = None

    try:
        shard_match = _SHARD_RE.match(resolved_target.name)
        if shard_match and resolved_target.parent.is_dir():
            prefix = shard_match.group("prefix")
            total = shard_match.group("total")
            pattern = re.compile(
                rf"^{re.escape(prefix)}-\d{{5}}-of-{re.escape(total)}\.gguf$",
                re.IGNORECASE,
            )
            for sibling in list(resolved_target.parent.iterdir()):
                if sibling.is_file() and pattern.match(sibling.name):
                    sibling.unlink(missing_ok=True)
                    Path(f"{sibling}.part").unlink(missing_ok=True)
        else:
            resolved_target.unlink(missing_ok=True)
            Path(f"{resolved_target}.part").unlink(missing_ok=True)
    except OSError as exc:
        raise ModelImportError(
            f"Could not delete model file '{resolved_target}': {exc}",
            code="delete_file_failed",
        ) from exc

    if resolved_root is not None:
        parent = resolved_target.parent
        while parent != resolved_root and parent.is_relative_to(resolved_root):
            try:
                parent.rmdir()
            except OSError:
                break
            parent = parent.parent


def delete_model(
    db: Session,
    model_id: str,
    *,
    delete_file: bool = False,
    allowed_dir: Path | None = None,
) -> bool:
    model = db.get(Model, model_id)
    if model is None:
        return False
    active_instance = (
        db.execute(
            select(RuntimeInstance).where(
                RuntimeInstance.model_id == model_id,
                RuntimeInstance.status.in_(
                    ("starting", "loading", "ready", "unhealthy", "restarting")
                ),
            )
        )
        .scalars()
        .first()
    )
    if active_instance is not None:
        raise ModelImportError(
            "Stop the active runtime instance for this model before removing it.",
            code="model_in_use",
        )
    active_download = (
        db.execute(
            select(DownloadJob).where(
                DownloadJob.model_id == model_id,
                DownloadJob.status.in_(("queued", "downloading")),
            )
        )
        .scalars()
        .first()
    )
    if active_download is not None:
        raise ModelImportError(
            "Cancel the active download for this model before removing it.",
            code="model_downloading",
        )
    if delete_file and model.local_path:
        _delete_model_files(Path(model.local_path), allowed_dir=allowed_dir)
    profile_row = db.get(Setting, f"model_profile.{model_id}")
    if profile_row is not None:
        db.delete(profile_row)
    db.delete(model)
    db.commit()
    return True


def serialize_model(model: Model, profile: dict[str, Any] | None = None) -> dict[str, Any]:
    local_path = Path(model.local_path) if model.local_path else None
    file_exists = bool(local_path and local_path.is_file())
    mmproj = find_sibling_mmproj(local_path) if file_exists and local_path else None

    return {
        "id": model.id,
        "name": model.name,
        "provider": model.provider,
        "repository": model.repository,
        "filename": model.filename,
        "local_path": model.local_path,
        "mmproj_path": str(mmproj) if mmproj else None,
        "file_exists": file_exists,
        "format": model.format,
        "quantization": model.quantization,
        "architecture": model.architecture,
        "parameters": model.parameters,
        "context_length": model.context_length,
        "file_size_bytes": model.file_size_bytes,
        "license": model.license,
        "download_status": model.download_status,
        "profile": profile or {},
        "created_at": model.created_at.isoformat(),
        "updated_at": model.updated_at.isoformat(),
    }
