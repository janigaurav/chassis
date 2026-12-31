"""Tests for local Host/Origin control-API guard and per-runtime lifecycle locks."""

from __future__ import annotations

import threading
import time
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.main import create_app
from app.services.runtime_service import RuntimeManager, StartRuntimeParams


def test_control_api_blocks_non_local_host_and_cross_origin(test_config: ChassisConfig) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        # Missing Origin (CLI / curl / OpenCode) still works
        ok = client.get("/api/v1/settings")
        assert ok.status_code == 200

        # DNS-rebinding style non-local Host blocked
        bad_host = client.get("/api/v1/settings", headers={"Host": "evil.example:8787"})
        assert bad_host.status_code == 403

        # Cross-origin browser mutation blocked
        bad_origin = client.put(
            "/api/v1/settings",
            headers={"Origin": "https://evil.example"},
            json={"settings": {"defaults.context_length": 4096}},
        )
        assert bad_origin.status_code == 403

        # Opaque "null" Origin blocked
        null_origin = client.put(
            "/api/v1/settings",
            headers={"Origin": "null"},
            json={"settings": {"defaults.context_length": 4096}},
        )
        assert null_origin.status_code == 403

        # Wrong local port blocked
        bad_port = client.put(
            "/api/v1/settings",
            headers={"Origin": "http://127.0.0.1:9999"},
            json={"settings": {"defaults.context_length": 4096}},
        )
        assert bad_port.status_code == 403

        # Configured control-plane origin allowed
        good_origin = client.put(
            "/api/v1/settings",
            headers={"Origin": f"http://127.0.0.1:{test_config.app.port}"},
            json={"settings": {"defaults.context_length": 8192}},
        )
        assert good_origin.status_code == 200

        # Vite dev server origin allowed
        vite_origin = client.put(
            "/api/v1/settings",
            headers={"Origin": "http://localhost:5173"},
            json={"settings": {"defaults.context_length": 8192}},
        )
        assert vite_origin.status_code == 200


def test_control_api_guard_disabled_when_external_access_enabled(
    test_config: ChassisConfig,
) -> None:
    cfg = test_config.model_copy(
        update={"security": test_config.security.model_copy(update={"external_access": True})}
    )
    app = create_app(cfg)
    with TestClient(app) as client:
        res = client.get("/api/v1/settings", headers={"Host": "my-box.lan:8787"})
        assert res.status_code == 200


def test_runtime_lifecycle_lock_serializes_concurrent_starts(
    test_config: ChassisConfig,
) -> None:
    manager = RuntimeManager(test_config)
    assert manager._get_runtime_lock("rt-a") is manager._get_runtime_lock("rt-a")
    assert manager._get_runtime_lock("rt-a") is not manager._get_runtime_lock("rt-b")

    active_calls = 0
    max_concurrent = 0
    counter_lock = threading.Lock()
    entered_first = threading.Event()

    def fake_start_unlocked(
        db: Any,
        runtime_id: str,
        params: StartRuntimeParams,
        reset_recovery: bool = True,
    ) -> dict[str, Any]:
        nonlocal active_calls, max_concurrent
        with counter_lock:
            active_calls += 1
            max_concurrent = max(max_concurrent, active_calls)
        entered_first.set()
        time.sleep(0.1)
        with counter_lock:
            active_calls -= 1
        return {"runtime_id": runtime_id, "ok": True}

    manager._start_instance_unlocked = fake_start_unlocked  # type: ignore[method-assign]

    errors: list[Exception] = []

    def worker() -> None:
        try:
            manager.start_instance(None, "rt-a", StartRuntimeParams(model_id="m-1"))  # type: ignore[arg-type]
        except Exception as exc:  # pragma: no cover
            errors.append(exc)

    t1 = threading.Thread(target=worker)
    t2 = threading.Thread(target=worker)
    t1.start()
    entered_first.wait(timeout=2.0)
    t2.start()
    t1.join(timeout=2.0)
    t2.join(timeout=2.0)

    assert not errors
    assert max_concurrent == 1
