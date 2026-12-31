"""API contract and health endpoint tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.main import create_app


def test_health_and_readiness_endpoints(test_config: ChassisConfig) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        health_res = client.get("/health")
        assert health_res.status_code == 200
        assert health_res.json()["status"] == "ok"
        assert health_res.json()["service"] == "chassis"

        ready_res = client.get("/ready")
        assert ready_res.status_code == 200
        assert ready_res.json() == {"status": "ready", "database": "connected"}

        sys_health = client.get("/api/v1/system/health")
        assert sys_health.status_code == 200
        body = sys_health.json()
        assert body["status"] == "ok"
        assert body["database"]["status"] == "connected"
        assert body["privacy"]["external_access"] is False
        assert body["privacy"]["api_key_required"] is True

        sys_info = client.get("/api/v1/system/info")
        assert sys_info.status_code == 200
        info = sys_info.json()
        assert info["cpu"]["logical_cores"] >= 1
        assert info["memory"]["total_bytes"] > 0
        assert "cpu" in info["available_backends"]


def test_settings_roundtrip_and_validation(test_config: ChassisConfig) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        initial = client.get("/api/v1/settings")
        assert initial.status_code == 200
        assert initial.json()["persisted"] == {}

        update = client.put(
            "/api/v1/settings",
            json={"settings": {"defaults.context_length": 12288, "defaults.parallel_slots": 2}},
        )
        assert update.status_code == 200
        assert update.json()["persisted"]["defaults.context_length"] == 12288

        bad_key = client.put(
            "/api/v1/settings",
            json={"settings": {"security.external_access": True}},
        )
        assert bad_key.status_code == 422

        unknown_key = client.put(
            "/api/v1/settings",
            json={"settings": {"defaults.unknown": 1}},
        )
        assert unknown_key.status_code == 422

        bad_bool = client.put(
            "/api/v1/settings",
            json={"settings": {"runtimes.llama_cpp.enabled": "false"}},
        )
        assert bad_bool.status_code == 422

        bad_ctx = client.put(
            "/api/v1/settings",
            json={"settings": {"defaults.context_length": 10}},
        )
        assert bad_ctx.status_code == 422

        disabled = client.put(
            "/api/v1/settings",
            json={"settings": {"runtimes.llama_cpp.enabled": False}},
        )
        assert disabled.status_code == 200
        assert disabled.json()["persisted"]["runtimes.llama_cpp.enabled"] is False


def test_serves_built_dashboard_safely(test_config: ChassisConfig) -> None:
    dist_dir = test_config.frontend_dist_dir
    dist_dir.mkdir(parents=True, exist_ok=True)
    (dist_dir / "index.html").write_text("<html><body>Chassis UI</body></html>", encoding="utf-8")

    app = create_app(test_config)
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert "Chassis UI" in root.text

        traversal = client.get("/..%2Fconfig%2Fdefault.yaml")
        assert traversal.status_code == 404
