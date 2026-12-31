"""Unit tests for configuration loading and validation."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.core.config import load_config
from app.core.exceptions import ConfigurationError


def test_load_default_config(temp_repo_root: Path) -> None:
    config = load_config(repo_root=temp_repo_root)
    assert config.app.host == "127.0.0.1"
    assert config.app.port == 8787
    assert config.gateway.host == "127.0.0.1"
    assert config.gateway.port == 4000
    assert config.security.external_access is False
    assert config.security.telemetry is False


def test_env_overrides_config(temp_repo_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHASSIS_APP_PORT", "9898")
    monkeypatch.setenv("CHASSIS_LOG_LEVEL", "debug")
    config = load_config(repo_root=temp_repo_root)
    assert config.app.port == 9898
    assert config.app.log_level == "DEBUG"


def test_rejects_public_host_when_external_access_disabled(temp_repo_root: Path) -> None:
    override = temp_repo_root / "config" / "local.yaml"
    override.write_text("app:\n  host: 0.0.0.0\n", encoding="utf-8")

    with pytest.raises(ConfigurationError, match="external_access"):
        load_config(repo_root=temp_repo_root)


def test_rejects_invalid_port(temp_repo_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHASSIS_APP_PORT", "70000")
    with pytest.raises(ConfigurationError, match="validation failed"):
        load_config(repo_root=temp_repo_root)
