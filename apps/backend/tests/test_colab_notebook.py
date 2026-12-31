"""Tests for the Google Colab free-GPU notebook generator."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.main import create_app
from app.services.colab_service import build_colab_notebook


def _generate(client: TestClient, **overrides: object) -> object:
    payload: dict[str, object] = {
        "source_type": "hf_repo",
        "hf_repo": "unsloth/Qwen3-4B-GGUF",
        "hf_quant": "Q4_K_M",
    }
    payload.update(overrides)
    return client.post("/api/v1/runtimes/colab/notebook", json=payload)


def test_generate_colab_notebook_for_hf_repo(test_config: ChassisConfig) -> None:
    with TestClient(create_app(test_config)) as client:
        response = _generate(
            client,
            hf_token="hf_secret_token",
            ctx_size=4096,
            parallel=2,
            max_session_minutes=120,
            idle_timeout_minutes=0,
        )
        assert response.status_code == 200
        data = response.json()

        assert data["filename"] == "chassis-colab-qwen3-4b-gguf-q4-k-m.ipynb"
        assert data["model_name"] == "Qwen3-4B-GGUF-Q4_K_M"
        assert data["source_type"] == "hf_repo"
        assert data["local_port"] == 8080
        assert data["ctx_size"] == 4096
        assert data["parallel"] == 2
        assert data["max_session_minutes"] == 120
        assert data["idle_timeout_minutes"] == 0
        assert data["api_key"].startswith("colab_")
        assert len(data["api_key"]) > 30

        notebook = data["notebook"]
        assert notebook["nbformat"] == 4
        assert notebook["nbformat_minor"] == 5
        assert [cell["cell_type"] for cell in notebook["cells"]] == [
            "markdown",
            "code",
            "markdown",
        ]
        assert json.loads(data["notebook_json"]) == notebook

        script = data["script"]
        compile(script, "chassis_colab_bootstrap.py", "exec")
        assert "unsloth/Qwen3-4B-GGUF" in script
        assert "Q4_K_M" in script
        assert "hf_secret_token" in script
        assert data["api_key"] in script
        assert '"ctx_size": 4096' in script or "'ctx_size': 4096" in script
        assert "CHASSIS_ENDPOINT=" in script
        assert "CHASSIS_API_KEY=" in script
        assert "CHASSIS_MODEL_ID=" in script
        assert "CHASSIS_WARM_OUTPUT_TPS=" in script
        assert "/v1/chat/completions" in script
        assert "Warm output speed" in script
        assert "cloudflared" in script
        assert "trycloudflare" in script
        assert "--api-key" in script
        assert "shell=True" not in script
        assert "huggingface_hub" in script
        assert "nvidia-smi" in script
        assert "/usr/local/nvidia/bin/nvidia-smi" in script
        assert "PyTorch CUDA" in script
        assert "Disconnect and delete runtime" in script
        assert "require glibc 2.38+" in script
        assert "Skipping prebuilt llama.cpp" in script
        assert "binary_runs" in script
        assert "CMAKE_CUDA_ARCHITECTURES" in script
        assert "detect_cuda_arch" in script
        assert "log_tail" in script
        assert "(last lines)" in script
        assert "llama.cpp source build failed" in script
        assert "pick_port" in script
        assert "is busy; using port" in script
        assert "retrying with default " in script
        assert "Watchdog restarting in" in script
        assert "TUNNEL RESTARTED - UPDATE ENDPOINT IN CHASSIS" in script
        assert "max_restarts = 3" in script
        assert "Qwen3-4B-GGUF-Q4_K_M" in "".join(notebook["cells"][0]["source"])
        assert "idle timeout disabled" in "".join(notebook["cells"][0]["source"])


def test_generate_colab_notebook_for_direct_gguf_url(test_config: ChassisConfig) -> None:
    with TestClient(create_app(test_config)) as client:
        response = _generate(
            client,
            source_type="gguf_url",
            hf_repo=None,
            hf_quant=None,
            gguf_url=(
                "https://huggingface.co/acme/demo/resolve/main/"
                "demo-Q4_K_M.gguf?download=true"
            ),
            gguf_filename="demo.gguf",
            model_name="my-colab-model",
        )
        assert response.status_code == 200
        data = response.json()
        assert data["filename"] == "chassis-colab-my-colab-model.ipynb"
        assert data["model_name"] == "my-colab-model"
        assert data["source_type"] == "gguf_url"
        script = data["script"]
        compile(script, "chassis_colab_bootstrap.py", "exec")
        assert "demo-Q4_K_M.gguf?download=true" in script
        assert "'gguf_filename': 'demo.gguf'" in script or '"gguf_filename": "demo.gguf"' in script
        assert "CHASSIS_ENDPOINT=" in script
        notebook_text = "".join(
            "".join(cell["source"]) for cell in data["notebook"]["cells"]
        )
        assert "my-colab-model" in notebook_text
        assert "GGUF URL" in notebook_text

        # With no explicit model_name/filename, derive both from the URL.
        derived = _generate(
            client,
            source_type="gguf_url",
            gguf_url="https://example.com/models/Acme-Coder.Q4_K_M.gguf",
        )
        assert derived.status_code == 200
        derived_data = derived.json()
        assert derived_data["model_name"] == "Acme-Coder.Q4_K_M"
        assert "'gguf_filename': 'Acme-Coder.Q4_K_M.gguf'" in derived_data["script"] or (
            '"gguf_filename": "Acme-Coder.Q4_K_M.gguf"' in derived_data["script"]
        )


def test_colab_generator_generates_unique_api_keys_and_allows_no_session_limit() -> None:
    first = build_colab_notebook(
        source_type="hf_repo",
        hf_repo="acme/demo-GGUF",
        hf_quant="Q5_K_M",
        max_session_minutes=0,
        idle_timeout_minutes=45,
    )
    second = build_colab_notebook(
        source_type="hf_repo",
        hf_repo="acme/demo-GGUF",
        hf_quant="Q5_K_M",
        max_session_minutes=0,
        idle_timeout_minutes=45,
    )
    assert first["api_key"] != second["api_key"]
    assert "Auto-stop timer disabled." in first["script"]
    assert "Auto-stop: 0 minute session limit, 45 minute idle timeout." in "".join(
        first["notebook"]["cells"][0]["source"]
    )


@pytest.mark.parametrize(
    ("overrides", "expected_status", "detail_fragment"),
    [
        ({"source_type": "hf_repo", "hf_repo": ""}, 400, "Hugging Face repository is required"),
        ({"source_type": "hf_repo", "hf_repo": "../evil"}, 400, "must look like 'owner/repo'"),
        ({"source_type": "hf_repo", "hf_quant": ""}, 400, "Quantization is required"),
        ({"source_type": "hf_repo", "hf_quant": "Q4 K M"}, 400, "Quantization must use"),
        ({"source_type": "gguf_url", "gguf_url": ""}, 400, "Direct GGUF URL is required"),
        ({"source_type": "gguf_url", "gguf_url": "http://example.com/a.gguf"}, 400, "https://"),
        (
            {"source_type": "gguf_url", "gguf_url": "https://u:p@example.com/a.gguf"},
            400,
            "embedded credentials",
        ),
        (
            {"source_type": "gguf_url", "gguf_url": "https://example.com/a.gguf#x"},
            400,
            "fragment",
        ),
        (
            {
                "source_type": "gguf_url",
                "gguf_url": "https://example.com/a.gguf",
                "gguf_filename": "../evil.gguf",
            },
            400,
            "plain filename",
        ),
        ({"model_name": "bad model!"}, 400, "Remote model ID"),
        ({"hf_token": "token with spaces"}, 400, "without whitespace"),
        ({"max_session_minutes": 5}, 400, "Max session minutes"),
        ({"parallel": 9}, 422, "less than or equal to 8"),
        ({"source_type": "unknown"}, 422, "Input should be"),
        ({"target": "unknown"}, 422, "Input should be"),
    ],
)
def test_colab_notebook_validation_errors(
    test_config: ChassisConfig,
    overrides: dict[str, object],
    expected_status: int,
    detail_fragment: str,
) -> None:
    with TestClient(create_app(test_config)) as client:
        response = _generate(client, **overrides)
        assert response.status_code == expected_status
        assert detail_fragment in response.text


def test_generate_kaggle_notebook_for_hf_repo(test_config: ChassisConfig) -> None:
    with TestClient(create_app(test_config)) as client:
        response = _generate(client, target="kaggle")
        assert response.status_code == 200
        data = response.json()

        assert data["target"] == "kaggle"
        assert data["filename"] == "chassis-kaggle-qwen3-4b-gguf-q4-k-m.ipynb"
        assert data["api_key"].startswith("kaggle_")
        script = data["script"]
        compile(script, "chassis_kaggle_bootstrap.py", "exec")
        assert "/kaggle/working/chassis-kaggle" in script
        assert "chassis-kaggle" in script
        assert "CHASSIS {banner_label} WORKER IS READY" in script
        intro = "".join(data["notebook"]["cells"][0]["source"])
        assert "Kaggle policy warning" in intro
        assert "GPU T4 x2" in intro
