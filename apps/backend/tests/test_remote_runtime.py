"""Tests for remote OpenAI-compatible runtime support and gateway auth injection."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.gateway.app import create_gateway_app
from app.main import create_app
from app.runtimes.remote_openai import RemoteRuntimeError, normalize_remote_endpoint

REMOTE_SECRET = "hf_test_secret_token_value"


class FakeOpenAIServer:
    """Small local OpenAI-compatible server that enforces a bearer token."""

    def __init__(self, expected_key: str) -> None:
        self.expected_key = expected_key
        self.requests: list[dict[str, Any]] = []
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def _read_body(self) -> dict[str, Any]:
                length = int(self.headers.get("Content-Length", "0"))
                raw = self.rfile.read(length) if length else b""
                try:
                    parsed = json.loads(raw.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    parsed = {}
                return parsed if isinstance(parsed, dict) else {}

            def _send_json(self, status: int, payload: dict[str, Any]) -> None:
                body = json.dumps(payload).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _authorized(self) -> bool:
                return self.headers.get("Authorization") == f"Bearer {owner.expected_key}"

            def do_GET(self) -> None:  # noqa: N802
                owner.requests.append(
                    {
                        "method": "GET",
                        "path": self.path,
                        "authorization": self.headers.get("Authorization"),
                    }
                )
                if self.path != "/v1/models":
                    self._send_json(404, {"error": {"message": "not found"}})
                    return
                if not self._authorized():
                    self._send_json(401, {"error": {"message": "invalid token"}})
                    return
                self._send_json(
                    200,
                    {
                        "object": "list",
                        "data": [{"id": "remote-model", "object": "model", "owned_by": "remote"}],
                    },
                )

            def do_POST(self) -> None:  # noqa: N802
                body = self._read_body()
                owner.requests.append(
                    {
                        "method": "POST",
                        "path": self.path,
                        "authorization": self.headers.get("Authorization"),
                        "body": body,
                    }
                )
                if self.path != "/v1/chat/completions":
                    self._send_json(404, {"error": {"message": "not found"}})
                    return
                if not self._authorized():
                    self._send_json(401, {"error": {"message": "invalid token"}})
                    return
                messages = body.get("messages") or []
                if any(
                    isinstance(msg, dict) and msg.get("content") == "trigger-unauthorized"
                    for msg in messages
                ):
                    self._send_json(401, {"error": {"message": "upstream key rejected"}})
                    return
                model = str(body.get("model") or "")
                if body.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    chunk = json.dumps(
                        {
                            "id": "chatcmpl-remote-stream",
                            "object": "chat.completion.chunk",
                            "model": model,
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": {"content": f"streamed from {model}"},
                                    "finish_reason": None,
                                }
                            ],
                        }
                    )
                    self.wfile.write(f"data: {chunk}\n\n".encode())
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                    return
                reasoning_only = any(
                    isinstance(msg, dict) and msg.get("content") == "trigger-reasoning-only"
                    for msg in messages
                )
                message = (
                    {
                        "role": "assistant",
                        "content": "",
                        "reasoning_content": "reasoned reply",
                    }
                    if reasoning_only
                    else {
                        "role": "assistant",
                        "content": f"remote reply from {model}",
                    }
                )
                self._send_json(
                    200,
                    {
                        "id": "chatcmpl-remote",
                        "object": "chat.completion",
                        "model": model,
                        "choices": [
                            {
                                "index": 0,
                                "message": message,
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 3, "completion_tokens": 4, "total_tokens": 7},
                    },
                )

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture()
def fake_openai() -> FakeOpenAIServer:
    server = FakeOpenAIServer(REMOTE_SECRET)
    try:
        yield server
    finally:
        server.close()


def _import_model(client: TestClient, tmp_path: Path) -> str:
    model_file = tmp_path / "Qwen3-4B-Q4_K_M.gguf"
    model_file.write_bytes(b"GGUF\x03\x00\x00\x00demo")
    response = client.post("/api/v1/models/import", json={"path": str(model_file)})
    assert response.status_code == 200
    return response.json()["models"][0]["id"]


def test_normalize_remote_endpoint() -> None:
    assert normalize_remote_endpoint("https://gpu.example.com/") == "https://gpu.example.com"
    assert normalize_remote_endpoint(" https://gpu.example.com/v1 ") == "https://gpu.example.com"
    assert (
        normalize_remote_endpoint("https://gpu.example.com/api/v1/")
        == "https://gpu.example.com/api"
    )
    assert normalize_remote_endpoint("http://127.0.0.1:8000") == "http://127.0.0.1:8000"

    for bad in (
        "",
        "ftp://gpu.example.com",
        "gpu.example.com",
        "https://user:pass@gpu.example.com",
        "https://gpu.example.com/v1?token=abc",
        "https://gpu.example.com/v1#frag",
        "https://" + "a" * 260 + ".example.com",
    ):
        with pytest.raises(RemoteRuntimeError) as exc_info:
            normalize_remote_endpoint(bad)
        assert exc_info.value.code == "invalid_endpoint"


def test_remote_runtime_registration_lifecycle_and_secret_handling(
    test_config: ChassisConfig,
    tmp_path: Path,
    fake_openai: FakeOpenAIServer,
) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        model_id = _import_model(client, tmp_path)

        register = client.post(
            "/api/v1/runtimes/remote",
            json={
                "name": "Colab GPU",
                "endpoint": fake_openai.base_url + "/v1",
                "api_key": REMOTE_SECRET,
            },
        )
        assert register.status_code == 200
        runtime = register.json()["runtime"]
        assert runtime["type"] == "remote_openai"
        assert runtime["endpoint"] == fake_openai.base_url
        assert runtime["managed"] is False
        assert runtime["available"] is True
        assert REMOTE_SECRET not in register.text

        settings_res = client.get("/api/v1/settings")
        assert settings_res.status_code == 200
        assert "runtime_secret." not in settings_res.text
        assert REMOTE_SECRET not in settings_res.text

        # Updating without an API key keeps the stored secret; trailing /v1 is normalized.
        update = client.post(
            "/api/v1/runtimes/remote",
            json={"name": "Colab GPU", "endpoint": fake_openai.base_url + "/v1/"},
        )
        assert update.status_code == 200
        rt_id = update.json()["runtime"]["id"]

        start = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"model_id": model_id, "remote_model_name": "remote-model"},
        )
        assert start.status_code == 200
        instance = start.json()["instance"]
        assert instance["status"] == "ready"
        assert instance["endpoint"] == fake_openai.base_url
        assert instance["pid"] is None
        assert instance["port"] is None
        assert instance["config"]["remote_model_name"] == "remote-model"
        assert fake_openai.requests[-1]["method"] == "GET"
        assert fake_openai.requests[-1]["path"] == "/v1/models"
        assert fake_openai.requests[-1]["authorization"] == f"Bearer {REMOTE_SECRET}"
        inst_id = instance["id"]

        # A second start with replace_active disabled must be rejected.
        conflict = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={
                "model_id": model_id,
                "remote_model_name": "remote-model",
                "replace_active": False,
            },
        )
        assert conflict.status_code == 409
        # A normal start replaces the previous instance on the same remote runtime.
        replaced = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"model_id": model_id, "remote_model_name": "remote-model"},
        )
        assert replaced.status_code == 200
        inst_id = replaced.json()["instance"]["id"]

        health = client.get(f"/api/v1/runtimes/{rt_id}/health", params={"instance_id": inst_id})
        assert health.status_code == 200
        assert health.json()["state"] == "ready"
        assert health.json()["http_status"] == 200

        logs = client.get(f"/api/v1/runtimes/{rt_id}/logs", params={"instance_id": inst_id})
        assert logs.status_code == 200
        log_text = "\n".join(logs.json()["lines"])
        assert "Connected to remote endpoint" in log_text
        assert REMOTE_SECRET not in log_text

        probe = client.post(
            f"/api/v1/runtimes/{rt_id}/test-completion",
            json={"prompt": "say hi", "max_tokens": 16},
        )
        assert probe.status_code == 200
        assert probe.json()["content"] == "remote reply from remote-model"
        last_post = fake_openai.requests[-1]
        assert last_post["path"] == "/v1/chat/completions"
        assert last_post["authorization"] == f"Bearer {REMOTE_SECRET}"
        assert last_post["body"]["model"] == "remote-model"
        assert last_post["body"]["chat_template_kwargs"] == {"enable_thinking": False}

        # Thinking models can return only reasoning_content on a short probe.
        reasoning_probe = client.post(
            f"/api/v1/runtimes/{rt_id}/test-completion",
            json={"prompt": "trigger-reasoning-only", "max_tokens": 64},
        )
        assert reasoning_probe.status_code == 200
        assert reasoning_probe.json()["content"] == "reasoned reply"

        stopped = client.post(f"/api/v1/runtimes/{rt_id}/stop", json={"instance_id": inst_id})
        assert stopped.status_code == 200
        assert stopped.json()["instance"]["status"] == "stopped"
        stopped_probe = client.post(
            f"/api/v1/runtimes/{rt_id}/test-completion",
            json={"prompt": "hi"},
        )
        assert stopped_probe.status_code == 404

        restarted = client.post(f"/api/v1/runtimes/{rt_id}/restart", json={"instance_id": inst_id})
        assert restarted.status_code == 200
        assert restarted.json()["instance"]["status"] == "ready"
        assert restarted.json()["instance"]["config"]["remote_model_name"] == "remote-model"
        assert restarted.json()["instance"]["id"] != inst_id

        deleted = client.delete(f"/api/v1/runtimes/{rt_id}")
        assert deleted.status_code == 200
        assert deleted.json() == {"deleted": True, "id": rt_id}
        assert client.get(f"/api/v1/runtimes/{rt_id}").status_code == 404
        assert client.delete(f"/api/v1/runtimes/{rt_id}").status_code == 404

        listed = client.get("/api/v1/runtimes").json()["runtimes"]
        assert all(item["id"] != rt_id for item in listed)
        llama_rt = next(item for item in listed if item["type"] == "llama.cpp")
        assert client.delete(f"/api/v1/runtimes/{llama_rt['id']}").status_code == 409


def test_remote_runtime_validation_and_auth_failure(
    test_config: ChassisConfig,
    tmp_path: Path,
    fake_openai: FakeOpenAIServer,
) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        model_id = _import_model(client, tmp_path)

        bad_endpoint = client.post(
            "/api/v1/runtimes/remote",
            json={"name": "Bad", "endpoint": "ftp://example.com"},
        )
        assert bad_endpoint.status_code == 400
        assert "valid http:// or https:// URL" in bad_endpoint.json()["detail"]

        name_conflict = client.post(
            "/api/v1/runtimes/remote",
            json={"name": "llama.cpp", "endpoint": fake_openai.base_url},
        )
        assert name_conflict.status_code == 409

        register = client.post(
            "/api/v1/runtimes/remote",
            json={"name": "Kaggle GPU", "endpoint": fake_openai.base_url, "api_key": "wrong-key"},
        )
        assert register.status_code == 200
        rt_id = register.json()["runtime"]["id"]

        failed = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"model_id": model_id},
        )
        assert failed.status_code == 502
        assert failed.json()["detail"] == "Remote endpoint rejected the API key."

        runtimes = client.get("/api/v1/runtimes").json()["runtimes"]
        kaggle = next(item for item in runtimes if item["id"] == rt_id)
        assert kaggle["active_instance"] is None
        assert kaggle["recent_instances"][0]["status"] == "failed"
        assert kaggle["recent_instances"][0]["last_error"] == (
            "Remote endpoint rejected the API key."
        )

        fixed = client.post(
            "/api/v1/runtimes/remote",
            json={"name": "Kaggle GPU", "endpoint": fake_openai.base_url, "api_key": REMOTE_SECRET},
        )
        assert fixed.status_code == 200
        started = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"model_id": model_id},
        )
        assert started.status_code == 200
        assert started.json()["instance"]["status"] == "ready"
        assert started.json()["instance"]["config"]["remote_model_name"] == "Qwen3-4B-Q4_K_M"


def test_remote_gateway_auth_injection_and_restart_persistence(
    test_config: ChassisConfig,
    tmp_path: Path,
    fake_openai: FakeOpenAIServer,
) -> None:
    model_id: str | None = None
    alias_id: str | None = None
    api_key: str | None = None
    rt_id: str | None = None

    control_app = create_app(test_config)
    with TestClient(control_app) as ctrl:
        model_id = _import_model(ctrl, tmp_path)
        register = ctrl.post(
            "/api/v1/runtimes/remote",
            json={
                "name": "Hugging Face Endpoint",
                "endpoint": fake_openai.base_url,
                "api_key": REMOTE_SECRET,
            },
        )
        assert register.status_code == 200
        rt_id = register.json()["runtime"]["id"]
        started = ctrl.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"model_id": model_id, "remote_model_name": "Qwen/Qwen3-4B-Instruct"},
        )
        assert started.status_code == 200

        alias_res = ctrl.post(
            "/api/v1/aliases",
            json={"alias": "remote-fast", "model_id": model_id},
        )
        assert alias_res.status_code == 201
        alias_id = alias_res.json()["alias"]["id"]
        assert alias_res.json()["alias"]["runtime_type"] == "remote_openai"
        assert alias_res.json()["alias"]["ready"] is True

        api_key = ctrl.get(
            "/api/v1/settings/api-key", params={"reveal": "true"}
        ).json()["api_key"]

        gateway_app = create_gateway_app(test_config, shared_app=control_app)
        with TestClient(gateway_app) as gw:
            headers = {"Authorization": f"Bearer {api_key}"}

            models_res = gw.get("/v1/models", headers=headers)
            assert models_res.status_code == 200
            entry = next(m for m in models_res.json()["data"] if m["id"] == "remote-fast")
            assert entry["chassis"]["runtime_type"] == "remote_openai"
            assert entry["chassis"]["ready"] is True

            chat = gw.post(
                "/v1/chat/completions",
                headers=headers,
                json={
                    "model": "remote-fast",
                    "messages": [{"role": "user", "content": "hello"}],
                },
            )
            assert chat.status_code == 200
            assert chat.json()["model"] == "remote-fast"
            assert chat.json()["choices"][0]["message"]["content"] == (
                "remote reply from Qwen/Qwen3-4B-Instruct"
            )
            assert REMOTE_SECRET not in chat.text
            upstream_chat = fake_openai.requests[-1]
            assert upstream_chat["authorization"] == f"Bearer {REMOTE_SECRET}"
            assert upstream_chat["body"]["model"] == "Qwen/Qwen3-4B-Instruct"

            with gw.stream(
                "POST",
                "/v1/chat/completions",
                headers=headers,
                json={
                    "model": "remote-fast",
                    "messages": [{"role": "user", "content": "stream"}],
                    "stream": True,
                },
            ) as sse:
                assert sse.status_code == 200
                lines = [line for line in sse.iter_lines() if line]
                assert any('"model":"remote-fast"' in line for line in lines)
                assert any("streamed from Qwen/Qwen3-4B-Instruct" in line for line in lines)
                assert lines[-1] == "data: [DONE]"
            upstream_stream = fake_openai.requests[-1]
            assert upstream_stream["body"]["stream"] is True
            assert upstream_stream["authorization"] == f"Bearer {REMOTE_SECRET}"

            upstream_auth_fail = gw.post(
                "/v1/chat/completions",
                headers=headers,
                json={
                    "model": "remote-fast",
                    "messages": [{"role": "user", "content": "trigger-unauthorized"}],
                },
            )
            assert upstream_auth_fail.status_code == 401
            assert upstream_auth_fail.json()["error"]["code"] == "backend_auth_error"
            assert upstream_auth_fail.json()["error"]["message"] == "upstream key rejected"

            requests_log = ctrl.get("/api/v1/system/requests").json()["requests"]
            assert any(item["backend_type"] == "remote_openai" for item in requests_log)

    # Simulate a full control-plane restart: in-memory handles are gone, DB persists.
    assert model_id and alias_id and api_key and rt_id
    restarted_app = create_app(test_config)
    with TestClient(restarted_app) as ctrl:
        runtimes = ctrl.get("/api/v1/runtimes").json()["runtimes"]
        remote = next(item for item in runtimes if item["id"] == rt_id)
        assert remote["active_instance"] is not None
        assert remote["active_instance"]["status"] == "ready"
        assert remote["active_instance"]["endpoint"] == fake_openai.base_url
        assert REMOTE_SECRET not in json.dumps(runtimes)
        assert REMOTE_SECRET not in ctrl.get("/api/v1/settings").text

        gateway_app = create_gateway_app(test_config, shared_app=restarted_app)
        with TestClient(gateway_app) as gw:
            chat = gw.post(
                "/v1/chat/completions",
                headers={"Authorization": f"Bearer {api_key}"},
                json={
                    "model": "remote-fast",
                    "messages": [{"role": "user", "content": "after restart"}],
                },
            )
            assert chat.status_code == 200
            assert chat.json()["model"] == "remote-fast"
            assert fake_openai.requests[-1]["authorization"] == f"Bearer {REMOTE_SECRET}"
            assert fake_openai.requests[-1]["body"]["model"] == "Qwen/Qwen3-4B-Instruct"


def test_remote_runtime_blank_api_key_removes_stored_secret(
    test_config: ChassisConfig,
    tmp_path: Path,
    fake_openai: FakeOpenAIServer,
) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        model_id = _import_model(client, tmp_path)
        register = client.post(
            "/api/v1/runtimes/remote",
            json={
                "name": "Removable Key",
                "endpoint": fake_openai.base_url,
                "api_key": REMOTE_SECRET,
            },
        )
        assert register.status_code == 200
        rt_id = register.json()["runtime"]["id"]

        started = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"model_id": model_id, "remote_model_name": "remote-model"},
        )
        assert started.status_code == 200

        # Explicitly removing the key disconnects the active instance and stops sending auth.
        removed = client.post(
            "/api/v1/runtimes/remote",
            json={"name": "Removable Key", "endpoint": fake_openai.base_url, "api_key": ""},
        )
        assert removed.status_code == 200
        assert REMOTE_SECRET not in removed.text
        runtimes = client.get("/api/v1/runtimes").json()["runtimes"]
        remote = next(item for item in runtimes if item["id"] == rt_id)
        assert remote["active_instance"] is None
        assert remote["recent_instances"][0]["status"] == "stopped"

        rejected = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"model_id": model_id, "remote_model_name": "remote-model"},
        )
        assert rejected.status_code == 502
        assert rejected.json()["detail"] == "Remote endpoint rejected the API key."
        assert fake_openai.requests[-1]["method"] == "GET"
        assert fake_openai.requests[-1]["authorization"] is None


@pytest.mark.parametrize(
    "blocked_url",
    [
        "http://169.254.169.254/latest/meta-data",
        "http://169.254.170.2",
        "http://[fe80::1]:8080",
        "http://0.0.0.0:8080",
        "http://[::]:8080",
        "https://metadata.google.internal",
        "https://metadata.google.internal.",
        "http://metadata.azure.com",
        "http://224.0.0.1:8080",
    ],
)
def test_normalize_remote_endpoint_blocks_metadata_and_link_local(blocked_url: str) -> None:
    with pytest.raises(RemoteRuntimeError) as exc_info:
        normalize_remote_endpoint(blocked_url)
    assert exc_info.value.code == "invalid_endpoint"


def test_remote_runtime_connects_without_local_model(
    test_config: ChassisConfig,
    fake_openai: FakeOpenAIServer,
) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        # Register an earlier alphabetical remote runtime to confirm alias activation
        # targets the runtime associated with the model rather than first-alphabetical.
        other = client.post(
            "/api/v1/runtimes/remote",
            json={"name": "AAA Unrelated", "endpoint": "https://unreachable.invalid"},
        )
        assert other.status_code == 200

        register = client.post(
            "/api/v1/runtimes/remote",
            json={
                "name": "Cloud GPU API",
                "endpoint": fake_openai.base_url + "/v1",
                "api_key": REMOTE_SECRET,
            },
        )
        assert register.status_code == 200
        rt_id = register.json()["runtime"]["id"]

        # Starting without model_id auto-registers a remote_openai model entry.
        start = client.post(
            f"/api/v1/runtimes/{rt_id}/start",
            json={"remote_model_name": "Qwen/Qwen2.5-Coder-32B-Instruct"},
        )
        assert start.status_code == 200
        instance = start.json()["instance"]
        assert instance["status"] == "ready"
        model_id = instance["model_id"]

        models = client.get("/api/v1/models").json()["models"]
        assert len(models) == 1
        assert models[0]["id"] == model_id
        assert models[0]["provider"] == "remote_openai"
        assert models[0]["repository"] == "Cloud GPU API"
        assert models[0]["name"] == "Qwen/Qwen2.5-Coder-32B-Instruct"

        alias_res = client.post(
            "/api/v1/aliases",
            json={"alias": "cloud-coder", "model_id": model_id},
        )
        assert alias_res.status_code == 201
        alias_id = alias_res.json()["alias"]["id"]

        stop = client.post(f"/api/v1/runtimes/{rt_id}/stop", json={"instance_id": instance["id"]})
        assert stop.status_code == 200

        activated = client.post(f"/api/v1/aliases/{alias_id}/activate")
        assert activated.status_code == 200
        assert activated.json()["alias"]["ready"] is True
        assert activated.json()["alias"]["endpoint"] == fake_openai.base_url
