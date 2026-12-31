"""Tests for local GGUF validation, folder scanning, and models API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.main import create_app


def _write_fake_gguf(path: Path, payload: bytes = b"GGUF\x03\x00\x00\x00demo") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def test_import_directory_skips_mmproj_and_secondary_shards(
    test_config: ChassisConfig,
    tmp_path: Path,
) -> None:
    models_folder = tmp_path / "local_models"
    _write_fake_gguf(models_folder / "Qwen3-4B-Q4_K_M.gguf")
    _write_fake_gguf(models_folder / "VL-3B" / "VL-3B-Q4_K_M.gguf")
    _write_fake_gguf(models_folder / "VL-3B" / "mmproj-VL-3B-Q8_0.gguf")
    _write_fake_gguf(models_folder / "BigModel-Q4_K_M-00001-of-00002.gguf")
    _write_fake_gguf(models_folder / "BigModel-Q4_K_M-00002-of-00002.gguf")
    (models_folder / "not_a_model.gguf").write_bytes(b"NOPE1234")

    app = create_app(test_config)
    with TestClient(app) as client:
        res = client.post("/api/v1/models/import", json={"path": str(models_folder)})
        assert res.status_code == 200
        data = res.json()
        assert data["imported_count"] == 3

        names = {m["name"]: m for m in data["models"]}
        assert "Qwen3-4B-Q4_K_M" in names
        assert names["Qwen3-4B-Q4_K_M"]["quantization"] == "Q4_K_M"
        assert names["Qwen3-4B-Q4_K_M"]["parameters"] == "4B"
        assert names["VL-3B-Q4_K_M"]["mmproj_path"] is not None
        assert "BigModel-Q4_K_M" in names
        assert names["BigModel-Q4_K_M"]["file_size_bytes"] == len(b"GGUF\x03\x00\x00\x00demo") * 2

        listed = client.get("/api/v1/models")
        assert listed.status_code == 200
        assert len(listed.json()["models"]) == 3

        target_id = names["Qwen3-4B-Q4_K_M"]["id"]
        deleted = client.delete(f"/api/v1/models/{target_id}")
        assert deleted.status_code == 200
        assert (models_folder / "Qwen3-4B-Q4_K_M.gguf").is_file()


def test_import_rejects_invalid_gguf_header(
    test_config: ChassisConfig,
    tmp_path: Path,
) -> None:
    bad_file = tmp_path / "corrupt.gguf"
    bad_file.write_bytes(b"HTML<html>not gguf</html>")

    app = create_app(test_config)
    with TestClient(app) as client:
        res = client.post("/api/v1/models/import", json={"path": str(bad_file)})
        assert res.status_code == 400
        assert "valid GGUF header" in res.json()["detail"]
