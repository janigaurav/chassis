"""Unit and mocked integration tests for LlamaCppAdapter and runtime API."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.hardware import parse_llama_devices
from app.main import create_app
from app.runtimes.base import (
    RuntimeHealth,
    RuntimeInfo,
    RuntimeInstanceHandle,
    RuntimeLaunchConfig,
    RuntimeState,
)
from app.runtimes.llama_cpp import (
    RuntimeExecutionError,
    build_launch_args,
    parse_supported_flags,
    parse_version_output,
)


def test_parse_version_and_devices_and_flags() -> None:
    version_out = "version: 1.2.0-dev (build 13709, commit 4d2408eae)\nbuilt with Clang"
    version, build = parse_version_output(version_out)
    assert version == "1.2.0-dev"
    assert build == "13709 (4d2408eae)"

    devices_out = (
        "Available devices:\n"
        "  Vulkan0: AMD Radeon(TM) Graphics (8126 MiB, 7719 MiB free)\n"
        "  Vulkan1: NVIDIA GeForce GTX 1650 (4149 MiB, 3558 MiB free)\n"
    )
    devices, backends = parse_llama_devices(devices_out)
    assert len(devices) == 2
    assert devices[1]["id"] == "Vulkan1"
    assert devices[1]["vram_total_mb"] == 4149
    assert "vulkan" in backends

    help_out = (
        "-c, --ctx-size N   context size\n"
        "-ngl, --n-gpu-layers N   gpu layers\n"
        "-dev, --device <dev>   device list\n"
        "-fa, --flash-attn [on|off|auto]   flash attention\n"
        "--jinja   enable jinja\n"
    )
    flags = parse_supported_flags(help_out)
    assert "--ctx-size" in flags
    assert "-ngl" in flags
    assert "--jinja" in flags
    assert "--cache-type-k" not in flags


def test_build_launch_args_respects_supported_flags(tmp_path: Path) -> None:
    exe = tmp_path / "llama-server.exe"
    exe.write_bytes(b"")
    model = tmp_path / "model.gguf"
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
        n_gpu_layers="auto",
        parallel=1,
        flash_attn="auto",
        cache_type_k="q8_0",
        cache_type_v="q8_0",
        device="Vulkan1",
        fit="on",
        jinja=True,
    )
    supported = {"--model", "--host", "--port", "-c", "--parallel", "-ngl", "-dev", "--jinja"}
    args = build_launch_args(exe, cfg, supported)

    assert "--model" in args
    assert "-dev" in args and "Vulkan1" in args
    assert "--jinja" in args
    # Not in `supported`, so omitted cleanly:
    assert "-ctk" not in args
    assert "--mmproj" not in args

    # An empty probed flag set must not be treated as "support everything".
    empty_probe = build_launch_args(exe, cfg, set())
    assert "--jinja" not in empty_probe
    assert "-ctk" not in empty_probe
    assert "-dev" not in empty_probe
    assert "--model" in empty_probe

    missing_model = RuntimeLaunchConfig(
        instance_id="inst-2",
        runtime_id="rt-1",
        model_id="m-1",
        model_path=None,
        host="127.0.0.1",
        port=8081,
    )
    try:
        build_launch_args(exe, missing_model, supported)
        raise AssertionError("Expected RuntimeExecutionError")
    except RuntimeExecutionError as exc:
        assert exc.code == "model_file_missing"


def test_runtime_lifecycle_api_with_mocked_adapter(
    test_config: ChassisConfig,
    tmp_path: Path,
) -> None:
    model_file = tmp_path / "Qwen3-1.7B-Q4_K_M.gguf"
    model_file.write_bytes(b"GGUF\x03\x00\x00\x00demo")

    app = create_app(test_config)
    with TestClient(app) as client:
        manager = app.state.runtime_manager
        fake_info = RuntimeInfo(
            name="llama.cpp",
            type="llama.cpp",
            available=True,
            version="1.2.0-dev",
            build="13709",
            executable_path="C:\\llama-server.exe",
            devices=[{"id": "Vulkan1", "name": "GTX 1650", "backend": "vulkan"}],
            backends=["cpu", "vulkan"],
        )

        mock_adapter = MagicMock()
        mock_adapter.detect.return_value = fake_info
        log_file = test_config.logs_dir / "runtimes" / "mock.log"
        log_file.parent.mkdir(parents=True, exist_ok=True)
        log_file.write_text("server listening on 127.0.0.1:8081\n", encoding="utf-8")

        def fake_start(cfg: RuntimeLaunchConfig) -> RuntimeInstanceHandle:
            handle = RuntimeInstanceHandle(
                instance_id=cfg.instance_id,
                runtime_id=cfg.runtime_id,
                model_id=cfg.model_id,
                pid=42424,
                port=cfg.port,
                host=cfg.host,
                endpoint=f"http://{cfg.host}:{cfg.port}",
                log_path=log_file,
                command_args=["llama-server.exe"],
                state=RuntimeState.STARTING,
                started_at=datetime.now(UTC),
            )
            mock_adapter.get_handle.return_value = handle
            return handle

        mock_adapter.start.side_effect = fake_start
        mock_adapter.health.return_value = RuntimeHealth(
            state=RuntimeState.READY,
            http_status=200,
            detail="ready",
            pid=42424,
            port=8081,
        )
        mock_adapter.stop.return_value = True
        manager.llama_cpp = mock_adapter

        imp = client.post("/api/v1/models/import", json={"path": str(model_file)})
        assert imp.status_code == 200
        model_id = imp.json()["models"][0]["id"]

        detect_res = client.post("/api/v1/runtimes/detect")
        assert detect_res.status_code == 200
        rt = detect_res.json()["runtimes"][0]
        rt_id = rt["id"]
        assert rt["available"] is True

        start_res = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"model_id": model_id, "ctx_size": 4096, "device": "Vulkan1"},
        )
        assert start_res.status_code == 200
        inst_id = start_res.json()["instance"]["id"]

        health_res = client.get(f"/api/v1/runtimes/{rt_id}/health", params={"instance_id": inst_id})
        assert health_res.status_code == 200
        assert health_res.json()["state"] == "ready"

        logs_res = client.get(f"/api/v1/runtimes/{rt_id}/logs", params={"instance_id": inst_id})
        assert logs_res.status_code == 200
        assert "server listening" in logs_res.json()["lines"][0]

        stop_res = client.post(f"/api/v1/runtimes/{rt_id}/stop", json={"instance_id": inst_id})
        assert stop_res.status_code == 200
        assert stop_res.json()["instance"]["status"] == "stopped"


def test_persisted_disable_blocks_llama_start(test_config: ChassisConfig) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        runtimes = client.get("/api/v1/runtimes").json()["runtimes"]
        rt = next(item for item in runtimes if item["type"] == "llama.cpp")
        update = client.put(
            "/api/v1/settings",
            json={"settings": {"runtimes.llama_cpp.enabled": False}},
        )
        assert update.status_code == 200
        res = client.post(
            f"/api/v1/runtimes/{rt['id']}/start",
            json={"model_id": "does-not-matter"},
        )
        assert res.status_code == 400
        assert "disabled" in res.json()["detail"]


def test_adapter_capabilities_declared(test_config: ChassisConfig) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        runtimes = client.get("/api/v1/runtimes").json()["runtimes"]
        llama = next(item for item in runtimes if item["type"] == "llama.cpp")
        caps = llama["capabilities"]
        assert caps["streaming"] is True
        assert caps["tool_calling"] is True
        assert caps["vision"] is True
        assert caps["managed_lifecycle"] is True

        remote_caps = app.state.runtime_manager.remote_openai.get_capabilities().to_dict()
        assert remote_caps["streaming"] is True
        assert remote_caps["tool_calling"] is True
        assert remote_caps["vision"] is False
        assert remote_caps["managed_lifecycle"] is False
