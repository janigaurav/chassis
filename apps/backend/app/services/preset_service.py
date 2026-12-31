"""llama.cpp models.ini preset parser and per-model runtime profile persistence."""

from __future__ import annotations

import configparser
import os
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ChassisError
from app.models.model import Model
from app.models.setting import Setting

_MODEL_PROFILE_PREFIX = "model_profile."
_PRESET_PREFIX = "llama_preset."


class PresetImportError(ChassisError):
    """Raised when a models.ini preset file cannot be read or parsed."""

    def __init__(self, message: str, code: str = "preset_import_error") -> None:
        super().__init__(message, code=code)


class ModelRuntimeProfile(BaseModel):
    """Validated per-model launch profile for llama-server."""

    preset_name: str | None = Field(default=None, max_length=128)
    device: str | None = Field(default=None, max_length=64)
    ctx_size: int | None = Field(default=None, ge=256, le=1048576)
    n_gpu_layers: str | None = Field(default=None, min_length=1, max_length=16)
    parallel: int | None = Field(default=None, ge=1, le=64)
    flash_attn: Literal["auto", "on", "off"] | None = None
    cache_type_k: str | None = Field(default=None, max_length=16)
    cache_type_v: str | None = Field(default=None, max_length=16)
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


def _parse_bool(raw: str) -> bool | None:
    lowered = raw.strip().lower()
    if lowered in ("1", "true", "yes", "on"):
        return True
    if lowered in ("0", "false", "no", "off"):
        return False
    return None


def _parse_int(raw: str) -> int | None:
    try:
        return int(raw.strip())
    except ValueError:
        return None


def _parse_float(raw: str) -> float | None:
    try:
        return float(raw.strip())
    except ValueError:
        return None


def _ini_dict_to_profile(section_name: str, values: dict[str, str]) -> ModelRuntimeProfile:
    data: dict[str, Any] = {"preset_name": section_name}

    if "device" in values and values["device"].strip():
        data["device"] = values["device"].strip()
    if "ctx-size" in values:
        data["ctx_size"] = _parse_int(values["ctx-size"])
    if "n-gpu-layers" in values and values["n-gpu-layers"].strip():
        data["n_gpu_layers"] = values["n-gpu-layers"].strip()
    if "parallel" in values:
        data["parallel"] = _parse_int(values["parallel"])
    if "flash-attn" in values:
        fa = values["flash-attn"].strip().lower()
        if fa in ("auto", "on", "off"):
            data["flash_attn"] = fa
    if "cache-type-k" in values and values["cache-type-k"].strip():
        data["cache_type_k"] = values["cache-type-k"].strip()
    if "cache-type-v" in values and values["cache-type-v"].strip():
        data["cache_type_v"] = values["cache-type-v"].strip()
    if "threads" in values:
        data["threads"] = _parse_int(values["threads"])
    if "fit" in values:
        fit = values["fit"].strip().lower()
        if fit in ("on", "off"):
            data["fit"] = fit
    if "fit-target" in values:
        data["fit_target"] = _parse_int(values["fit-target"])
    if "fit-ctx" in values:
        data["fit_ctx"] = _parse_int(values["fit-ctx"])
    if "mmproj-offload" in values:
        data["mmproj_offload"] = _parse_bool(values["mmproj-offload"])
    if "image-max-tokens" in values:
        data["image_max_tokens"] = _parse_int(values["image-max-tokens"])
    if "reasoning" in values:
        rea = values["reasoning"].strip().lower()
        if rea in ("on", "off", "auto"):
            data["reasoning"] = rea
    if "embeddings" in values:
        data["embeddings"] = _parse_bool(values["embeddings"])
    if "pooling" in values:
        pool = values["pooling"].strip().lower()
        if pool in ("none", "mean", "cls", "last", "rank"):
            data["pooling"] = pool
    if "temp" in values:
        data["temp"] = _parse_float(values["temp"])
    if "top-p" in values:
        data["top_p"] = _parse_float(values["top-p"])
    if "top-k" in values:
        data["top_k"] = _parse_int(values["top-k"])
    if "min-p" in values:
        data["min_p"] = _parse_float(values["min-p"])
    if "presence-penalty" in values:
        data["presence_penalty"] = _parse_float(values["presence-penalty"])
    if "repeat-penalty" in values:
        data["repeat_penalty"] = _parse_float(values["repeat-penalty"])
    if "spec-type" in values and values["spec-type"].strip():
        data["spec_type"] = values["spec-type"].strip()
    if "spec-ngram-mod-n-match" in values:
        data["spec_ngram_mod_n_match"] = _parse_int(values["spec-ngram-mod-n-match"])
    if "spec-ngram-mod-n-min" in values:
        data["spec_ngram_mod_n_min"] = _parse_int(values["spec-ngram-mod-n-min"])
    if "spec-ngram-mod-n-max" in values:
        data["spec_ngram_mod_n_max"] = _parse_int(values["spec-ngram-mod-n-max"])
    if "jinja" in values:
        data["jinja"] = _parse_bool(values["jinja"])

    cleaned = {k: v for k, v in data.items() if v is not None}
    return ModelRuntimeProfile(**cleaned)


