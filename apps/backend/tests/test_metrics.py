"""Tests for GatewayMetricsBuffer aggregation and /api/v1/system/metrics."""

from __future__ import annotations

import asyncio

from fastapi.testclient import TestClient

from app.core.config import ChassisConfig
from app.gateway.app import _next_line_or_disconnect
from app.gateway.base import GatewayMetricsBuffer, GatewayRequestRecord
from app.main import create_app


def test_metrics_buffer_summary_aggregates_accurately() -> None:
    buf = GatewayMetricsBuffer(maxlen=10)
    buf.record(
        GatewayRequestRecord(
            request_id="req_1",
            timestamp="2026-12-31T10:00:00Z",
            alias="colab-qwen",
            backend_type="remote_openai",
            status_code=200,
            duration_ms=1000.0,
            stream=True,
            ttft_ms=250.0,
            prompt_tokens=100,
            completion_tokens=50,
            tokens_per_second=50.0,
        )
    )
    buf.record(
        GatewayRequestRecord(
            request_id="req_2",
            timestamp="2026-12-31T10:01:00Z",
            alias="colab-qwen",
            backend_type="remote_openai",
            status_code=200,
            duration_ms=3000.0,
            stream=True,
            ttft_ms=550.0,
            prompt_tokens=200,
            completion_tokens=120,
            tokens_per_second=40.0,
        )
    )
    buf.record(
        GatewayRequestRecord(
            request_id="req_3",
            timestamp="2026-12-31T10:02:00Z",
            alias="local-fast",
            backend_type="llama.cpp",
            status_code=503,
            duration_ms=100.0,
            stream=False,
            error_code="runtime_unavailable",
        )
    )
    buf.record(
        GatewayRequestRecord(
            request_id="req_4",
            timestamp="2026-12-31T10:03:00Z",
            alias="colab-qwen",
            backend_type="remote_openai",
            status_code=499,
            duration_ms=5000.0,
            stream=True,
            error_code="client_disconnected",
        )
    )

    summary = buf.summary()
    assert summary["total_requests"] == 4
    assert summary["success_count"] == 2
    assert summary["error_count"] == 1
    assert summary["cancelled_count"] == 1
    # 1 error out of 3 non-cancelled requests = 33.33%
    assert summary["error_rate_percent"] == 33.33
    assert summary["avg_duration_ms"] == 2000.0
    assert summary["p95_duration_ms"] == 3000.0
    assert summary["avg_ttft_ms"] == 400.0
    assert summary["avg_tokens_per_second"] == 45.0
    assert summary["total_prompt_tokens"] == 300
    assert summary["total_completion_tokens"] == 170
    assert summary["by_alias"][0]["alias"] == "colab-qwen"
    assert summary["by_alias"][0]["requests"] == 3
    assert summary["by_backend"][0]["backend_type"] == "remote_openai"


def test_system_metrics_endpoint_returns_aggregates_and_host(test_config: ChassisConfig) -> None:
    app = create_app(test_config)
    with TestClient(app) as client:
        app.state.gateway_metrics.record(
            GatewayRequestRecord(
                request_id="req_api_1",
                timestamp="2026-12-31T12:00:00Z",
                alias="coding-fast",
                backend_type="llama.cpp",
                status_code=200,
                duration_ms=800.0,
                stream=True,
                ttft_ms=120.0,
                prompt_tokens=40,
                completion_tokens=32,
                tokens_per_second=64.0,
            )
        )
        res = client.get("/api/v1/system/metrics?limit=10")
        assert res.status_code == 200
        body = res.json()
        assert body["summary"]["total_requests"] == 1
        assert body["summary"]["avg_ttft_ms"] == 120.0
        assert body["summary"]["avg_tokens_per_second"] == 64.0
        assert body["summary"]["total_completion_tokens"] == 32
        assert body["requests"][0]["request_id"] == "req_api_1"
        assert body["host"]["memory_total_bytes"] > 0
        assert body["privacy"] == {"prompts_stored": False, "local_only": True}


def test_active_requests_counter_never_goes_negative() -> None:
    buf = GatewayMetricsBuffer()
    assert buf.summary()["active_requests"] == 0
    buf.begin_request()
    buf.begin_request()
    assert buf.summary()["active_requests"] == 2
    buf.end_request()
    assert buf.active_requests == 1
    buf.end_request()
    buf.end_request()
    assert buf.active_requests == 0


def test_next_line_or_disconnect_cancels_stalled_stream() -> None:
    class _FakeRequest:
        def __init__(self) -> None:
            self.calls = 0

        async def is_disconnected(self) -> bool:
            self.calls += 1
            return self.calls >= 3

    async def _stalled_lines():
        await asyncio.sleep(30.0)
        yield "data: never\n"

    async def _run() -> tuple[str | None, bool, bool]:
        return await _next_line_or_disconnect(_stalled_lines(), _FakeRequest())

    line, eof, disconnected = asyncio.run(_run())
    assert line is None
    assert eof is False
    assert disconnected is True
