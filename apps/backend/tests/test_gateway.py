"""Contract and integration tests for local API keys, aliases, and the OpenAI gateway."""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.gateway.app import create_gateway_app
from app.gateway.sanitizer import GatewayRequestError, sanitize_chat_completion_payload
from app.main import create_app
from app.runtimes.base import RuntimeHealth, RuntimeInfo, RuntimeInstanceHandle, RuntimeState


def test_sanitizer_translates_and_rejects_unsupported() -> None:
    cleaned, notes = sanitize_chat_completion_payload(
        {
            "model": "coding-fast",
            "messages": [{"role": "user", "content": "hi"}],
            "max_completion_tokens": 128,
            "store": True,
            "parallel_tool_calls": True,
            "stream": False,
            "stream_options": {"include_usage": True},
        },
        backend_type="llama.cpp",
        target_model_name="Qwen3-4B",
    )
    assert cleaned["model"] == "Qwen3-4B"
    assert cleaned["max_tokens"] == 128
    assert "max_completion_tokens" not in cleaned
    assert "store" not in cleaned
    assert "parallel_tool_calls" not in cleaned
    assert "stream_options" not in cleaned
    assert "translate:max_completion_tokens->max_tokens" in notes

    for bad in (
        {"model": "coding-fast", "messages": [{"role": "user", "content": "hi"}], "n": 2},
        {"model": "coding-fast", "messages": [{"role": "user", "content": "hi"}], "audio": {}},
    ):
        try:
            sanitize_chat_completion_payload(bad, "llama.cpp", "Qwen3-4B")
            raise AssertionError("Expected GatewayRequestError")
        except GatewayRequestError as exc:
            assert exc.code == "unsupported_feature"


def _start_mock_llama_http_server() -> tuple[HTTPServer, list[dict]]:
    captured_requests: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            body = json.loads(raw.decode("utf-8"))
            captured_requests.append(body)

            if body.get("stream"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                chunk1 = json.dumps(
                    {
                        "id": "chatcmpl-1",
                        "object": "chat.completion.chunk",
                        "model": body["model"],
                        "choices": [
                            {"index": 0, "delta": {"content": "def add"}, "finish_reason": None}
                        ],
                    }
                )
                chunk2 = json.dumps(
                    {
                        "id": "chatcmpl-1",
                        "object": "chat.completion.chunk",
                        "model": body["model"],
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": "(a, b): pass"},
                                "finish_reason": "stop",
                            }
                        ],
                    }
                )
                self.wfile.write(f"data: {chunk1}\n\n".encode())
                self.wfile.write(f"data: {chunk2}\n\n".encode())
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()
            else:
                res = json.dumps(
                    {
                        "id": "chatcmpl-1",
                        "object": "chat.completion",
                        "model": body["model"],
                        "choices": [
                            {
                                "index": 0,
                                "message": {"role": "assistant", "content": "OK"},
                                "finish_reason": "stop",
                            }
                        ],
                    }
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(res)))
                self.end_headers()
                self.wfile.write(res)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, captured_requests


