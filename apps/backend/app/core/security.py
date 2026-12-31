"""Local API key generation, hashing, verification, and rotation."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import shutil
import subprocess
from pathlib import Path

from sqlalchemy.orm import Session

from app.core.config import ChassisConfig
from app.models.setting import Setting

_HASH_KEY = "security.api_key_hash"
_PREFIX_KEY = "security.api_key_prefix"


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def _key_file_path(config: ChassisConfig) -> Path:
    return config.data_dir / ".local_api_key"


def _write_local_key_file(path: Path, raw_key: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(raw_key, encoding="utf-8")
    if os.name != "nt":
        os.chmod(path, 0o600)
        return
    icacls = shutil.which("icacls")
    username = os.environ.get("USERNAME")
    if icacls and username:
        try:
            subprocess.run(
                [icacls, str(path), "/inheritance:r", "/grant:r", f"{username}:F"],
                capture_output=True,
                timeout=3,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            pass


def _store_key_hash(db: Session, raw_key: str) -> None:
    digest = hash_api_key(raw_key)
    prefix = f"{raw_key[:13]}..." if len(raw_key) > 13 else raw_key

    for key, value in ((_HASH_KEY, digest), (_PREFIX_KEY, prefix)):
        row = db.get(Setting, key)
        if row is None:
            db.add(Setting(key=key, value_json=value))
        else:
            row.value_json = value
    db.commit()


def ensure_local_api_key(db: Session, config: ChassisConfig) -> str | None:
    """Ensure a local API key exists on first startup; returns prefix hint."""
    existing_hash = db.get(Setting, _HASH_KEY)
    key_file = _key_file_path(config)

    if existing_hash is not None and isinstance(existing_hash.value_json, str):
        prefix_row = db.get(Setting, _PREFIX_KEY)
        return str(prefix_row.value_json) if prefix_row else None

    if key_file.is_file():
        saved = key_file.read_text(encoding="utf-8").strip()
        if saved:
            _store_key_hash(db, saved)
            return f"{saved[:13]}..."

    new_key = f"ch_local_{secrets.token_urlsafe(24)}"
    _write_local_key_file(key_file, new_key)
    _store_key_hash(db, new_key)
    return f"{new_key[:13]}..."


def get_api_key_metadata(db: Session) -> dict[str, str | bool]:
    prefix_row = db.get(Setting, _PREFIX_KEY)
    hash_row = db.get(Setting, _HASH_KEY)
    return {
        "configured": hash_row is not None,
        "prefix": str(prefix_row.value_json) if prefix_row else "",
    }


def reveal_local_api_key(db: Session, config: ChassisConfig) -> str | None:
    """Return the plaintext local API key when explicitly requested."""
    key_file = _key_file_path(config)
    if not key_file.is_file():
        return None
    raw = key_file.read_text(encoding="utf-8").strip()
    hash_row = db.get(Setting, _HASH_KEY)
    if not raw or hash_row is None:
        return None
    if not hmac.compare_digest(hash_api_key(raw), str(hash_row.value_json)):
        return None
    return raw


def rotate_local_api_key(db: Session, config: ChassisConfig) -> dict[str, str]:
    """Generate and persist a new random local API key."""
    new_key = f"ch_local_{secrets.token_urlsafe(24)}"
    _write_local_key_file(_key_file_path(config), new_key)
    _store_key_hash(db, new_key)
    prefix = f"{new_key[:13]}..."
    return {"api_key": new_key, "prefix": prefix}


def verify_bearer_token(db: Session, token: str) -> bool:
    """Constant-time verification of a bearer token against the stored SHA-256 hash."""
    if not token:
        return False
    hash_row = db.get(Setting, _HASH_KEY)
    if hash_row is None or not isinstance(hash_row.value_json, str):
        return False
    return hmac.compare_digest(hash_api_key(token), hash_row.value_json)
