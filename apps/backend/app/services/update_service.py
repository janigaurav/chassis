"""Safe local-first self-update, backup, and restore service for Git checkouts."""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import subprocess
import threading
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app import __version__
from app.core.config import ChassisConfig
from app.core.exceptions import ChassisError
from app.models.database import run_migrations

logger = logging.getLogger("chassis.update")


class UpdateError(ChassisError):
    """Raised when an update check or apply operation cannot safely proceed."""

    def __init__(self, message: str, code: str = "update_error") -> None:
        super().__init__(message, code=code)


def _run_cmd(
    args: list[str],
    cwd: Path,
    timeout: float = 30.0,
) -> subprocess.CompletedProcess[str]:
    """Execute a structured command list without shell interpolation."""
    return subprocess.run(
        args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def _git_available(repo_root: Path) -> tuple[bool, str | None, str | None]:
    git_exe = shutil.which("git")
    if not git_exe:
        return False, None, "Git is not installed or not on PATH."
    if not (repo_root / ".git").exists():
        return False, None, "This installation is not a Git repository checkout."
    return True, git_exe, None


def _get_git_value(git_exe: str, repo_root: Path, *args: str) -> str | None:
    try:
        res = _run_cmd([git_exe, *args], cwd=repo_root, timeout=10.0)
    except (OSError, subprocess.SubprocessError):
        return None
    if res.returncode != 0:
        return None
    return res.stdout.strip() or None


def _is_working_tree_dirty(git_exe: str, repo_root: Path) -> bool:
    """Return True if tracked files have uncommitted modifications."""
    try:
        res = _run_cmd(
            [git_exe, "status", "--porcelain", "--untracked-files=no"],
            cwd=repo_root,
            timeout=10.0,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return res.returncode == 0 and bool(res.stdout.strip())


def get_local_version_info(config: ChassisConfig) -> dict[str, Any]:
    """Return local version/commit metadata with zero network calls."""
    supported, git_exe, reason = _git_available(config.repo_root)
    if not supported or not git_exe:
        return {
            "version": __version__,
            "supported": False,
            "reason": reason,
            "branch": None,
            "current_commit": None,
            "dirty": False,
        }
    return {
        "version": __version__,
        "supported": True,
        "reason": None,
        "branch": _get_git_value(git_exe, config.repo_root, "rev-parse", "--abbrev-ref", "HEAD"),
        "current_commit": _get_git_value(git_exe, config.repo_root, "rev-parse", "--short", "HEAD"),
        "dirty": _is_working_tree_dirty(git_exe, config.repo_root),
    }


def _backup_sqlite(source_db: Path, dest_db: Path) -> None:
    dest_db.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(str(source_db), timeout=10.0)) as src:
        with closing(sqlite3.connect(str(dest_db))) as dst:
            src.backup(dst)


def create_config_backup(config: ChassisConfig) -> Path:
    """Snapshot SQLite DB, local.yaml, and local API key before updating."""
    from uuid import uuid4

    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    backup_dir = config.data_dir / "backups" / f"update-{stamp}-{uuid4().hex[:6]}"
    backup_dir.mkdir(parents=True, exist_ok=True)

    if config.database_path.is_file():
        try:
            _backup_sqlite(config.database_path, backup_dir / config.database_path.name)
        except sqlite3.Error as exc:
            raise UpdateError(
                f"Database backup failed before update: {exc}",
                code="backup_failed",
            ) from exc

    local_yaml = config.repo_root / "config" / "local.yaml"
    if local_yaml.is_file():
        shutil.copy2(local_yaml, backup_dir / "local.yaml")

    key_file = config.data_dir / ".local_api_key"
    if key_file.is_file():
        shutil.copy2(key_file, backup_dir / ".local_api_key")

    logger.info("Created pre-update config backup at %s", backup_dir)
    return backup_dir


def _restore_missing_from_backup(config: ChassisConfig, backup_dir: Path) -> list[str]:
    """Restore any user state file missing after update from the snapshot backup."""
    restored: list[str] = []

    db_backup = backup_dir / config.database_path.name
    if db_backup.is_file() and not config.database_path.is_file():
        config.database_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(db_backup, config.database_path)
        restored.append(config.database_path.name)

    yaml_backup = backup_dir / "local.yaml"
    local_yaml = config.repo_root / "config" / "local.yaml"
    if yaml_backup.is_file() and not local_yaml.is_file():
        local_yaml.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(yaml_backup, local_yaml)
        restored.append("config/local.yaml")

    key_backup = backup_dir / ".local_api_key"
    key_file = config.data_dir / ".local_api_key"
    if key_backup.is_file() and not key_file.is_file():
        key_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(key_backup, key_file)
        if os.name != "nt":
            os.chmod(key_file, 0o600)
        restored.append(".local_api_key")

    return restored


def check_for_updates(config: ChassisConfig) -> dict[str, Any]:
    """Fetch origin for the current branch and report pending commits (user-triggered)."""
    local = get_local_version_info(config)
    if not local["supported"]:
        return {
            **local,
            "latest_commit": None,
            "commits_behind": 0,
            "update_available": False,
            "commits": [],
            "checked_at": datetime.now(UTC).isoformat(),
        }

    git_exe = shutil.which("git")
    assert git_exe is not None
    branch = local["branch"]
    if not branch or branch == "HEAD":
        return {
            **local,
            "supported": False,
            "reason": "Repository is in detached HEAD state. Switch to a branch to update.",
            "latest_commit": local["current_commit"],
            "commits_behind": 0,
            "update_available": False,
            "commits": [],
            "checked_at": datetime.now(UTC).isoformat(),
        }

    remote_ref = f"origin/{branch}"
    try:
        fetch_res = _run_cmd(
            [git_exe, "fetch", "origin", branch, "--quiet"],
            config.repo_root,
            20.0,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateError(
            f"Failed to contact origin repository: {exc}",
            code="fetch_failed",
        ) from exc

    if fetch_res.returncode != 0:
        detail = (fetch_res.stderr or fetch_res.stdout).strip() or "git fetch failed"
        raise UpdateError(f"Could not check remote updates: {detail}", code="fetch_failed")

    latest_commit = _get_git_value(git_exe, config.repo_root, "rev-parse", "--short", remote_ref)
    count_raw = _get_git_value(
        git_exe, config.repo_root, "rev-list", "--count", f"HEAD..{remote_ref}"
    )
    behind = int(count_raw) if (count_raw and count_raw.isdigit()) else 0

    commits: list[dict[str, str]] = []
    if behind > 0:
        log_res = _run_cmd(
            [
                git_exe,
                "log",
                f"HEAD..{remote_ref}",
                "-n",
                "10",
                "--pretty=format:%h%x1f%s%x1f%cs",
            ],
            config.repo_root,
            timeout=10.0,
        )
        if log_res.returncode == 0:
            for line in log_res.stdout.splitlines():
                parts = line.split("\x1f")
                if len(parts) == 3:
                    commits.append({"sha": parts[0], "subject": parts[1], "date": parts[2]})

    return {
        **local,
        "latest_commit": latest_commit,
        "commits_behind": behind,
        "update_available": behind > 0,
        "commits": commits,
        "checked_at": datetime.now(UTC).isoformat(),
    }


_UPDATE_LOCK = threading.Lock()


def apply_update(config: ChassisConfig) -> dict[str, Any]:
    """Backup user config, fast-forward pull, rebuild frontend, sync backend, and verify state."""
    if not _UPDATE_LOCK.acquire(blocking=False):
        raise UpdateError(
            "An update is already in progress.",
            code="update_in_progress",
        )
    try:
        return _apply_update_locked(config)
    finally:
        _UPDATE_LOCK.release()


def _apply_update_locked(config: ChassisConfig) -> dict[str, Any]:
    supported, git_exe, reason = _git_available(config.repo_root)
    if not supported or not git_exe:
        raise UpdateError(reason or "Updates are not supported for this installation.")

    branch = _get_git_value(git_exe, config.repo_root, "rev-parse", "--abbrev-ref", "HEAD")
    if not branch or branch == "HEAD":
        raise UpdateError(
            "Repository is in detached HEAD state. Switch to a branch before updating.",
            code="detached_head",
        )

    if _is_working_tree_dirty(git_exe, config.repo_root):
        raise UpdateError(
            "Tracked files have uncommitted local changes. Commit or stash them before updating.",
            code="dirty_working_tree",
        )

    prev_commit = _get_git_value(git_exe, config.repo_root, "rev-parse", "--short", "HEAD")
    backup_dir = create_config_backup(config)
    steps: list[dict[str, str]] = [
        {"step": "backup", "status": "ok", "detail": f"Saved backup to {backup_dir.name}"}
    ]

    try:
        pull_res = _run_cmd(
            [git_exe, "pull", "--ff-only", "origin", branch],
            cwd=config.repo_root,
            timeout=60.0,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise UpdateError(f"git pull failed: {exc}", code="pull_failed") from exc

    if pull_res.returncode != 0:
        detail = (pull_res.stderr or pull_res.stdout).strip() or "git pull --ff-only failed"
        raise UpdateError(
            f"Update aborted safely (your config backup is at {backup_dir}): {detail}",
            code="pull_failed",
        )

    new_commit = _get_git_value(git_exe, config.repo_root, "rev-parse", "--short", "HEAD")
    changed = bool(prev_commit and new_commit and prev_commit != new_commit)
    steps.append(
        {
            "step": "git_pull",
            "status": "ok",
            "detail": (
                f"Updated {prev_commit} -> {new_commit}"
                if changed
                else f"Already up to date ({new_commit})"
            ),
        }
    )

    restored = _restore_missing_from_backup(config, backup_dir)
    steps.append(
        {
            "step": "config_check",
            "status": "ok",
            "detail": (
                f"Restored missing files: {', '.join(restored)}"
                if restored
                else "All local config and database files preserved"
            ),
        }
    )

    frontend_rebuilt = False
    frontend_dir = config.repo_root / "apps" / "frontend"
    npm_exe = shutil.which("npm.cmd" if os.name == "nt" else "npm") or shutil.which("npm")
    if (frontend_dir / "package.json").is_file() and npm_exe:
        try:
            build_res = _run_cmd([npm_exe, "run", "build"], cwd=frontend_dir, timeout=120.0)
            if build_res.returncode == 0:
                frontend_rebuilt = True
                steps.append(
                    {"step": "frontend_build", "status": "ok", "detail": "Rebuilt dashboard dist/"}
                )
            else:
                detail = (build_res.stderr or build_res.stdout).strip()[-240:]
                steps.append(
                    {
                        "step": "frontend_build",
                        "status": "warning",
                        "detail": f"Dashboard rebuild failed: {detail or 'unknown error'}",
                    }
                )
        except (OSError, subprocess.SubprocessError) as exc:
            steps.append(
                {
                    "step": "frontend_build",
                    "status": "warning",
                    "detail": f"Dashboard rebuild failed: {exc}",
                }
            )
    else:
        steps.append(
            {
                "step": "frontend_build",
                "status": "skipped",
                "detail": "npm not found; run 'npm run build' in apps/frontend manually.",
            }
        )

    backend_synced = False
    uv_exe = shutil.which("uv")
    backend_dir = config.repo_root / "apps" / "backend"
    if uv_exe and (backend_dir / "pyproject.toml").is_file():
        try:
            sync_res = _run_cmd([uv_exe, "sync", "--frozen"], cwd=backend_dir, timeout=120.0)
            if sync_res.returncode == 0:
                backend_synced = True
                steps.append(
                    {"step": "backend_sync", "status": "ok", "detail": "Synced Python dependencies"}
                )
            else:
                msg = (sync_res.stderr or sync_res.stdout).strip()
                if "being used by another process" in msg.lower() or "os error 32" in msg.lower():
                    steps.append(
                        {
                            "step": "backend_sync",
                            "status": "warning",
                            "detail": (
                                "Stopped process required on Windows to update chassis.exe. "
                                "Run scripts/update.ps1 or 'uv sync' after stopping Chassis."
                            ),
                        }
                    )
                else:
                    steps.append(
                        {
                            "step": "backend_sync",
                            "status": "warning",
                            "detail": f"uv sync did not complete: {msg[-240:]}",
                        }
                    )
        except (OSError, subprocess.SubprocessError) as exc:
            steps.append(
                {
                    "step": "backend_sync",
                    "status": "warning",
                    "detail": f"uv sync failed: {exc}",
                }
            )
    else:
        steps.append(
            {
                "step": "backend_sync",
                "status": "skipped",
                "detail": "uv not found; sync backend dependencies manually if needed.",
            }
        )

    try:
        run_migrations(config.database_path)
        steps.append(
            {"step": "migrations", "status": "ok", "detail": "Database schema is up to date"}
        )
    except Exception as exc:
        logger.exception("Post-update migration check failed")
        steps.append(
            {
                "step": "migrations",
                "status": "warning",
                "detail": f"Migration check reported: {exc}",
            }
        )

    restart_required = changed or not backend_synced
    return {
        "updated": changed,
        "previous_commit": prev_commit,
        "current_commit": new_commit,
        "branch": branch,
        "backup_path": str(backup_dir),
        "restored_files": restored,
        "frontend_rebuilt": frontend_rebuilt,
        "backend_synced": backend_synced,
        "restart_required": restart_required,
        "steps": steps,
    }
