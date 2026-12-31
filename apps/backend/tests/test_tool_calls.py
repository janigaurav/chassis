"""Contract and gateway tests for OpenAI/MCP-style tool calling."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.gateway.app import create_gateway_app
from app.gateway.sanitizer import sanitize_chat_completion_payload
from app.main import create_app
from app.models.alias import ModelAlias
from app.models.model import Model
from app.models.runtime import Runtime, RuntimeInstance
from app.runtimes.base import RuntimeInstanceHandle, RuntimeState

MCP_TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "mcp_fs_edit",
        "description": "Apply targeted replacements to a local file.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "mode": {"type": "string", "enum": ["replace", "append"]},
                "edits": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "target": {"type": "string"},
                            "replacement": {"type": "string"},
                        },
                        "required": ["target", "replacement"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["path", "edits"],
            "additionalProperties": False,
        },
    },
}


class FakeToolCallServer:
    """Mock OpenAI server that echoes tool-call and multi-turn tool responses."""

    def __init__(self) -> None:
        self.seen_bodies: list[dict[str, Any]] = []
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
                length = int(self.headers.get("Content-Length", "0"))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                owner.seen_bodies.append(body)

                if body.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    chunks = [
                        {
                            "id": "chatcmpl-stream-tool",
                            "object": "chat.completion.chunk",
                            "model": body["model"],
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": {
                                        "role": "assistant",
                                        "tool_calls": [
                                            {
                                                "index": 0,
                                                "id": "call_mcp_1",
                                                "type": "function",
                                                "function": {
                                                    "name": "mcp_fs_edit",
                                                    "arguments": '{"path":"a.py",',
                                                },
                                            }
                                        ],
                                    },
                                    "finish_reason": None,
                                }
                            ],
                        },
                        {
                            "id": "chatcmpl-stream-tool",
                            "object": "chat.completion.chunk",
                            "model": body["model"],
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": {
                                        "tool_calls": [
                                            {
                                                "index": 0,
                                                "function": {
                                                    "arguments": '"edits":[]}',
                                                },
                                            }
                                        ]
                                    },
                                    "finish_reason": "tool_calls",
                                }
                            ],
                            "usage": {"prompt_tokens": 120, "completion_tokens": 28},
                        },
                    ]
                    for chunk in chunks:
                        self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                    return

                has_tool_result = any(m.get("role") == "tool" for m in body.get("messages", []))
                if has_tool_result:
                    payload = {
                        "id": "chatcmpl-final",
                        "object": "chat.completion",
                        "model": body["model"],
                        "choices": [
                            {
                                "index": 0,
                                "message": {"role": "assistant", "content": "MCP edit complete."},
                                "finish_reason": "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 140, "completion_tokens": 10},
                    }
                else:
                    payload = {
                        "id": "chatcmpl-tool",
                        "object": "chat.completion",
                        "model": body["model"],
                        "choices": [
                            {
                                "index": 0,
                                "message": {
                                    "role": "assistant",
                                    "content": None,
                                    "tool_calls": [
                                        {
                                            "id": "call_mcp_1",
                                            "type": "function",
                                            "function": {
                                                "name": "mcp_fs_edit",
                                                "arguments": json.dumps(
                                                    {"path": "a.py", "edits": []}
                                                ),
                                            },
                                        }
                                    ],
                                },
                                "finish_reason": "tool_calls",
                            }
                        ],
                        "usage": {"prompt_tokens": 110, "completion_tokens": 25},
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

    def __enter__(self) -> FakeToolCallServer:
        self._thread.start()
        return self

    def __exit__(self, *args: object) -> None:
        self._server.shutdown()
        self._server.server_close()


def test_sanitizer_preserves_mcp_tools_and_strips_parallel_tool_calls() -> None:
    payload = {
        "model": "coding-fast",
        "messages": [
            {"role": "user", "content": "Edit a.py"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "mcp_fs_edit", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "tool_call_id": "call_1", "content": '{"ok": true}'},
        ],
        "tools": [MCP_TOOL_SCHEMA],
        "tool_choice": "auto",
        "parallel_tool_calls": True,
        "stream": False,
    }
    cleaned, notes = sanitize_chat_completion_payload(
        payload,
        backend_type="llama.cpp",
        target_model_name="Qwen3-4B",
    )
    assert cleaned["model"] == "Qwen3-4B"
    assert cleaned["tools"] == [MCP_TOOL_SCHEMA]
    assert cleaned["tool_choice"] == "auto"
    assert "parallel_tool_calls" not in cleaned
    assert "strip:parallel_tool_calls" in notes
    assert cleaned["messages"][2]["role"] == "tool"
    assert cleaned["messages"][2]["tool_call_id"] == "call_1"


def test_gateway_tool_call_roundtrip_and_sse_ttft(test_config: ChassisConfig) -> None:
    from datetime import UTC, datetime

    with FakeToolCallServer() as fake:
        control_app = create_app(test_config)
        gateway_app = create_gateway_app(test_config, shared_app=control_app)
        with TestClient(control_app) as ctrl, TestClient(gateway_app) as gw:
            from sqlalchemy import select

            with control_app.state.session_factory() as db:
                model = Model(
                    id="m-tool",
                    name="Qwen3.5-4B",
                    provider="local_filesystem",
                    filename="Qwen3.5-4B.gguf",
                    local_path="C:/Models/Qwen3.5-4B.gguf",
                    format="GGUF",
                    download_status="completed",
                )
                rt = db.execute(select(Runtime).where(Runtime.type == "llama.cpp")).scalar_one()
                inst = RuntimeInstance(
                    id="inst-tool",
                    runtime_id=rt.id,
                    model_id=model.id,
                    pid=9999,
                    port=fake.port,
                    status=RuntimeState.READY.value,
                    config_json={},
                    started_at=datetime.now(UTC),
                )
                alias = ModelAlias(
                    id="alias-tool",
                    alias="mcp-coder",
                    model_id=model.id,
                    runtime_instance_id=inst.id,
                    enabled=True,
                    priority=100,
                )
                db.add(model)
                db.flush()
                db.add(inst)
                db.flush()
                db.add(alias)
                db.commit()

            handle = RuntimeInstanceHandle(
                instance_id="inst-tool",
                runtime_id=rt.id,
                model_id="m-tool",
                pid=9999,
                port=fake.port,
                host="127.0.0.1",
                endpoint=fake.endpoint,
                log_path=test_config.logs_dir / "tool.log",
                command_args=[],
                state=RuntimeState.READY,
                started_at=datetime.now(UTC),
            )
            control_app.state.runtime_manager.llama_cpp._handles["inst-tool"] = handle

            key = ctrl.get("/api/v1/settings/api-key?reveal=true").json()["api_key"]
            headers = {"Authorization": f"Bearer {key}"}

            # 1. Non-streaming tool call + nested MCP schema preserved
            res1 = gw.post(
                "/v1/chat/completions",
                headers=headers,
                json={
                    "model": "mcp-coder",
                    "messages": [{"role": "user", "content": "Edit a.py"}],
                    "tools": [MCP_TOOL_SCHEMA],
                    "tool_choice": "auto",
                    "parallel_tool_calls": True,
                },
            )
            assert res1.status_code == 200
            body1 = res1.json()
            assert body1["model"] == "mcp-coder"
            assert body1["choices"][0]["finish_reason"] == "tool_calls"
            assert body1["choices"][0]["message"]["tool_calls"][0]["id"] == "call_mcp_1"
            assert fake.seen_bodies[0]["tools"] == [MCP_TOOL_SCHEMA]
            assert "parallel_tool_calls" not in fake.seen_bodies[0]

            # 2. Multi-turn tool result follow-up
            res2 = gw.post(
                "/v1/chat/completions",
                headers=headers,
                json={
                    "model": "mcp-coder",
                    "messages": [
                        {"role": "user", "content": "Edit a.py"},
                        body1["choices"][0]["message"],
                        {"role": "tool", "tool_call_id": "call_mcp_1", "content": '{"ok": true}'},
                    ],
                    "tools": [MCP_TOOL_SCHEMA],
                },
            )
            assert res2.status_code == 200
            assert res2.json()["choices"][0]["message"]["content"] == "MCP edit complete."

            # 3. SSE streaming tool call chunks rewrite alias & record TTFT
            with gw.stream(
                "POST",
                "/v1/chat/completions",
                headers=headers,
                json={
                    "model": "mcp-coder",
                    "messages": [{"role": "user", "content": "Edit a.py"}],
                    "tools": [MCP_TOOL_SCHEMA],
                    "stream": True,
                },
            ) as stream_res:
                assert stream_res.status_code == 200
                lines = [ln for ln in stream_res.iter_lines() if ln.startswith("data:")]
            assert lines[-1] == "data: [DONE]"
            first_chunk = json.loads(lines[0][5:].strip())
            assert first_chunk["model"] == "mcp-coder"
            assert first_chunk["choices"][0]["delta"]["tool_calls"][0]["function"]["name"] == (
                "mcp_fs_edit"
            )

            # Verify metrics captured TTFT and tokens for the streamed tool call
            metrics = ctrl.get("/api/v1/system/metrics?limit=5").json()
            assert metrics["requests"][0]["stream"] is True
            assert metrics["requests"][0]["ttft_ms"] is not None
            assert metrics["requests"][0]["completion_tokens"] == 28
            assert metrics["summary"]["active_requests"] == 0
