"""FastAPI application factory for the Chassis control plane."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy.orm import Session

from app import __version__
from app.api.deps import get_db
from app.api.v1.router import api_v1_router
from app.core.config import ChassisConfig, load_config
from app.core.logging import close_logging, configure_logging
from app.core.security import ensure_local_api_key
from app.gateway.base import GatewayMetricsBuffer
from app.models.database import create_db_engine, create_session_factory, run_migrations
from app.services.download_service import DownloadManager
from app.services.preset_service import import_models_ini
from app.services.runtime_service import RuntimeManager
from app.services.system_service import check_database_health

logger = logging.getLogger("chassis.app")


def create_app(config: ChassisConfig | None = None) -> FastAPI:
    """Create and configure the Chassis FastAPI application."""
    resolved_config = config or load_config()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        resolved_config.ensure_directories()
        configure_logging(resolved_config.app.log_level, resolved_config.logs_dir)
        run_migrations(resolved_config.database_path)

        engine = create_db_engine(resolved_config.database_path)
        session_factory = create_session_factory(engine)
        runtime_manager = RuntimeManager(resolved_config)
        download_manager = DownloadManager(resolved_config, session_factory)
        gateway_metrics = GatewayMetricsBuffer()
        with session_factory() as db:
            ensure_local_api_key(db, resolved_config)
            runtime_manager.reconcile_orphaned_db_instances(db)
            download_manager.reconcile_interrupted_jobs(db)
            runtime_manager.detect_runtimes(db)
            if resolved_config.runtimes.llama_cpp.presets_file:
                presets_path = resolved_config.resolve_path(
                    resolved_config.runtimes.llama_cpp.presets_file
                )
                if presets_path.is_file():
                    import_models_ini(db, presets_path)

        app.state.config = resolved_config
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.runtime_manager = runtime_manager
        app.state.download_manager = download_manager
        app.state.gateway_metrics = gateway_metrics
        app.state.gateway_active = getattr(app.state, "gateway_active", False)
        app.state.started_at = time.monotonic()

        logger.info(
            "Chassis control plane started on http://%s:%s (db=%s)",
            resolved_config.app.host,
            resolved_config.app.port,
            resolved_config.database_path,
        )
        try:
            yield
        finally:
            download_manager.shutdown()
            runtime_manager.shutdown()
            engine.dispose()
            logger.info("Chassis control plane stopped cleanly")
            close_logging()

    app = FastAPI(
        title="Chassis",
        description="Local-first LLM orchestrator and OpenAI-compatible gateway for coding agents.",
        version=__version__,
        lifespan=lifespan,
    )

    @app.get("/health", tags=["health"])
    def health() -> dict[str, str]:
        return {"status": "ok", "service": "chassis", "version": __version__}

    @app.get("/ready", tags=["health"])
    def ready(db: Annotated[Session, Depends(get_db)]) -> Any:
        db_ok, db_error = check_database_health(db)
        if not db_ok:
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "not_ready", "database": "error", "error": db_error},
            )
        return {"status": "ready", "database": "connected"}

    app.include_router(api_v1_router)

    dist_dir = resolved_config.frontend_dist_dir

    @app.get("/{full_path:path}", include_in_schema=False)
    def serve_dashboard(full_path: str) -> Any:
        if full_path.startswith("api/"):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")

        if not dist_dir.is_dir():
            return {
                "service": "chassis",
                "version": __version__,
                "status": "running",
                "dashboard": "not_built",
                "hint": "Run 'npm run build' in apps/frontend to serve the local WebUI.",
            }

        requested = (dist_dir / full_path).resolve() if full_path else (dist_dir / "index.html")
        try:
            requested.relative_to(dist_dir.resolve())
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found") from exc

        if requested.is_file():
            return FileResponse(requested)

        index_file = dist_dir / "index.html"
        if index_file.is_file():
            return FileResponse(index_file)

        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Dashboard not found")

    return app
