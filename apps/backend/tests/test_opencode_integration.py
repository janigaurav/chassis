"""Tests for one-click OpenCode configuration writing and safe JSON merging."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.main import create_app


def test_configure_opencode_creates_merges_and_backs_up(
    test_config: ChassisConfig,
    tmp_path: Path,
) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        key = client.get("/api/v1/settings/api-key?reveal=true").json()["api_key"]
        project_dir = tmp_path / "demo-project"
        project_dir.mkdir()

        # 1. Create fresh opencode.json
        res = client.post(
            "/api/v1/settings/integrations/opencode",
            json={
                "scope": "project",
                "project_dir": str(project_dir),
                "alias": "coding-fast",
                "context_limit": 16384,
                "output_limit": 4096,
                "set_default_model": True,
            },
        )
        assert res.status_code == 200
        body = res.json()
        cfg_path = project_dir / "opencode.json"
        assert body["path"] == str(cfg_path.resolve())
        assert body["updated_existing"] is False
        assert body["backup_path"] is None
        data = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert data["model"] == "chassis/coding-fast"
        assert data["provider"]["chassis"]["options"]["apiKey"] == key
        assert data["provider"]["chassis"]["options"]["baseURL"] == "http://127.0.0.1:4000/v1"
        assert data["provider"]["chassis"]["models"]["coding-fast"]["limit"] == {
            "context": 16384,
            "output": 4096,
        }

        # 2. Merge into existing file preserving other providers, mcp, and default model
        existing: dict[str, Any] = {
            "mcp": {"local": {"type": "local"}},
            "model": "other/my-default",
            "provider": {
                "other": {"name": "Other"},
                "chassis": {"models": {"old-alias": {"name": "old-alias"}}},
            },
        }
        cfg_path.write_text(json.dumps(existing, indent=2), encoding="utf-8")

        res2 = client.post(
            "/api/v1/settings/integrations/opencode",
            json={
                "scope": "project",
                "project_dir": str(project_dir),
                "alias": "colab-qwen",
                "context_limit": 8192,
                "output_limit": 2048,
                "set_default_model": False,
            },
        )
        assert res2.status_code == 200
        body2 = res2.json()
        assert body2["updated_existing"] is True
        backup = project_dir / "opencode.json.chassis.bak"
        assert backup.is_file()
        assert json.loads(backup.read_text(encoding="utf-8")) == existing

        merged = json.loads(cfg_path.read_text(encoding="utf-8"))
        assert merged["mcp"] == {"local": {"type": "local"}}
        assert merged["model"] == "other/my-default"
        assert merged["provider"]["other"] == {"name": "Other"}
        assert "old-alias" in merged["provider"]["chassis"]["models"]
        assert "colab-qwen" in merged["provider"]["chassis"]["models"]


def test_configure_opencode_validation_and_global_scope(
    test_config: ChassisConfig,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_home = tmp_path / "home"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    app = create_app(test_config)
    with TestClient(app) as client:
        # Missing project folder -> 404
        missing = client.post(
            "/api/v1/settings/integrations/opencode",
            json={
                "scope": "project",
                "project_dir": str(tmp_path / "nope"),
                "alias": "coding-fast",
            },
        )
        assert missing.status_code == 404

        # Invalid existing JSON (JSONC/comments) -> 409 and file untouched
        bad_dir = tmp_path / "bad"
        bad_dir.mkdir()
        bad_file = bad_dir / "opencode.json"
        original_text = '{ // comment\n "model": "keep-me" }\n'
        bad_file.write_text(original_text, encoding="utf-8")
        conflict = client.post(
            "/api/v1/settings/integrations/opencode",
            json={
                "scope": "project",
                "project_dir": str(bad_dir),
                "alias": "coding-fast",
            },
        )
        assert conflict.status_code == 409
        assert bad_file.read_text(encoding="utf-8") == original_text

        # Global scope creates ~/.config/opencode/opencode.json
        glob_res = client.post(
            "/api/v1/settings/integrations/opencode",
            json={"scope": "global", "alias": "coding-fast"},
        )
        assert glob_res.status_code == 200
        global_file = fake_home / ".config" / "opencode" / "opencode.json"
        assert global_file.is_file()
        assert json.loads(global_file.read_text(encoding="utf-8"))["model"] == (
            "chassis/coding-fast"
        )