def parse_models_ini(ini_path: Path) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    """Parse a llama-server models.ini file, returning global [*] defaults and sections."""
    resolved = ini_path.expanduser().resolve()
    if not resolved.is_file():
        raise PresetImportError(f"Preset file not found: {resolved}", code="preset_file_missing")

    parser = configparser.ConfigParser(interpolation=None, comment_prefixes=("#", ";"))
    try:
        parser.read(resolved, encoding="utf-8")
    except (configparser.Error, OSError) as exc:
        raise PresetImportError(f"Failed to parse {resolved}: {exc}") from exc

    defaults = dict(parser.items("*")) if parser.has_section("*") else {}
    sections: dict[str, dict[str, str]] = {}
    for section in parser.sections():
        if section == "*":
            continue
        merged = dict(defaults)
        merged.update(dict(parser.items(section)))
        sections[section] = merged
    return defaults, sections


def _norm_path(raw: str, base_dir: Path) -> str:
    candidate = Path(raw.strip())
    if not candidate.is_absolute():
        candidate = base_dir / candidate
    normalized = os.path.normpath(str(candidate))
    return normalized.lower() if os.name == "nt" else normalized


def _upsert_setting(db: Session, key: str, value: Any) -> None:
    row = db.get(Setting, key)
    if row is None:
        db.add(Setting(key=key, value_json=value))
    else:
        row.value_json = value


def get_model_profile(db: Session, model_id: str) -> dict[str, Any]:
    row = db.get(Setting, f"{_MODEL_PROFILE_PREFIX}{model_id}")
    if row is None or not isinstance(row.value_json, dict):
        return {}
    return dict(row.value_json)


def save_model_profile(db: Session, model_id: str, profile: ModelRuntimeProfile) -> dict[str, Any]:
    payload = profile.model_dump(exclude_none=True)
    _upsert_setting(db, f"{_MODEL_PROFILE_PREFIX}{model_id}", payload)
    if profile.ctx_size is not None:
        model = db.get(Model, model_id)
        if model is not None:
            model.context_length = profile.ctx_size
    db.commit()
    return payload


def list_presets(db: Session, model_id: str | None = None) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Setting).where(Setting.key.like(f"{_PRESET_PREFIX}%")).order_by(Setting.key)
    ).scalars().all()
    items: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row.value_json, dict):
            continue
        if model_id and row.value_json.get("model_id") != model_id:
            continue
        items.append(dict(row.value_json))
    return items


def import_models_ini(db: Session, ini_path: Path) -> dict[str, Any]:
    """Import sections from a llama.cpp models.ini into per-model profiles & presets."""
    resolved = ini_path.expanduser().resolve()
    base_dir = resolved.parent
    _defaults, sections = parse_models_ini(resolved)

    models = list(db.execute(select(Model)).scalars().all())
    by_path: dict[str, Model] = {}
    for model in models:
        if model.local_path:
            key = os.path.normpath(model.local_path)
            by_path[key.lower() if os.name == "nt" else key] = model

    imported_presets = 0
    matched_models: dict[str, list[tuple[str, ModelRuntimeProfile]]] = {}

    for section_name, values in sections.items():
        try:
            profile = _ini_dict_to_profile(section_name, values)
        except ValidationError as exc:
            first_error = exc.errors()[0] if exc.errors() else {}
            field = ".".join(str(part) for part in first_error.get("loc", ())) or "profile"
            reason = first_error.get("msg", "invalid value")
            raise PresetImportError(
                f"Preset [{section_name}] has invalid {field}: {reason}",
                code="invalid_preset_value",
            ) from exc
        raw_model = values.get("model", "").strip()
        matched_model = by_path.get(_norm_path(raw_model, base_dir)) if raw_model else None

        preset_payload = {
            "name": section_name,
            "model_id": matched_model.id if matched_model else None,
            "model_name": matched_model.name if matched_model else None,
            "source_file": str(resolved),
            "profile": profile.model_dump(exclude_none=True),
        }
        _upsert_setting(db, f"{_PRESET_PREFIX}{section_name}", preset_payload)
        imported_presets += 1

        if matched_model is not None:
            matched_models.setdefault(matched_model.id, []).append((section_name, profile))

    updated_model_ids: list[str] = []
    for model_id, candidates in matched_models.items():
        model = db.get(Model, model_id)
        if model is None:
            continue
        _, chosen_profile = candidates[0]
        for sec_name, sec_profile in candidates:
            if sec_name.lower() == model.name.lower():
                chosen_profile = sec_profile
                break
        _upsert_setting(
            db,
            f"{_MODEL_PROFILE_PREFIX}{model_id}",
            chosen_profile.model_dump(exclude_none=True),
        )
        if chosen_profile.ctx_size is not None:
            model.context_length = chosen_profile.ctx_size
        updated_model_ids.append(model_id)

    db.commit()
    return {
        "presets_file": str(resolved),
        "presets_imported": imported_presets,
        "models_matched": len(updated_model_ids),
    }
