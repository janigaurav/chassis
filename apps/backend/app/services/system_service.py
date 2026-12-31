"""System info, health checks, logs, and settings persistence services."""

from __future__ import annotations

import logging
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import psutil
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app import __version__
from app.core.config import ChassisConfig
from app.gateway.base import GatewayMetricsBuffer
from app.hardware import detect_hardware_snapshot, probe_nvidia_smi
from app.models.setting import Setting
from app.runtimes.llama_cpp import find_llama_server

logger = logging.getLogger("chassis.system")


def check_database_health(db: Session) -> tuple[bool, str | None]:
    """Verify SQLite connectivity via a minimal SELECT 1 query."""
    try:
        db.execute(text("SELECT 1"))
        return True, None
    except SQLAlchemyError:
        logger.exception("Database health check failed")
        return False, "Database query failed."


def get_system_health(
    config: ChassisConfig,
    db: Session,
    started_at: float,
    gateway_active: bool = False,
) -> dict[str, Any]:
    """Build detailed health payload for /api/v1/system/health."""
    db_ok, db_error = check_database_health(db)
    uptime = max(0.0, time.monotonic() - started_at)
    return {
        "status": "ok" if db_ok else "degraded",
        "version": __version__,
        "uptime_seconds": round(uptime, 2),
        "database": {
            "status": "connected" if db_ok else "error",
            "path": config.database_path.name,
            "error": db_error,
        },
        "control_plane": {
            "host": config.app.host,
            "port": config.app.port,
        },
        "gateway": {
            "host": config.gateway.host,
            "port": config.gateway.port,
            "status": "online" if gateway_active else "standalone",
        },
        "privacy": {
            "external_access": config.security.external_access,
            "api_key_required": config.gateway.api_key_required,
        },
    }


def _query_llama_devices_output(config: ChassisConfig) -> str | None:
    exe = find_llama_server(config.runtimes.llama_cpp.executable)
    if exe is None:
        return None
    try:
        completed = subprocess.run(
            [str(exe), "--list-devices"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        return f"{completed.stdout}\n{completed.stderr}"
    except (OSError, subprocess.SubprocessError):
        return None


def get_system_info(config: ChassisConfig) -> dict[str, Any]:
    """Collect OS, CPU, RAM, disk, and GPU/backend hardware snapshot."""
    llama_devices_output = _query_llama_devices_output(config)
    return detect_hardware_snapshot(
        models_dir=config.models_dir,
        fallback_dir=config.repo_root,
        llama_devices_output=llama_devices_output,
    )


def get_system_metrics(
    metrics: GatewayMetricsBuffer,
    started_at: float,
    runtimes: list[dict[str, Any]] | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Return local inference aggregates and lightweight host resource metrics."""
    mem = psutil.virtual_memory()
    gpus = [gpu.to_dict() for gpu in probe_nvidia_smi()]
    runtime_summaries = [
        {
            "id": rt["id"],
            "name": rt["name"],
            "type": rt["type"],
            "status": (
                rt["active_instance"]["status"]
                if rt.get("active_instance")
                else rt["status"]
            ),
            "model_name": (
                rt["active_instance"]["model_name"]
                if rt.get("active_instance")
                else None
            ),
            "endpoint": (
                rt["active_instance"]["endpoint"]
                if rt.get("active_instance")
                else rt.get("endpoint")
            ),
        }
        for rt in (runtimes or [])
    ]
    return {
        "timestamp": datetime.now(UTC).isoformat(),
        "uptime_seconds": round(max(0.0, time.monotonic() - started_at), 2),
        "summary": metrics.summary(),
        "requests": metrics.recent(limit=limit),
        "host": {
            "cpu_percent": round(float(psutil.cpu_percent(interval=None)), 1),
            "memory_total_bytes": mem.total,
            "memory_used_bytes": mem.used,
            "memory_available_bytes": mem.available,
            "memory_used_percent": round(float(mem.percent), 1),
            "gpus": gpus,
        },
        "runtimes": runtime_summaries,
        "privacy": {
            "prompts_stored": False,
            "local_only": True,
        },
    }


def read_control_plane_logs(logs_dir: Path, lines: int = 100) -> dict[str, Any]:
    log_file = logs_dir / "chassis.log"
    if not log_file.is_file():
        return {"log_path": str(log_file), "lines": []}
    clamped = max(1, min(lines, 1000))
    content = log_file.read_text(encoding="utf-8", errors="replace").splitlines()
    return {"log_path": str(log_file), "lines": content[-clamped:]}


def get_persisted_settings(db: Session) -> dict[str, Any]:
    """Load persisted user setting overrides from SQLite."""
    rows = db.execute(select(Setting).order_by(Setting.key)).scalars().all()
    hidden_prefixes = (
        "security.api_key_",
        "model_profile.",
        "llama_preset.",
        "runtime_secret.",
    )
    return {
        row.key: row.value_json
        for row in rows
        if not row.key.startswith(hidden_prefixes)
    }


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
