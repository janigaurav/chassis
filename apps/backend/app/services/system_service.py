"""System info, health checks, and settings persistence services."""

from __future__ import annotations

import platform
import shutil
import time
from typing import Any

import psutil
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import ChassisConfig
from app.models.setting import Setting


def check_database_health(db: Session) -> tuple[bool, str | None]:
    """Verify SQLite connectivity via a minimal SELECT 1 query."""
    try:
        db.execute(text("SELECT 1"))
        return True, None
    except SQLAlchemyError as exc:
        return False, str(exc)


def get_system_health(config: ChassisConfig, db: Session, started_at: float) -> dict[str, Any]:
    """Build detailed health payload for /api/v1/system/health."""
    db_ok, db_error = check_database_health(db)
    uptime = max(0.0, time.monotonic() - started_at)
    return {
        "status": "ok" if db_ok else "degraded",
        "version": __version__,
        "uptime_seconds": round(uptime, 2),
        "database": {
            "status": "connected" if db_ok else "error",
            "path": str(config.database_path),
            "error": db_error,
        },
        "control_plane": {
            "host": config.app.host,
            "port": config.app.port,
        },
        "gateway": {
            "host": config.gateway.host,
            "port": config.gateway.port,
            "status": "planned_phase_2",
        },
        "privacy": {
            "external_access": config.security.external_access,
            "telemetry": config.security.telemetry,
        },
    }


def get_system_info(config: ChassisConfig) -> dict[str, Any]:
    """Collect best-effort baseline OS, CPU, RAM, and disk metrics."""
    mem = psutil.virtual_memory()
    models_dir = config.models_dir
    disk_target = models_dir if models_dir.exists() else config.repo_root
    disk = shutil.disk_usage(disk_target)

    logical_cores = psutil.cpu_count(logical=True) or 1
    physical_cores = psutil.cpu_count(logical=False) or logical_cores

    processor = platform.processor().strip() or platform.machine() or "Unknown CPU"

    return {
        "os": {
            "system": platform.system(),
            "release": platform.release(),
            "version": platform.version(),
            "architecture": platform.machine(),
        },
        "cpu": {
            "model": processor,
            "physical_cores": physical_cores,
            "logical_cores": logical_cores,
            "usage_percent": psutil.cpu_percent(interval=None),
        },
        "memory": {
            "total_bytes": mem.total,
            "available_bytes": mem.available,
            "used_bytes": mem.used,
            "used_percent": mem.percent,
        },
        "disk": {
            "path": str(models_dir),
            "total_bytes": disk.total,
            "free_bytes": disk.free,
            "used_bytes": disk.used,
        },
        "gpus": [],
        "available_backends": ["cpu"],
        "hardware_detection_note": (
            "Baseline CPU, RAM, and disk metrics active (Phase 0). "
            "GPU and runtime backend probing arrives in Phase 1."
        ),
    }


def get_persisted_settings(db: Session) -> dict[str, Any]:
    """Load persisted user setting overrides from SQLite."""
    rows = db.execute(select(Setting).order_by(Setting.key)).scalars().all()
    return {row.key: row.value_json for row in rows}


def upsert_persisted_settings(db: Session, updates: dict[str, Any]) -> dict[str, Any]:
    """Persist setting key-value pairs into SQLite and return all saved overrides."""
    for key, value in updates.items():
        existing = db.get(Setting, key)
        if existing is None:
            db.add(Setting(key=key, value_json=value))
        else:
            existing.value_json = value
    db.commit()
    return get_persisted_settings(db)
