"""Shared pytest fixtures for Chassis backend tests."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from app.core.config import ChassisConfig, load_config


@pytest.fixture()
def temp_repo_root(tmp_path: Path) -> Path:
    """Create an isolated repo root with default.yaml and temp storage directories."""
    real_root = Path(__file__).resolve().parents[3]
    config_dir = tmp_path / "config"
    config_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(real_root / "config" / "default.yaml", config_dir / "default.yaml")
    return tmp_path


@pytest.fixture()
def test_config(temp_repo_root: Path) -> ChassisConfig:
    cfg = load_config(repo_root=temp_repo_root)
    return cfg.model_copy(
        update={
            "runtimes": cfg.runtimes.model_copy(
                update={
                    "ollama": cfg.runtimes.ollama.model_copy(update={"enabled": False}),
                }
            )
        }
    )
