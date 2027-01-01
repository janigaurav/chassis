"""Tests for single-hop pre-stream alias fallback routing."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import ChassisConfig
from app.gateway.app import create_gateway_app
from app.main import create_app
from app.models.alias import ModelAlias
from app.models.model import Model
from app.models.runtime import Runtime, RuntimeInstance
from app.runtimes.base import RuntimeInstanceHandle, RuntimeState


class FakeBackend:
    """Minimal mock OpenAI backend supporting normal, stream, and mid-stream drop modes."""

    def __init__(self, label: str, drop_mid_stream: bool = False) -> None:
        self.label = label
        self.drop_mid_stream = drop_mid_stream
        self.request_count = 0
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/health":
                    self.send_response(200)
                    self.end_headers()
                    self.wfile.write(b'{"status":"ok"}')
                    return
                self.send_response(404)
                self.end_headers()

            def do_POST(self) -> None:  # noqa: N802
                owner.request_count += 1
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))

                if body.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    first_chunk = {
                        "id": f"chatcmpl-{owner.label}",
                        "object": "chat.completion.chunk",
                        "model": body["model"],
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": f"hello from {owner.label}"},
                                "finish_reason": None if owner.drop_mid_stream else "stop",
                            }
                        ],
                    }
                    self.wfile.write(f"data: {json.dumps(first_chunk)}\n\n".encode())
                    self.wfile.flush()
                    if owner.drop_mid_stream:
                        # Drop TCP connection abruptly mid-stream without [DONE].
                        self.close_connection = True
                        return
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                    return

                payload = {
                    "id": f"chatcmpl-{owner.label}",
                    "object": "chat.completion",
                    "model": body["model"],
                    "choices": [
                        {
                            "index": 0,
                            "message": {
                                "role": "assistant",
                                "content": f"reply from {owner.label}",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 4},
                }
                encoded = json.dumps(payload).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(encoded)))
                self.end_headers()
                self.wfile.write(encoded)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._server.server_address[1]
        self.endpoint = f"http://127.0.0.1:{self.port}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> FakeBackend:
        self._thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self._server.shutdown()
        self._server.server_close()


def _seed_model(ctrl_app: Any, model_id: str, name: str) -> None:
    with ctrl_app.state.session_factory() as db:
        db.add(
            Model(
                id=model_id,
                name=name,
                provider="local_filesystem",
                filename=f"{name}.gguf",
                local_path=f"C:/Models/{name}.gguf",
                format="GGUF",
                download_status="completed",
            )
        )
        db.commit()


def _seed_ready_instance(
    ctrl_app: Any,
    test_config: ChassisConfig,
    inst_id: str,
    model_id: str,
    port: int,
    endpoint: str,
) -> None:
    with ctrl_app.state.session_factory() as db:
        rt = db.execute(select(Runtime).where(Runtime.type == "llama.cpp")).scalar_one()
        rt_id = rt.id
        db.add(
            RuntimeInstance(
                id=inst_id,
                runtime_id=rt_id,
                model_id=model_id,
                pid=9999,
                port=port,
                status=RuntimeState.READY.value,
                config_json={},
                started_at=datetime.now(UTC),
            )
        )
        db.commit()

    ctrl_app.state.runtime_manager.llama_cpp._handles[inst_id] = RuntimeInstanceHandle(
        instance_id=inst_id,
        runtime_id=rt_id,
        model_id=model_id,
        pid=9999,
        port=port,
        host="127.0.0.1",
        endpoint=endpoint,
        log_path=test_config.logs_dir / f"{inst_id}.log",
        command_args=[],
        state=RuntimeState.READY,
        started_at=datetime.now(UTC),
    )


def test_fallback_alias_validation_persistence_rename_and_delete(
    test_config: ChassisConfig,
) -> None:
    control_app = create_app(test_config)
    with TestClient(control_app) as ctrl:
        _seed_model(control_app, "m-1", "Model-A")
        _seed_model(control_app, "m-2", "Model-B")

        # Create backup first
        res_b = ctrl.post("/api/v1/aliases", json={"alias": "backup", "model_id": "m-2"})
        assert res_b.status_code == 201
        backup_id = res_b.json()["alias"]["id"]

        # Self-fallback on create rejected (400)
        res_self = ctrl.post(
            "/api/v1/aliases",
            json={"alias": "primary", "model_id": "m-1", "fallback_alias": "primary"},
        )
        assert res_self.status_code == 400

        # Unknown fallback on create rejected (404)
        res_missing = ctrl.post(
            "/api/v1/aliases",
            json={"alias": "primary", "model_id": "m-1", "fallback_alias": "nope"},
        )
        assert res_missing.status_code == 404

        # Valid create with fallback
        res_p = ctrl.post(
            "/api/v1/aliases",
            json={"alias": "primary", "model_id": "m-1", "fallback_alias": "backup"},
        )
        assert res_p.status_code == 201
        primary = res_p.json()["alias"]
        assert primary["fallback_alias"] == "backup"

        # Unrelated update preserves fallback_alias
        res_prio = ctrl.put(f"/api/v1/aliases/{primary['id']}", json={"priority": 50})
        assert res_prio.status_code == 200
        assert res_prio.json()["alias"]["priority"] == 50
        assert res_prio.json()["alias"]["fallback_alias"] == "backup"

        # Self-fallback on update rejected (400)
        res_self_upd = ctrl.put(
            f"/api/v1/aliases/{primary['id']}", json={"fallback_alias": "primary"}
        )
        assert res_self_upd.status_code == 400

        # Renaming backup updates referencing alias
        res_rename = ctrl.put(f"/api/v1/aliases/{backup_id}", json={"alias": "backup-v2"})
        assert res_rename.status_code == 200
        aliases = {a["id"]: a for a in ctrl.get("/api/v1/aliases").json()["aliases"]}
        assert aliases[primary["id"]]["fallback_alias"] == "backup-v2"

        # Deleting backup clears referencing alias
        assert ctrl.delete(f"/api/v1/aliases/{backup_id}").status_code == 200
        aliases = {a["id"]: a for a in ctrl.get("/api/v1/aliases").json()["aliases"]}
        assert aliases[primary["id"]]["fallback_alias"] is None


def test_prestream_fallback_on_503_and_single_hop_only(test_config: ChassisConfig) -> None:
    with FakeBackend("backup2") as b2:
        control_app = create_app(test_config)
        gateway_app = create_gateway_app(test_config, shared_app=control_app)
        with TestClient(control_app) as ctrl, TestClient(gateway_app) as gw:
            _seed_model(control_app, "m-p", "Primary")
            _seed_model(control_app, "m-b1", "Backup1")
            _seed_model(control_app, "m-b2", "Backup2")
            _seed_ready_instance(control_app, test_config, "i-b2", "m-b2", b2.port, b2.endpoint)

            ctrl.post("/api/v1/aliases", json={"alias": "backup2", "model_id": "m-b2"})
            ctrl.post(
                "/api/v1/aliases",
                json={"alias": "backup1", "model_id": "m-b1", "fallback_alias": "backup2"},
            )
            ctrl.post(
                "/api/v1/aliases",
                json={"alias": "primary", "model_id": "m-p", "fallback_alias": "backup1"},
            )

            key = ctrl.get("/api/v1/settings/api-key?reveal=true").json()["api_key"]
            headers = {"Authorization": f"Bearer {key}"}

            # primary -> backup1 (unloaded) -> backup2 (ready) must NOT chain
            res_chain = gw.post(
                "/v1/chat/completions",
                headers=headers,
                json={"model": "primary", "messages": [{"role": "user", "content": "hi"}]},
            )
            assert res_chain.status_code == 503
            assert b2.request_count == 0

            # backup1 -> backup2 (direct single hop) succeeds and preserves requested alias
            res_ok = gw.post(
                "/v1/chat/completions",
                headers=headers,
                json={"model": "backup1", "messages": [{"role": "user", "content": "hi"}]},
            )
            assert res_ok.status_code == 200
            assert res_ok.headers.get("X-Chassis-Fallback") == "backup2"
            assert res_ok.json()["model"] == "backup1"
            assert res_ok.json()["choices"][0]["message"]["content"] == "reply from backup2"
            assert b2.request_count == 1


def test_prestream_fallback_on_unreachable_and_no_midstream_replay(
    test_config: ChassisConfig,
) -> None:
    with FakeBackend("backup") as backup, FakeBackend("dropper", drop_mid_stream=True) as dropper:
        control_app = create_app(test_config)
        gateway_app = create_gateway_app(test_config, shared_app=control_app)
        with TestClient(control_app) as ctrl, TestClient(gateway_app) as gw:
            _seed_model(control_app, "m-dead", "Dead")
            _seed_model(control_app, "m-drop", "Dropper")
            _seed_model(control_app, "m-bak", "Backup")

            # Bind live dropper and backup backends; dead alias uses a patched resolver below.
            _seed_ready_instance(
                control_app, test_config, "i-drop", "m-drop", dropper.port, dropper.endpoint
            )
            _seed_ready_instance(
                control_app, test_config, "i-bak", "m-bak", backup.port, backup.endpoint
            )

            with control_app.state.session_factory() as db:
                rt = db.execute(select(Runtime).where(Runtime.type == "llama.cpp")).scalar_one()
                dead_inst = RuntimeInstance(
                    id="i-dead",
                    runtime_id=rt.id,
                    model_id="m-dead",
                    pid=9998,
                    port=1,
                    status=RuntimeState.READY.value,
                    config_json={},
                    started_at=datetime.now(UTC),
                )
                db.add(dead_inst)
                db.flush()
                db.add(
                    ModelAlias(
                        id="a-dead",
                        alias="dead",
                        model_id="m-dead",
                        runtime_instance_id="i-dead",
                        enabled=True,
                        priority=100,
                    )
                )
                db.commit()

            ctrl.post("/api/v1/aliases", json={"alias": "backup", "model_id": "m-bak"})
            ctrl.put("/api/v1/aliases/a-dead", json={"fallback_alias": "backup"})
            ctrl.post(
                "/api/v1/aliases",
                json={"alias": "dropper", "model_id": "m-drop", "fallback_alias": "backup"},
            )

            # Pretend "dead" passed health check moments before POST fails with RequestError
            orig_resolve = __import__(
                "app.gateway.app", fromlist=["resolve_alias_target"]
            ).resolve_alias_target

            def fake_resolve(db: Any, manager: Any, name: str) -> Any:
                if name == "dead":
                    from app.services.routing_service import ResolvedAliasTarget

                    return ResolvedAliasTarget(
                        alias="dead",
                        model_id="m-dead",
                        model_name="Dead",
                        backend_type="llama.cpp",
                        endpoint="http://127.0.0.1:1",
                        instance_id="i-dead",
                    )
                return orig_resolve(db, manager, name)

            import app.gateway.app as gw_mod

            gw_mod.resolve_alias_target = fake_resolve
            try:
                key = ctrl.get("/api/v1/settings/api-key?reveal=true").json()["api_key"]
                headers = {"Authorization": f"Bearer {key}"}

                # Non-stream unreachable -> falls back once
                res_ns = gw.post(
                    "/v1/chat/completions",
                    headers=headers,
                    json={"model": "dead", "messages": [{"role": "user", "content": "hi"}]},
                )
                assert res_ns.status_code == 200
                assert res_ns.headers.get("X-Chassis-Fallback") == "backup"
                assert res_ns.json()["model"] == "dead"

                # Streaming unreachable before first byte -> falls back once & keeps alias name
                with gw.stream(
                    "POST",
                    "/v1/chat/completions",
                    headers=headers,
                    json={
                        "model": "dead",
                        "messages": [{"role": "user", "content": "hi"}],
                        "stream": True,
                    },
                ) as res_s:
                    assert res_s.status_code == 200
                    assert res_s.headers.get("X-Chassis-Fallback") == "backup"
                    data_lines = [ln for ln in res_s.iter_lines() if ln.startswith("data:")]
                assert data_lines[-1] == "data: [DONE]"
                chunk = json.loads(data_lines[0][5:].strip())
                assert chunk["model"] == "dead"
                assert chunk["choices"][0]["delta"]["content"] == "hello from backup"

                backup_calls_before_drop = backup.request_count

                # Mid-stream drop must NOT trigger fallback replay
                with gw.stream(
                    "POST",
                    "/v1/chat/completions",
                    headers=headers,
                    json={
                        "model": "dropper",
                        "messages": [{"role": "user", "content": "hi"}],
                        "stream": True,
                    },
                ) as res_drop:
                    assert res_drop.status_code == 200
                    assert res_drop.headers.get("X-Chassis-Fallback") is None
                    drop_lines = [ln for ln in res_drop.iter_lines() if ln.startswith("data:")]
                assert any("hello from dropper" in ln for ln in drop_lines)
                assert not any("hello from backup" in ln for ln in drop_lines)
                assert backup.request_count == backup_calls_before_drop
            finally:
                gw_mod.resolve_alias_target = orig_resolve


def test_auto_activate_alias_on_gateway_request(
    test_config: ChassisConfig,
    tmp_path: Any,
) -> None:
    from pathlib import Path
    from unittest.mock import MagicMock

    from app.runtimes.base import RuntimeHealth, RuntimeInfo

    gguf = Path(tmp_path) / "AutoModel-Q4_K_M.gguf"
    gguf.write_bytes(b"GGUF\x03\x00\x00\x00demo")

    with FakeBackend("auto") as backend:
        control_app = create_app(test_config)
        gateway_app = create_gateway_app(test_config, shared_app=control_app)
        with TestClient(control_app) as ctrl, TestClient(gateway_app) as gw:
            with control_app.state.session_factory() as db:
                rt = db.execute(select(Runtime).where(Runtime.type == "llama.cpp")).scalar_one()
                rt.status = RuntimeState.DISCOVERED.value
                rt.executable_path = "C:\\llama-server.exe"
                db.add(
                    Model(
                        id="m-auto",
                        name="AutoModel-Q4_K_M",
                        provider="local_filesystem",
                        filename=gguf.name,
                        local_path=str(gguf),
                        format="GGUF",
                        download_status="completed",
                    )
                )
                db.commit()

            mock_adapter = MagicMock()
            mock_adapter.detect.return_value = RuntimeInfo(
                name="llama.cpp",
                type="llama.cpp",
                available=True,
                version="1.2.0",
                executable_path="C:\\llama-server.exe",
            )
            handle = RuntimeInstanceHandle(
                instance_id="inst-auto",
                runtime_id=rt.id,
                model_id="m-auto",
                pid=4321,
                port=backend.port,
                host="127.0.0.1",
                endpoint=backend.endpoint,
                log_path=test_config.logs_dir / "auto.log",
                command_args=[],
                state=RuntimeState.READY,
                started_at=datetime.now(UTC),
            )
            mock_adapter.start.side_effect = lambda cfg: RuntimeInstanceHandle(
                instance_id=cfg.instance_id,
                runtime_id=cfg.runtime_id,
                model_id=cfg.model_id,
                pid=4321,
                port=backend.port,
                host="127.0.0.1",
                endpoint=backend.endpoint,
                log_path=handle.log_path,
                command_args=[],
                state=RuntimeState.READY,
                started_at=datetime.now(UTC),
            )
            mock_adapter.get_handle.side_effect = lambda iid: RuntimeInstanceHandle(
                instance_id=iid,
                runtime_id=rt.id,
                model_id="m-auto",
                pid=4321,
                port=backend.port,
                host="127.0.0.1",
                endpoint=backend.endpoint,
                log_path=handle.log_path,
                command_args=[],
                state=RuntimeState.READY,
                started_at=datetime.now(UTC),
            )
            mock_adapter.health.return_value = RuntimeHealth(
                state=RuntimeState.READY,
                http_status=200,
                detail="ready",
                pid=4321,
                port=backend.port,
            )
            control_app.state.runtime_manager.llama_cpp = mock_adapter

            alias_res = ctrl.post(
                "/api/v1/aliases",
                json={"alias": "auto-coder", "model_id": "m-auto"},
            )
            assert alias_res.status_code == 201
            assert alias_res.json()["alias"]["ready"] is False

            key = ctrl.get("/api/v1/settings/api-key?reveal=true").json()["api_key"]
            res = gw.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={"model": "auto-coder", "messages": [{"role": "user", "content": "hi"}]},
            )
            assert res.status_code == 200
            assert res.json()["choices"][0]["message"]["content"] == "reply from auto"
            assert mock_adapter.start.call_count == 1
            aliases_after = ctrl.get("/api/v1/aliases").json()["aliases"]
            auto_item = next(a for a in aliases_after if a["alias"] == "auto-coder")
            assert auto_item["ready"] is True