def test_gateway_auth_aliases_and_streaming(
    test_config: ChassisConfig,
    tmp_path: Path,
) -> None:
    model_file = tmp_path / "Qwen3-4B-Q4_K_M.gguf"
    model_file.write_bytes(b"GGUF\x03\x00\x00\x00demo")

    mock_backend, captured = _start_mock_llama_http_server()
    backend_port = mock_backend.server_address[1]

    try:
        control_app = create_app(test_config)
        with TestClient(control_app) as ctrl:
            manager = control_app.state.runtime_manager
            mock_adapter = MagicMock()
            mock_adapter.detect.return_value = RuntimeInfo(
                name="llama.cpp",
                type="llama.cpp",
                available=True,
                version="1.2.0-dev",
                executable_path="C:\\llama-server.exe",
                backends=["cpu", "vulkan"],
            )
            log_path = test_config.logs_dir / "runtimes" / "gw-mock.log"
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text("ready\n", encoding="utf-8")

            def fake_start(cfg) -> RuntimeInstanceHandle:
                handle = RuntimeInstanceHandle(
                    instance_id=cfg.instance_id,
                    runtime_id=cfg.runtime_id,
                    model_id=cfg.model_id,
                    pid=9999,
                    port=backend_port,
                    host="127.0.0.1",
                    endpoint=f"http://127.0.0.1:{backend_port}",
                    log_path=log_path,
                    command_args=["llama-server.exe"],
                    state=RuntimeState.READY,
                    started_at=datetime.now(UTC),
                )
                mock_adapter.get_handle.return_value = handle
                return handle

            mock_adapter.start.side_effect = fake_start
            mock_adapter.health.return_value = RuntimeHealth(
                state=RuntimeState.READY,
                http_status=200,
                detail="ready",
                pid=9999,
                port=backend_port,
            )
            mock_adapter.stop.return_value = True
            manager.llama_cpp = mock_adapter

            key_info = ctrl.get("/api/v1/settings/api-key", params={"reveal": "true"}).json()
            api_key = key_info["api_key"]
            assert api_key.startswith("ch_local_")

            imp = ctrl.post("/api/v1/models/import", json={"path": str(model_file)}).json()
            model_id = imp["models"][0]["id"]

            alias_res = ctrl.post(
                "/api/v1/aliases",
                json={"alias": "coding-fast", "model_id": model_id},
            )
            assert alias_res.status_code == 201
            alias_id = alias_res.json()["alias"]["id"]

            gw_cfg = test_config.model_copy(
                update={
                    "gateway": test_config.gateway.model_copy(
                        update={"auto_activate_alias": False}
                    )
                }
            )
            gateway_app = create_gateway_app(gw_cfg, shared_app=control_app)
            with TestClient(gateway_app) as gw:
                unauth = gw.get("/v1/models")
                assert unauth.status_code == 401
                assert unauth.json()["error"]["code"] == "invalid_api_key"

                headers = {"Authorization": f"Bearer {api_key}"}

                not_loaded = gw.post(
                    "/v1/chat/completions",
                    headers=headers,
                    json={"model": "coding-fast", "messages": [{"role": "user", "content": "hi"}]},
                )
                assert not_loaded.status_code == 503
                assert not_loaded.json()["error"]["code"] == "model_not_loaded"

                act = ctrl.post(f"/api/v1/aliases/{alias_id}/activate")
                assert act.status_code == 200
                assert act.json()["alias"]["ready"] is True

                models_res = gw.get("/v1/models", headers=headers)
                assert models_res.status_code == 200
                assert models_res.json()["data"][0]["id"] == "coding-fast"

                unknown = gw.post(
                    "/v1/chat/completions",
                    headers=headers,
                    json={
                        "model": "missing-alias",
                        "messages": [{"role": "user", "content": "hi"}],
                    },
                )
                assert unknown.status_code == 404
                assert unknown.json()["error"]["code"] == "unknown_model"

                chat = gw.post(
                    "/v1/chat/completions",
                    headers=headers,
                    json={
                        "model": "coding-fast",
                        "messages": [{"role": "user", "content": "hi"}],
                        "max_completion_tokens": 32,
                    },
                )
                assert chat.status_code == 200
                assert chat.json()["model"] == "coding-fast"
                assert chat.json()["choices"][0]["message"]["content"] == "OK"
                assert captured[-1]["model"] == "Qwen3-4B-Q4_K_M"
                assert captured[-1]["max_tokens"] == 32

                with gw.stream(
                    "POST",
                    "/v1/chat/completions",
                    headers=headers,
                    json={
                        "model": "coding-fast",
                        "messages": [{"role": "user", "content": "stream"}],
                        "stream": True,
                    },
                ) as sse:
                    assert sse.status_code == 200
                    lines = [line for line in sse.iter_lines() if line]
                    assert any('"model":"coding-fast"' in line for line in lines)
                    assert lines[-1] == "data: [DONE]"

                rotated = ctrl.post("/api/v1/settings/api-key/rotate").json()
                new_key = rotated["api_key"]
                assert new_key != api_key
                old_rejected = gw.get("/v1/models", headers=headers)
                assert old_rejected.status_code == 401
                new_ok = gw.get("/v1/models", headers={"Authorization": f"Bearer {new_key}"})
                assert new_ok.status_code == 200

            recent = ctrl.get("/api/v1/system/requests").json()["requests"]
            assert len(recent) >= 2
    finally:
        mock_backend.shutdown()
        mock_backend.server_close()
