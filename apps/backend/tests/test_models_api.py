"""Tests for local GGUF validation, folder scanning, and models API."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.main import create_app
from app.services.model_service import find_sibling_mmproj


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


def test_find_sibling_mmproj_matches_and_rejects_ambiguous_ties(tmp_path: Path) -> None:
    model = tmp_path / "Qwen3-VL-7B-Q4_K_M.gguf"
    _write_fake_gguf(model)
    _write_fake_gguf(tmp_path / "mmproj-Qwen3-VL-7B-Q8_0.gguf")
    _write_fake_gguf(tmp_path / "mmproj-Other-9B-Q8_0.gguf")
    assert find_sibling_mmproj(model) == tmp_path / "mmproj-Qwen3-VL-7B-Q8_0.gguf"

    # Ambiguous candidates sharing the same best token overlap should not guess.
    ambiguous = tmp_path / "tie"
    ambiguous_model = ambiguous / "Model-7B.gguf"
    _write_fake_gguf(ambiguous_model)
    _write_fake_gguf(ambiguous / "mmproj-Model-A.gguf")
    _write_fake_gguf(ambiguous / "mmproj-Model-B.gguf")
    assert find_sibling_mmproj(ambiguous_model) is None

    # No shared distinguishing tokens at all should also not pick arbitrarily.
    unrelated = tmp_path / "unrelated"
    unrelated_model = unrelated / "Vision-7B.gguf"
    _write_fake_gguf(unrelated_model)
    _write_fake_gguf(unrelated / "mmproj-Alpha.gguf")
    _write_fake_gguf(unrelated / "mmproj-Beta.gguf")
    assert find_sibling_mmproj(unrelated_model) is None


def test_import_defaults_to_configured_models_directory_when_path_omitted(
    test_config: ChassisConfig,
) -> None:
    _write_fake_gguf(test_config.models_dir / "DefaultModel-Q4_K_M.gguf")

    app = create_app(test_config)
    with TestClient(app) as client:
        res = client.post("/api/v1/models/import", json={"path": None, "recursive": True})
        assert res.status_code == 200
        data = res.json()
        assert data["imported_count"] == 1
        assert data["models"][0]["name"] == "DefaultModel-Q4_K_M"

        blank = client.post("/api/v1/models/import", json={"path": "   ", "recursive": True})
        assert blank.status_code == 200
        assert blank.json()["imported_count"] == 1


def test_delete_model_file_respects_models_directory_boundary(
    test_config: ChassisConfig,
    tmp_path: Path,
) -> None:
    inside_dir = test_config.models_dir / "org" / "repo"
    inside_file = inside_dir / "InsideModel-Q4_K_M.gguf"
    _write_fake_gguf(inside_file)

    outside_file = tmp_path / "external" / "OutsideModel-Q4_K_M.gguf"
    _write_fake_gguf(outside_file)

    app = create_app(test_config)
    with TestClient(app) as client:
        res_in = client.post("/api/v1/models/import", json={"path": str(inside_file)})
        assert res_in.status_code == 200
        inside_id = res_in.json()["models"][0]["id"]

        res_out = client.post("/api/v1/models/import", json={"path": str(outside_file)})
        assert res_out.status_code == 200
        outside_id = res_out.json()["models"][0]["id"]

        blocked = client.delete(f"/api/v1/models/{outside_id}?delete_file=true")
        assert blocked.status_code == 400
        assert outside_file.is_file()

        deleted = client.delete(f"/api/v1/models/{inside_id}?delete_file=true")
        assert deleted.status_code == 200
        assert deleted.json()["file_deleted"] is True
        assert not inside_file.exists()
        assert not inside_dir.exists()
        assert test_config.models_dir.is_dir()
