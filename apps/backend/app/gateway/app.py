"""OpenAI-compatible inference gateway FastAPI application."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from typing import Annotated, Any
from uuid import uuid4

import anyio
import httpx
from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from app import __version__
from app.api.deps import get_db
from app.core.config import ChassisConfig, load_config
from app.core.security import ensure_local_api_key, verify_bearer_token
from app.gateway.base import GatewayMetricsBuffer, GatewayRequestRecord, InferenceGateway
from app.gateway.sanitizer import GatewayRequestError, sanitize_chat_completion_payload
from app.models.database import create_db_engine, create_session_factory, run_migrations
from app.services.routing_service import (
    AliasResolutionError,
    auto_activate_alias_if_possible,
    list_aliases,
    resolve_alias_target,
    resolve_fallback_target,
)
from app.services.runtime_service import RuntimeManager
from app.services.system_service import check_database_health

logger = logging.getLogger("chassis.gateway")


async def _wait_for_disconnect(request: Request, interval_s: float = 0.25) -> None:
    while not await request.is_disconnected():
        await asyncio.sleep(interval_s)


async def _next_line_or_disconnect(
    line_iter: AsyncIterator[str],
    request: Request,
) -> tuple[str | None, bool, bool]:
    """Return (line, eof, disconnected) without blocking indefinitely on stalled streams."""
    if await request.is_disconnected():
        return None, False, True

    line_task = asyncio.create_task(line_iter.__anext__())
    disc_task = asyncio.create_task(_wait_for_disconnect(request))
    try:
        done, pending = await asyncio.wait(
            {line_task, disc_task},
            return_when=asyncio.FIRST_COMPLETED,
        )
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)

        if disc_task in done and line_task not in done:
            return None, False, True

        try:
            return line_task.result(), False, False
        except StopAsyncIteration:
            return None, True, False
    except asyncio.CancelledError:
        for task in (line_task, disc_task):
            task.cancel()
        await asyncio.gather(line_task, disc_task, return_exceptions=True)
        raise


class LocalHttpGateway(InferenceGateway):
    """Default local HTTP/SSE OpenAI-compatible gateway implementation."""

    def __init__(self, metrics: GatewayMetricsBuffer) -> None:
        self.metrics = metrics

    def get_recent_requests(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.metrics.recent(limit=limit)


def _error_response(
    status_code: int,
    message: str,
    code: str,
    request_id: str,
    error_type: str = "invalid_request_error",
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "message": message,
                "type": error_type,
                "code": code,
                "request_id": request_id,
            }
        },
    )


def _translate_upstream_error(
    status_code: int,
    raw_body: bytes,
    request_id: str,
) -> JSONResponse:
    detail = f"Backend returned HTTP {status_code}"
    code = "backend_error"
    error_type = "api_error"
    try:
        parsed = json.loads(raw_body.decode("utf-8", errors="replace"))
        err_obj = parsed.get("error") if isinstance(parsed, dict) else None
        if isinstance(err_obj, dict) and isinstance(err_obj.get("message"), str):
            detail = err_obj["message"]
        elif isinstance(parsed, dict) and isinstance(parsed.get("detail"), str):
            detail = parsed["detail"]
    except (ValueError, TypeError):
        pass

    lower = detail.lower()
    if "context" in lower and ("exceed" in lower or "length" in lower or "size" in lower):
        code = "context_length_exceeded"
        error_type = "invalid_request_error"
    elif status_code == 400:
        code = "invalid_request"
        error_type = "invalid_request_error"
    elif status_code in (401, 403):
        code = "backend_auth_error"
        error_type = "api_error"
    elif status_code == 503:
        code = "runtime_unavailable"

    return _error_response(status_code, detail, code, request_id, error_type=error_type)


def create_gateway_app(
    config: ChassisConfig | None = None,
    shared_app: FastAPI | None = None,
) -> FastAPI:
    """Create the OpenAI-compatible gateway FastAPI app (:4000/v1)."""
    resolved_config = config or (shared_app.state.config if shared_app else load_config())

    @asynccontextmanager
    async def lifespan(gw_app: FastAPI) -> AsyncIterator[None]:
        if shared_app is not None and hasattr(shared_app.state, "session_factory"):
            gw_app.state.config = shared_app.state.config
            gw_app.state.session_factory = shared_app.state.session_factory
            gw_app.state.runtime_manager = shared_app.state.runtime_manager
            gw_app.state.gateway_metrics = shared_app.state.gateway_metrics
            gw_app.state.owns_engine = False
            yield
            return

        resolved_config.ensure_directories()
        run_migrations(resolved_config.database_path)
        engine = create_db_engine(resolved_config.database_path)
        session_factory = create_session_factory(engine)
        runtime_manager = RuntimeManager(resolved_config)
        with session_factory() as db:
            ensure_local_api_key(db, resolved_config)
            runtime_manager.reconcile_orphaned_db_instances(db)
            runtime_manager.detect_runtimes(db)

        gw_app.state.config = resolved_config
        gw_app.state.engine = engine
        gw_app.state.session_factory = session_factory
        gw_app.state.runtime_manager = runtime_manager
        gw_app.state.gateway_metrics = GatewayMetricsBuffer()
        gw_app.state.owns_engine = True
        try:
            yield
        finally:
            runtime_manager.shutdown()
            engine.dispose()

    gw = FastAPI(
        title="Chassis Gateway",
        description="OpenAI-compatible local inference gateway",
        version=__version__,
        lifespan=lifespan,
    )

    def authenticate(
        request: Request,
        db: Session,
        request_id: str | None = None,
    ) -> JSONResponse | None:
        cfg: ChassisConfig = request.app.state.config
        if not cfg.gateway.api_key_required:
            return None

        resolved_req_id = request_id or f"req_{uuid4().hex[:12]}"
        auth_header = request.headers.get("authorization", "")
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            return _error_response(
                401,
                "Missing or malformed Bearer API key.",
                "invalid_api_key",
                resolved_req_id,
                error_type="authentication_error",
            )
        if not verify_bearer_token(db, token.strip()):
            return _error_response(
                401,
                "Invalid local API key.",
                "invalid_api_key",
                resolved_req_id,
                error_type="authentication_error",
            )
        return None

    @gw.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "chassis-gateway", "version": __version__}

    @gw.get("/ready")
    def ready(db: Annotated[Session, Depends(get_db)]) -> Any:
        db_ok, db_error = check_database_health(db)
        if not db_ok:
            return JSONResponse(
                status_code=503,
                content={"status": "not_ready", "database": "error", "error": db_error},
            )
        return {"status": "ready", "database": "connected"}

    @gw.get("/v1/health")
    def v1_health(request: Request, db: Annotated[Session, Depends(get_db)]) -> dict[str, Any]:
        manager: RuntimeManager = request.app.state.runtime_manager
        aliases = list_aliases(db, manager)
        ready_count = sum(1 for item in aliases if item["enabled"] and item["ready"])
        return {
            "status": "ok",
            "service": "chassis-gateway",
            "aliases_configured": len(aliases),
            "aliases_ready": ready_count,
        }

    @gw.get("/v1/models")
    def list_models(request: Request, db: Annotated[Session, Depends(get_db)]) -> Any:
        auth_err = authenticate(request, db)
        if auth_err is not None:
            return auth_err

        manager: RuntimeManager = request.app.state.runtime_manager
        aliases = [item for item in list_aliases(db, manager) if item["enabled"]]
        now_ts = int(time.time())
        data = [
            {
                "id": item["alias"],
                "object": "model",
                "created": now_ts,
                "owned_by": "chassis",
                "chassis": {
                    "model_name": item["model_name"],
                    "runtime_type": item["runtime_type"],
                    "status": item["runtime_status"],
                    "ready": item["ready"],
                },
            }
            for item in aliases
        ]
        return {"object": "list", "data": data}

    @gw.post("/v1/chat/completions")
    async def chat_completions(
        request: Request,
        db: Annotated[Session, Depends(get_db)],
    ) -> Any:
        request_id = f"req_{uuid4().hex[:12]}"
        started_mono = time.monotonic()

        auth_err = authenticate(request, db, request_id=request_id)
        if auth_err is not None:
            return auth_err

        try:
            payload = await request.json()
        except (ValueError, TypeError):
            return _error_response(400, "Invalid JSON request body.", "invalid_json", request_id)

        requested_alias = payload.get("model") if isinstance(payload, dict) else None
        raw_stream = payload.get("stream", False) if isinstance(payload, dict) else False
        if raw_stream is not None and not isinstance(raw_stream, bool):
            return _error_response(
                400,
                "Field 'stream' must be a boolean.",
                "invalid_request",
                request_id,
            )
        is_stream = bool(raw_stream)

        manager: RuntimeManager = request.app.state.runtime_manager
        metrics: GatewayMetricsBuffer = request.app.state.gateway_metrics

        def _extract_usage_and_tps(
            obj: dict[str, Any],
            elapsed_ms: float,
            gen_elapsed_s: float | None = None,
        ) -> tuple[int | None, int | None, float | None]:
            usage = obj.get("usage")
            p_toks: int | None = None
            c_toks: int | None = None
            if isinstance(usage, dict):
                raw_p = usage.get("prompt_tokens")
                raw_c = usage.get("completion_tokens")
                if isinstance(raw_p, int) and not isinstance(raw_p, bool):
                    p_toks = raw_p
                if isinstance(raw_c, int) and not isinstance(raw_c, bool):
                    c_toks = raw_c

            tps: float | None = None
            timings = obj.get("timings")
            if isinstance(timings, dict):
                raw_tps = timings.get("predicted_per_second")
                if isinstance(raw_tps, (int, float)) and not isinstance(raw_tps, bool):
                    if raw_tps > 0:
                        tps = round(float(raw_tps), 2)
            if tps is None and c_toks and c_toks > 0:
                if gen_elapsed_s is not None:
                    if gen_elapsed_s > 0.05:
                        tps = round(c_toks / gen_elapsed_s, 2)
                elif elapsed_ms > 0:
                    tps = round(c_toks / (elapsed_ms / 1000.0), 2)
            return p_toks, c_toks, tps

        def record_metric(
            status_code: int,
            backend_type: str,
            error_code: str | None = None,
            ttft_ms: float | None = None,
            prompt_tokens: int | None = None,
            completion_tokens: int | None = None,
            tokens_per_second: float | None = None,
        ) -> None:
            elapsed_ms = round((time.monotonic() - started_mono) * 1000, 2)
            metrics.record(
                GatewayRequestRecord(
                    request_id=request_id,
                    timestamp=datetime.now(UTC).isoformat(),
                    alias=str(requested_alias or ""),
                    backend_type=backend_type,
                    status_code=status_code,
                    duration_ms=elapsed_ms,
                    stream=is_stream,
                    error_code=error_code,
                    ttft_ms=round(ttft_ms, 2) if ttft_ms is not None else None,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    tokens_per_second=tokens_per_second,
                )
            )

        if not isinstance(requested_alias, str) or not requested_alias.strip():
            record_metric(400, "none", "invalid_request")
            return _error_response(
                400,
                "Field 'model' is required and must be a non-empty string.",
                "invalid_request",
                request_id,
            )

        target_backend = "none"
        fallback_used: str | None = None
        try:
            target = resolve_alias_target(db, manager, requested_alias.strip())
            target_backend = target.backend_type
            sanitized, _notes = sanitize_chat_completion_payload(
                payload,
                backend_type=target.backend_type,
                target_model_name=target.model_name,
            )
        except AliasResolutionError as exc:
            if exc.status_code == 503:
                resolved_target: Any = None
                if resolved_config.gateway.auto_activate_alias:
                    def _auto_activate_sync() -> Any:
                        with request.app.state.session_factory() as act_db:
                            return auto_activate_alias_if_possible(
                                act_db,
                                manager,
                                requested_alias.strip(),
                            )

                    try:
                        resolved_target = await asyncio.to_thread(_auto_activate_sync)
                    except AliasResolutionError:
                        resolved_target = None

                if resolved_target is not None:
                    target = resolved_target
                    target_backend = target.backend_type
                    try:
                        sanitized, _notes = sanitize_chat_completion_payload(
                            payload,
                            backend_type=target.backend_type,
                            target_model_name=target.model_name,
                        )
                    except GatewayRequestError as g_exc:
                        record_metric(g_exc.status_code, target_backend, g_exc.code)
                        return _error_response(
                            g_exc.status_code, g_exc.message, g_exc.code, request_id
                        )
                else:
                    fb_target = resolve_fallback_target(db, manager, requested_alias.strip())
                    if fb_target is not None:
                        target = fb_target
                        target_backend = target.backend_type
                        fallback_used = target.alias
                        try:
                            sanitized, _notes = sanitize_chat_completion_payload(
                                payload,
                                backend_type=target.backend_type,
                                target_model_name=target.model_name,
                            )
                        except GatewayRequestError as g_exc:
                            record_metric(g_exc.status_code, target_backend, g_exc.code)
                            return _error_response(
                                g_exc.status_code, g_exc.message, g_exc.code, request_id
                            )
                    else:
                        record_metric(exc.status_code, target_backend, exc.code)
                        return _error_response(
                            exc.status_code, exc.message, exc.code, request_id, "api_error"
                        )
            else:
                record_metric(exc.status_code, target_backend, exc.code)
                err_type = "invalid_request_error" if exc.status_code == 404 else "api_error"
                return _error_response(exc.status_code, exc.message, exc.code, request_id, err_type)
        except GatewayRequestError as exc:
            record_metric(exc.status_code, target_backend, exc.code)
            return _error_response(exc.status_code, exc.message, exc.code, request_id)

        upstream_url = f"{target.endpoint}/v1/chat/completions"
        upstream_headers = (
            {"Authorization": f"Bearer {target.api_key}"} if target.api_key else None
        )

        def _response_headers() -> dict[str, str]:
            hdrs = {"X-Request-ID": request_id}
            if fallback_used:
                hdrs["X-Chassis-Fallback"] = fallback_used
            return hdrs

        def _try_switch_to_fallback() -> bool:
            nonlocal target, sanitized, upstream_url, upstream_headers, fallback_used
            if fallback_used is not None:
                return False
            fb_target = resolve_fallback_target(db, manager, requested_alias.strip())
            if fb_target is None:
                return False
            try:
                fb_sanitized, _ = sanitize_chat_completion_payload(
                    payload,
                    backend_type=fb_target.backend_type,
                    target_model_name=fb_target.model_name,
                )
            except GatewayRequestError:
                return False
            logger.warning(
                "Pre-stream fallback (%s): %s -> %s",
                request_id,
                target.alias,
                fb_target.alias,
            )
            target = fb_target
            sanitized = fb_sanitized
            upstream_url = f"{target.endpoint}/v1/chat/completions"
            upstream_headers = (
                {"Authorization": f"Bearer {target.api_key}"} if target.api_key else None
            )
            fallback_used = target.alias
            return True

        if not is_stream:
            metrics.begin_request()
            try:
                upstream_res = None
                while True:
                    try:
                        async with httpx.AsyncClient(timeout=120.0) as client:
                            upstream_res = await client.post(
                                upstream_url,
                                json=sanitized,
                                headers=upstream_headers,
                            )
                        break
                    except httpx.TimeoutException:
                        if _try_switch_to_fallback():
                            continue
                        record_metric(504, target.backend_type, "backend_timeout")
                        return _error_response(
                            504,
                            "Inference backend timed out.",
                            "backend_timeout",
                            request_id,
                            error_type="api_error",
                        )
                    except httpx.RequestError:
                        if _try_switch_to_fallback():
                            continue
                        record_metric(503, target.backend_type, "runtime_unavailable")
                        return _error_response(
                            503,
                            "Inference backend is unreachable.",
                            "runtime_unavailable",
                            request_id,
                            error_type="api_error",
                        )

                if upstream_res.status_code >= 400:
                    record_metric(upstream_res.status_code, target.backend_type, "backend_error")
                    err_resp = _translate_upstream_error(
                        upstream_res.status_code,
                        upstream_res.content,
                        request_id,
                    )
                    for k, v in _response_headers().items():
                        err_resp.headers[k] = v
                    return err_resp

                try:
                    body = upstream_res.json()
                except ValueError:
                    record_metric(502, target.backend_type, "invalid_backend_response")
                    return _error_response(
                        502,
                        "Inference backend returned invalid JSON.",
                        "invalid_backend_response",
                        request_id,
                        error_type="api_error",
                    )

                p_toks: int | None = None
                c_toks: int | None = None
                tps: float | None = None
                if isinstance(body, dict):
                    body["model"] = requested_alias.strip()
                    elapsed_ms_now = (time.monotonic() - started_mono) * 1000
                    p_toks, c_toks, tps = _extract_usage_and_tps(body, elapsed_ms_now)
                record_metric(
                    200,
                    target.backend_type,
                    prompt_tokens=p_toks,
                    completion_tokens=c_toks,
                    tokens_per_second=tps,
                )
                return JSONResponse(status_code=200, content=body, headers=_response_headers())
            finally:
                metrics.end_request()

        metrics.begin_request()
        upstream_cm: Any = None
        upstream_stream: Any = None
        client: httpx.AsyncClient | None = None
        handoff_to_stream = False
        try:
            while True:
                client = httpx.AsyncClient(timeout=httpx.Timeout(180.0, connect=10.0))
                try:
                    upstream_cm = client.stream(
                        "POST",
                        upstream_url,
                        json=sanitized,
                        headers=upstream_headers,
                    )
                    upstream_stream = await upstream_cm.__aenter__()
                    break
                except httpx.TimeoutException:
                    await client.aclose()
                    client = None
                    if _try_switch_to_fallback():
                        continue
                    record_metric(504, target.backend_type, "backend_timeout")
                    return _error_response(
                        504,
                        "Inference backend timed out before streaming.",
                        "backend_timeout",
                        request_id,
                        error_type="api_error",
                    )
                except (httpx.RequestError, httpx.InvalidURL):
                    await client.aclose()
                    client = None
                    if _try_switch_to_fallback():
                        continue
                    record_metric(503, target.backend_type, "runtime_unavailable")
                    return _error_response(
                        503,
                        "Inference backend is unreachable.",
                        "runtime_unavailable",
                        request_id,
                        error_type="api_error",
                    )

            if upstream_stream.status_code >= 400:
                try:
                    raw_err = await upstream_stream.aread()
                    status_code = upstream_stream.status_code
                finally:
                    with anyio.CancelScope(shield=True):
                        try:
                            await upstream_cm.__aexit__(None, None, None)
                        finally:
                            await client.aclose()
                    client = None
                    upstream_cm = None
                record_metric(status_code, target.backend_type, "backend_error")
                err_resp = _translate_upstream_error(status_code, raw_err, request_id)
                for k, v in _response_headers().items():
                    err_resp.headers[k] = v
                return err_resp

            handoff_to_stream = True
        finally:
            if not handoff_to_stream:
                with anyio.CancelScope(shield=True):
                    try:
                        if upstream_cm is not None and upstream_stream is not None:
                            await upstream_cm.__aexit__(None, None, None)
                    finally:
                        if client is not None:
                            await client.aclose()
                metrics.end_request()

        assert upstream_cm is not None
        assert upstream_stream is not None
        assert client is not None

        async def sse_generator() -> AsyncIterator[bytes]:
            stream_err: str | None = None
            disconnected = False
            first_token_mono: float | None = None
            ttft_ms: float | None = None
            stream_prompt_tokens: int | None = None
            stream_completion_tokens: int | None = None
            stream_tps: float | None = None
            line_iter = upstream_stream.aiter_lines()
            try:
                while True:
                    line, eof, client_gone = await _next_line_or_disconnect(line_iter, request)
                    if client_gone:
                        disconnected = True
                        stream_err = "client_disconnected"
                        break
                    if eof or line is None:
                        break
                    if not line:
                        continue
                    if not line.startswith("data:"):
                        continue
                    data_str = line[5:].strip()
                    if data_str == "[DONE]":
                        yield b"data: [DONE]\n\n"
                        break
                    try:
                        chunk = json.loads(data_str)
                        if isinstance(chunk, dict):
                            if first_token_mono is None:
                                choices = chunk.get("choices") or []
                                if choices and isinstance(choices[0], dict):
                                    delta = choices[0].get("delta") or {}
                                    if isinstance(delta, dict) and (
                                        delta.get("content")
                                        or delta.get("reasoning_content")
                                        or delta.get("tool_calls")
                                    ):
                                        first_token_mono = time.monotonic()
                                        ttft_ms = (first_token_mono - started_mono) * 1000
                            elapsed_ms_now = (time.monotonic() - started_mono) * 1000
                            gen_s = (
                                (time.monotonic() - first_token_mono)
                                if first_token_mono is not None
                                else None
                            )
                            p_t, c_t, tps = _extract_usage_and_tps(chunk, elapsed_ms_now, gen_s)
                            if p_t is not None:
                                stream_prompt_tokens = p_t
                            if c_t is not None:
                                stream_completion_tokens = c_t
                            if tps is not None:
                                stream_tps = tps

                            chunk["model"] = requested_alias.strip()
                            encoded = json.dumps(chunk, separators=(",", ":"))
                            yield f"data: {encoded}\n\n".encode()
                        else:
                            yield f"data: {data_str}\n\n".encode()
                    except ValueError:
                        yield f"data: {data_str}\n\n".encode()
            except httpx.HTTPError as exc:
                stream_err = "backend_stream_error"
                logger.warning("Gateway stream interrupted (%s): %s", request_id, exc)
                err_payload = json.dumps(
                    {
                        "error": {
                            "message": "Inference stream interrupted.",
                            "type": "api_error",
                            "code": "backend_stream_error",
                            "request_id": request_id,
                        }
                    }
                )
                yield f"data: {err_payload}\n\n".encode()
                yield b"data: [DONE]\n\n"
            finally:
                with anyio.CancelScope(shield=True):
                    try:
                        await upstream_cm.__aexit__(None, None, None)
                    finally:
                        await client.aclose()
                metrics.end_request()
                status_recorded = 499 if disconnected else (200 if stream_err is None else 502)
                record_metric(
                    status_recorded,
                    target.backend_type,
                    stream_err,
                    ttft_ms=ttft_ms,
                    prompt_tokens=stream_prompt_tokens,
                    completion_tokens=stream_completion_tokens,
                    tokens_per_second=stream_tps,
                )

        return StreamingResponse(
            sse_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                **_response_headers(),
            },
        )

    return gw
