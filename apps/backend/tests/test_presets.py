"""Tests for llama.cpp models.ini parsing and per-model runtime profile loading."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.main import create_app
from app.runtimes.base import RuntimeLaunchConfig
from app.runtimes.llama_cpp import build_launch_args


def test_import_models_ini_applies_defaults_and_variants(
    test_config: ChassisConfig,
    tmp_path: Path,
) -> None:
    models_dir = tmp_path / "models_bundle"
    models_dir.mkdir(parents=True)
    qwen_gguf = models_dir / "Qwen3-4B-Q4_K_M.gguf"
    qwen_gguf.write_bytes(b"GGUF\x03\x00\x00\x00")
    vl_dir = models_dir / "Qwen2.5-VL-3B"
    vl_dir.mkdir()
    vl_gguf = vl_dir / "Qwen2.5-VL-3B-Q4_K_M.gguf"
    vl_gguf.write_bytes(b"GGUF\x03\x00\x00\x00")
    (vl_dir / "mmproj-Qwen2.5-VL-3B-Q8_0.gguf").write_bytes(b"GGUF\x03\x00\x00\x00")

    ini_file = models_dir / "models.ini"
    ini_file.write_text(
        "\n".join(
            [
                "[*]",
                "device = Vulkan1",
                "ctx-size = 8192",
                "fit = on",
                "fit-target = 512",
                "flash-attn = on",
                "cache-type-k = q8_0",
                "cache-type-v = q8_0",
                "spec-type = ngram-mod",
                "spec-ngram-mod-n-match = 16",
                "",
                "[Qwen3-4B-Q4_K_M]",
                f"model = {qwen_gguf}",
                "fit-target = 320",
                "temp = 0.6",
                "",
                "[Qwen3-4B-Fast]",
                f"model = {qwen_gguf}",
                "reasoning = off",
                "temp = 0.7",
                "",
                "[Qwen2.5-VL-3B]",
                f"model = {vl_gguf}",
                "ctx-size = 4096",
                "mmproj-offload = false",
                "image-max-tokens = 1024",
            ]
        ),
        encoding="utf-8",
    )

    app = create_app(test_config)
    with TestClient(app) as client:
        imp = client.post("/api/v1/models/import", json={"path": str(models_dir)})
        assert imp.status_code == 200
        body = imp.json()
        assert body["imported_count"] == 2
        assert body["presets"]["presets_imported"] == 3
        assert body["presets"]["models_matched"] == 2

        by_name = {m["name"]: m for m in body["models"]}
        qwen_profile = by_name["Qwen3-4B-Q4_K_M"]["profile"]
        assert qwen_profile["device"] == "Vulkan1"
        assert qwen_profile["fit_target"] == 320
        assert qwen_profile["preset_name"] == "Qwen3-4B-Q4_K_M"

        vl_profile = by_name["Qwen2.5-VL-3B-Q4_K_M"]["profile"]
        assert vl_profile["ctx_size"] == 4096
        assert vl_profile["mmproj_offload"] is False
        assert vl_profile["image_max_tokens"] == 1024

        presets = client.get("/api/v1/models/presets").json()["presets"]
        assert {p["name"] for p in presets} == {
            "Qwen3-4B-Q4_K_M",
            "Qwen3-4B-Fast",
            "Qwen2.5-VL-3B",
        }


def test_build_launch_args_includes_models_ini_flags(tmp_path: Path) -> None:
    exe = tmp_path / "llama-server.exe"
    exe.write_bytes(b"")
    model = tmp_path / "vl.gguf"
    model.write_bytes(b"GGUF\x03\x00\x00\x00")
    mmproj = tmp_path / "mmproj.gguf"
    mmproj.write_bytes(b"GGUF\x03\x00\x00\x00")

    cfg = RuntimeLaunchConfig(
        instance_id="inst-1",
        runtime_id="rt-1",
        model_id="m-1",
        model_path=model,
        mmproj_path=mmproj,
        host="127.0.0.1",
        port=8081,
        ctx_size=4096,
        device="Vulkan1",
        fit="on",
        fit_target=320,
        mmproj_offload=False,
        image_max_tokens=1024,
        reasoning="off",
        spec_type="ngram-mod",
        spec_ngram_mod_n_match=16,
    )
    args = build_launch_args(exe, cfg)
    assert "--no-mmproj-offload" in args
    assert "--image-max-tokens" in args and "1024" in args
    assert "--fit-target" in args and "320" in args
    assert "--reasoning" in args and "off" in args
    assert "--spec-type" in args and "ngram-mod" in args
    assert "--spec-ngram-mod-n-match" in args and "16" in args


def test_import_models_ini_rejects_out_of_range_preset(
    test_config: ChassisConfig,
    tmp_path: Path,
) -> None:
    ini_file = tmp_path / "models.ini"
    ini_file.write_text(
        "\n".join(["[BadPreset]", "ctx-size = 10", "temp = 0.5"]),
        encoding="utf-8",
    )

    app = create_app(test_config)
    with TestClient(app) as client:
        res = client.post("/api/v1/models/import-presets", json={"path": str(ini_file)})
        assert res.status_code == 400
        assert "BadPreset" in res.json()["detail"]
        assert "ctx_size" in res.json()["detail"]
