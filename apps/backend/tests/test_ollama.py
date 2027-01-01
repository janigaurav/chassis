"""Tests for the local Ollama runtime adapter, API endpoints, and gateway routing."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.gateway.app import create_gateway_app
from app.main import create_app


class FakeOllamaServer:
    """Minimal mock Ollama server implementing /api/version, /api/tags, and /v1/chat."""

    def __init__(self) -> None:
        self.seen_bodies: list[dict[str, Any]] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:  # noqa: N802
                if self.path == "/api/version":
                    self._send_json(200, {"version": "0.6.5"})
                    return
                if self.path == "/api/tags":
                    self._send_json(
                        200,
                        {
                            "models": [
                                {
                                    "name": "qwen2.5-coder:7b",
                                    "size": 4683087332,
                                    "details": {
                                        "family": "qwen2",
                                        "parameter_size": "7.6B",
                                        "quantization_level": "Q4_K_M",
                                    },
                                }
                            ]
                        },
                    )
                    return
                self._send_json(404, {"error": "not found"})

            def do_POST(self) -> None:  # noqa: N802
                if self.path == "/v1/chat/completions":
                    length = int(self.headers.get("Content-Length", "0"))
                    body = json.loads(self.rfile.read(length).decode("utf-8"))
                    owner.seen_bodies.append(body)
                    self._send_json(
                        200,
                        {
                            "id": "chatcmpl-ollama-1",
                            "object": "chat.completion",
                            "model": body["model"],
                            "choices": [
                                {
                                    "index": 0,
                                    "message": {"role": "assistant", "content": "ok from ollama"},
                                    "finish_reason": "stop",
                                }
                            ],
                            "usage": {"prompt_tokens": 8, "completion_tokens": 3},
                        },
                    )
                    return
                self._send_json(404, {"error": "not found"})

            def _send_json(self, code: int, payload: Any) -> None:
                data = json.dumps(payload).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self._server.server_address[1]}"
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)

    def __enter__(self) -> FakeOllamaServer:
        self._thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self._server.shutdown()
        self._server.server_close()


def test_ollama_detect_sync_connect_route_and_disconnect(test_config: ChassisConfig) -> None:
    with FakeOllamaServer() as fake:
        cfg = test_config.model_copy(
            update={
                "runtimes": test_config.runtimes.model_copy(
                    update={
                        "ollama": test_config.runtimes.ollama.model_copy(
                            update={"enabled": True, "endpoint": fake.base_url}
                        )
                    }
                )
            }
        )
        control_app = create_app(cfg)
        gateway_app = create_gateway_app(cfg, shared_app=control_app)
        with TestClient(control_app) as ctrl, TestClient(gateway_app) as gw:
            runtimes = ctrl.get("/api/v1/runtimes").json()["runtimes"]
            ollama_rt = next(rt for rt in runtimes if rt["type"] == "ollama")
            assert ollama_rt["available"] is True
            assert ollama_rt["version"] == "0.6.5"
            assert ollama_rt["managed"] is False
            assert ollama_rt["capabilities"]["managed_lifecycle"] is False

            listed = ctrl.get("/api/v1/runtimes/ollama/models").json()
            assert listed["available"] is True
            assert listed["models"][0]["name"] == "qwen2.5-coder:7b"

            synced = ctrl.post("/api/v1/runtimes/ollama/sync-models")
            assert synced.status_code == 200
            assert synced.json()["synced_count"] == 1
            model_id = synced.json()["models"][0]["id"]

            # Unpulled model tag fails cleanly
            bad_start = ctrl.post(
                f"/api/v1/runtimes/{ollama_rt['id']}/start",
                json={"model_id": model_id, "remote_model_name": "missing:1b"},
            )
            assert bad_start.status_code == 404
            assert "ollama pull missing:1b" in bad_start.json()["detail"]

            # Connect pulled model
            started = ctrl.post(
                f"/api/v1/runtimes/{ollama_rt['id']}/start",
                json={"model_id": model_id},
            )
            assert started.status_code == 200
            inst = started.json()["instance"]
            assert inst["status"] == "ready"

            # Create alias and route through unified gateway
            alias_res = ctrl.post(
                "/api/v1/aliases",
                json={
                    "alias": "ollama-coder",
                    "model_id": model_id,
                    "runtime_instance_id": inst["id"],
                },
            )
            assert alias_res.status_code == 201

            key = ctrl.get("/api/v1/settings/api-key?reveal=true").json()["api_key"]
            chat = gw.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "model": "ollama-coder",
                    "messages": [{"role": "user", "content": "hi"}],
                    "parallel_tool_calls": True,
                },
            )
            assert chat.status_code == 200
            assert chat.json()["model"] == "ollama-coder"
            assert chat.json()["choices"][0]["message"]["content"] == "ok from ollama"
            assert fake.seen_bodies[0]["model"] == "qwen2.5-coder:7b"
            assert "parallel_tool_calls" not in fake.seen_bodies[0]

            # Stop only disconnects handle; external Ollama remains reachable
            stopped = ctrl.post(
                f"/api/v1/runtimes/{ollama_rt['id']}/stop",
                json={"instance_id": inst["id"]},
            )
            assert stopped.status_code == 200
            assert stopped.json()["instance"]["status"] == "stopped"
            still_up = ctrl.get("/api/v1/runtimes/ollama/models").json()
            assert still_up["available"] is True


def test_ollama_unreachable_degrades_gracefully(test_config: ChassisConfig) -> None:
    cfg = test_config.model_copy(
        update={
            "runtimes": test_config.runtimes.model_copy(
                update={
                    "ollama": test_config.runtimes.ollama.model_copy(
                        update={"enabled": True, "endpoint": "http://127.0.0.1:1"}
                    )
                }
            )
        }
    )
    app = create_app(cfg)
    with TestClient(app) as ctrl:
        runtimes = ctrl.get("/api/v1/runtimes").json()["runtimes"]
        ollama_rt = next(rt for rt in runtimes if rt["type"] == "ollama")
        assert ollama_rt["available"] is False
        assert ollama_rt["status"] == "unavailable"
