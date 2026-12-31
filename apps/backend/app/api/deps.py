"""FastAPI dependency helpers for request handlers."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Request
from sqlalchemy.orm import Session

from app.core.config import ChassisConfig


def get_config(request: Request) -> ChassisConfig:
    return request.app.state.config


def get_started_at(request: Request) -> float:
    return request.app.state.started_at


def get_db(request: Request) -> Generator[Session, None, None]:
    session_factory = request.app.state.session_factory
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
