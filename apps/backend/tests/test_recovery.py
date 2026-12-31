"""Tests for bounded crash recovery and exponential backoff in RuntimeManager."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.main import create_app
from app.runtimes.base import (
    RuntimeCapabilities,
    RuntimeHealth,
    RuntimeInfo,
    RuntimeInstanceHandle,
    RuntimeLaunchConfig,
    RuntimeState,
)
from app.services.runtime_service import MAX_RECOVERY_ATTEMPTS


def _setup_mocked_llama(app, test_config: ChassisConfig, tmp_path: Path):
    log_file = test_config.logs_dir / "runtimes" / "recovery.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    log_file.write_text("boom\n", encoding="utf-8")

    mock_adapter = MagicMock()
    mock_adapter.get_capabilities.return_value = RuntimeCapabilities(
        streaming=True,
        tool_calling=True,
        vision=True,
        reasoning=True,
        embeddings=True,
        cancellation=True,
        managed_lifecycle=True,
    )
    mock_adapter.detect.return_value = RuntimeInfo(
        name="llama.cpp",
        type="llama.cpp",
        available=True,
        version="1.2.0-dev",
        executable_path="C:\\llama-server.exe",
        backends=["cpu", "vulkan"],
        capabilities=mock_adapter.get_capabilities.return_value,
    )
    handles: dict[str, RuntimeInstanceHandle] = {}

    def fake_start(cfg: RuntimeLaunchConfig) -> RuntimeInstanceHandle:
        handle = RuntimeInstanceHandle(
            instance_id=cfg.instance_id,
            runtime_id=cfg.runtime_id,
            model_id=cfg.model_id,
            pid=50000 + len(handles),
            port=cfg.port,
            host=cfg.host,
            endpoint=f"http://{cfg.host}:{cfg.port}",
            log_path=log_file,
            command_args=["llama-server.exe"],
            state=RuntimeState.STARTING,
            started_at=datetime.now(UTC),
        )
        handles[cfg.instance_id] = handle
        return handle

    mock_adapter.start.side_effect = fake_start
    mock_adapter.get_handle.side_effect = lambda iid: handles.get(iid)
    mock_adapter.stop.return_value = True
    app.state.runtime_manager.llama_cpp = mock_adapter
    return mock_adapter, handles


def test_crash_triggers_bounded_recovery_and_resets_on_ready(
    test_config: ChassisConfig,
    tmp_path: Path,
) -> None:
    model_file = tmp_path / "Qwen3-1.7B-Q4_K_M.gguf"
    model_file.write_bytes(b"GGUF\x03\x00\x00\x00demo")

    app = create_app(test_config)
    with TestClient(app) as client:
        mock_adapter, _ = _setup_mocked_llama(app, test_config, tmp_path)
        manager = app.state.runtime_manager

        model_id = client.post(
            "/api/v1/models/import",
            json={"path": str(model_file)},
        ).json()["models"][0]["id"]
        rt_id = client.post("/api/v1/runtimes/detect").json()["runtimes"][0]["id"]

        inst1 = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"model_id": model_id},
        ).json()["instance"]["id"]

        # Crash #1 triggers auto-recovery attempt 1/3.
        mock_adapter.health.return_value = RuntimeHealth(
            state=RuntimeState.FAILED,
            detail="Process exited with code -11",
            exit_code=-11,
        )
        h1 = client.get(f"/api/v1/runtimes/{rt_id}/health?instance_id={inst1}").json()
        assert h1["state"] == "restarting"
        assert h1["recovery"]["attempts"] == 1
        assert h1["recovery"]["exhausted"] is False
        inst2 = h1["instance_id"]
        assert inst2 != inst1

        # Backoff blocks immediate retry when crashing again right away.
        h2_wait = client.get(f"/api/v1/runtimes/{rt_id}/health?instance_id={inst2}").json()
        assert h2_wait["state"] == "failed"
        assert manager._recovery_by_runtime[rt_id].attempts == 1

        # Reaching READY resets recovery state.
        inst3 = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"model_id": model_id},
        ).json()["instance"]["id"]
        mock_adapter.health.return_value = RuntimeHealth(
            state=RuntimeState.READY,
            http_status=200,
            detail="ready",
        )
        h_ready = client.get(f"/api/v1/runtimes/{rt_id}/health?instance_id={inst3}").json()
        assert h_ready["state"] == "ready"
        assert manager._serialize_recovery(rt_id)["attempts"] == 0

        # Exhausting MAX_RECOVERY_ATTEMPTS stops restarting and annotates last_error.
        current_id = inst3
        mock_adapter.health.return_value = RuntimeHealth(
            state=RuntimeState.FAILED,
            detail="segfault",
            exit_code=139,
        )
        for attempt in range(1, MAX_RECOVERY_ATTEMPTS + 1):
            if attempt > 1:
                manager._recovery_by_runtime[rt_id].next_retry_at = 0.0
            res = client.get(f"/api/v1/runtimes/{rt_id}/health?instance_id={current_id}").json()
            assert res["state"] == "restarting"
            assert res["recovery"]["attempts"] == attempt
            current_id = res["instance_id"]

        manager._recovery_by_runtime[rt_id].next_retry_at = 0.0
        exhausted = client.get(f"/api/v1/runtimes/{rt_id}/health?instance_id={current_id}").json()
        assert exhausted["state"] == "failed"
        rt_after = client.get(f"/api/v1/runtimes/{rt_id}").json()["runtime"]
        assert rt_after["recovery"]["exhausted"] is True
        assert "Auto-recovery exhausted" in (rt_after["recent_instances"][0]["last_error"] or "")


def test_user_stop_never_triggers_auto_recovery(
    test_config: ChassisConfig,
    tmp_path: Path,
) -> None:
    model_file = tmp_path / "Qwen3-1.7B-Q4_K_M.gguf"
    model_file.write_bytes(b"GGUF\x03\x00\x00\x00demo")

    app = create_app(test_config)
    with TestClient(app) as client:
        mock_adapter, _ = _setup_mocked_llama(app, test_config, tmp_path)
        model_id = client.post(
            "/api/v1/models/import",
            json={"path": str(model_file)},
        ).json()["models"][0]["id"]
        rt_id = client.post("/api/v1/runtimes/detect").json()["runtimes"][0]["id"]

        inst_id = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"model_id": model_id},
        ).json()["instance"]["id"]

        client.post(f"/api/v1/runtimes/{rt_id}/stop", json={"instance_id": inst_id})
        mock_adapter.health.return_value = RuntimeHealth(
            state=RuntimeState.FAILED,
            detail="Process exited",
            exit_code=1,
        )
        res = client.get(f"/api/v1/runtimes/{rt_id}/health?instance_id={inst_id}").json()
        assert res["state"] == "failed"
        assert mock_adapter.start.call_count == 1
