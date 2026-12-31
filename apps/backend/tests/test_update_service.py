"""Tests for safe self-update backup, restore, check, and apply logic."""

from __future__ import annotations

import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.main import create_app
from app.services.update_service import (
    UpdateError,
    _restore_missing_from_backup,
    apply_update,
    check_for_updates,
    create_config_backup,
    get_local_version_info,
)


def _cp(stdout: str = "", stderr: str = "", rc: int = 0) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=stdout, stderr=stderr)


def test_backup_and_restore_preserves_db_yaml_and_key(test_config: ChassisConfig) -> None:
    test_config.ensure_directories()
    with closing(sqlite3.connect(str(test_config.database_path))) as conn:
        conn.execute("CREATE TABLE items (id INTEGER PRIMARY KEY, name TEXT)")
        conn.execute("INSERT INTO items (name) VALUES ('saved')")
        conn.commit()

    local_yaml = test_config.repo_root / "config" / "local.yaml"
    local_yaml.parent.mkdir(parents=True, exist_ok=True)
    local_yaml.write_text("storage:\n  models_directory: /my/models\n", encoding="utf-8")

    key_file = test_config.data_dir / ".local_api_key"
    key_file.write_text("ch_local_testkey123", encoding="utf-8")

    backup_dir = create_config_backup(test_config)
    assert (backup_dir / test_config.database_path.name).is_file()
    assert (backup_dir / "local.yaml").is_file()
    assert (backup_dir / ".local_api_key").is_file()

    # Simulate files disappearing during an update and verify automatic restore.
    test_config.database_path.unlink()
    local_yaml.unlink()
    key_file.unlink()

    restored = _restore_missing_from_backup(test_config, backup_dir)
    assert set(restored) == {test_config.database_path.name, "config/local.yaml", ".local_api_key"}
    assert key_file.read_text(encoding="utf-8") == "ch_local_testkey123"
    assert "/my/models" in local_yaml.read_text(encoding="utf-8")
    with closing(sqlite3.connect(str(test_config.database_path))) as conn:
        row = conn.execute("SELECT name FROM items").fetchone()
    assert row == ("saved",)


def test_non_git_checkout_reports_unsupported(test_config: ChassisConfig) -> None:
    info = get_local_version_info(test_config)
    assert info["supported"] is False
    assert "Git" in (info["reason"] or "")

    checked = check_for_updates(test_config)
    assert checked["supported"] is False
    assert checked["update_available"] is False


def test_check_for_updates_returns_pending_commits(test_config: ChassisConfig) -> None:
    (test_config.repo_root / ".git").mkdir(parents=True, exist_ok=True)

    def fake_run(args: list[str], cwd: Path, timeout: float = 30.0):
        cmd = args[1:]
        if cmd == ["rev-parse", "--abbrev-ref", "HEAD"]:
            return _cp("main\n")
        if cmd == ["rev-parse", "--short", "HEAD"]:
            return _cp("aaa1111\n")
        if cmd[:3] == ["status", "--porcelain", "--untracked-files=no"]:
            return _cp("")
        if cmd[:2] == ["fetch", "origin"]:
            return _cp("")
        if cmd == ["rev-parse", "--short", "origin/main"]:
            return _cp("bbb2222\n")
        if cmd == ["rev-list", "--count", "HEAD..origin/main"]:
            return _cp("2\n")
        if cmd[:1] == ["log"]:
            return _cp(
                "bbb2222\x1ffix: handle timeout\x1f2026-12-31\n"
                "ccc3333\x1ffeat: add metric\x1f2026-12-30\n"
            )
        return _cp("")

    with patch("app.services.update_service._run_cmd", side_effect=fake_run):
        res = check_for_updates(test_config)

    assert res["supported"] is True
    assert res["update_available"] is True
    assert res["commits_behind"] == 2
    assert res["current_commit"] == "aaa1111"
    assert res["latest_commit"] == "bbb2222"
    assert res["commits"][0]["subject"] == "fix: handle timeout"


def test_apply_update_rejects_dirty_working_tree(test_config: ChassisConfig) -> None:
    (test_config.repo_root / ".git").mkdir(parents=True, exist_ok=True)

    def fake_run(args: list[str], cwd: Path, timeout: float = 30.0):
        if args[1:] == ["rev-parse", "--abbrev-ref", "HEAD"]:
            return _cp("main\n")
        if args[1:4] == ["status", "--porcelain", "--untracked-files=no"]:
            return _cp(" M README.md\n")
        return _cp("")

    with (
        patch("app.services.update_service._run_cmd", side_effect=fake_run),
        pytest.raises(UpdateError) as exc_info,
    ):
        apply_update(test_config)
    assert exc_info.value.code == "dirty_working_tree"


def test_apply_update_backs_up_pulls_and_handles_windows_lock(test_config: ChassisConfig) -> None:
    (test_config.repo_root / ".git").mkdir(parents=True, exist_ok=True)
    backend_toml = test_config.repo_root / "apps" / "backend" / "pyproject.toml"
    backend_toml.parent.mkdir(parents=True, exist_ok=True)
    backend_toml.write_text("[project]\nname='chassis-backend'\n", encoding="utf-8")
    test_config.ensure_directories()
    head_state = {"sha": "aaa1111"}

    def fake_run(args: list[str], cwd: Path, timeout: float = 30.0):
        exe_name = Path(args[0]).name.lower()
        if exe_name.startswith("git"):
            cmd = args[1:]
            if cmd == ["rev-parse", "--abbrev-ref", "HEAD"]:
                return _cp("main\n")
            if cmd == ["rev-parse", "--short", "HEAD"]:
                return _cp(f"{head_state['sha']}\n")
            if cmd[:3] == ["status", "--porcelain", "--untracked-files=no"]:
                return _cp("")
            if cmd == ["pull", "--ff-only", "origin", "main"]:
                head_state["sha"] = "bbb2222"
                return _cp("Updating aaa1111..bbb2222\n")
        if exe_name.startswith("uv"):
            return _cp(
                stderr="error: failed to remove chassis.exe: being used by another process",
                rc=2,
            )
        return _cp("")

    with (
        patch(
            "app.services.update_service.shutil.which",
            side_effect=lambda name: f"/fake/{name}",
        ),
        patch("app.services.update_service._run_cmd", side_effect=fake_run),
        patch("app.services.update_service.run_migrations") as mock_mig,
    ):
        res = apply_update(test_config)

    assert res["updated"] is True
    assert res["previous_commit"] == "aaa1111"
    assert res["current_commit"] == "bbb2222"
    assert Path(res["backup_path"]).is_dir()
    assert res["backend_synced"] is False
    assert res["restart_required"] is True
    assert any(s["step"] == "backend_sync" and s["status"] == "warning" for s in res["steps"])
    mock_mig.assert_called_once_with(test_config.database_path)


def test_update_endpoints_smoke(test_config: ChassisConfig) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        res = client.get("/api/v1/system/update")
        assert res.status_code == 200
        assert res.json()["supported"] is False
        chk = client.get("/api/v1/system/update/check")
        assert chk.status_code == 200
        assert chk.json()["update_available"] is False
