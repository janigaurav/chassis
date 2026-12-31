"""FastAPI dependency helpers for request handlers."""

from __future__ import annotations

from collections.abc import Generator
from typing import TYPE_CHECKING

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.config import ChassisConfig

if TYPE_CHECKING:
    from app.gateway.base import GatewayMetricsBuffer
    from app.services.download_service import DownloadManager
    from app.services.runtime_service import RuntimeManager


def get_config(request: Request) -> ChassisConfig:
    return request.app.state.config


def get_started_at(request: Request) -> float:
    return request.app.state.started_at


def get_runtime_manager(request: Request) -> RuntimeManager:
    return request.app.state.runtime_manager


def get_gateway_metrics(request: Request) -> GatewayMetricsBuffer:
    return request.app.state.gateway_metrics


def get_download_manager(request: Request) -> DownloadManager:
    return request.app.state.download_manager


def get_db(request: Request) -> Generator[Session, None, None]:
    session_factory = request.app.state.session_factory
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
