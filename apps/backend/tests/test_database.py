"""Integration tests for SQLite schema, Alembic migrations, and persistence."""

from __future__ import annotations

import sqlite3

from sqlalchemy import inspect

from app.core.config import ChassisConfig
from app.models.database import create_db_engine, create_session_factory, run_migrations
from app.services.system_service import get_persisted_settings, upsert_persisted_settings


def test_migrations_create_expected_tables(test_config: ChassisConfig) -> None:
    run_migrations(test_config.database_path)
    engine = create_db_engine(test_config.database_path)
    try:
        tables = set(inspect(engine).get_table_names())
        expected = {
            "alembic_version",
            "models",
            "runtimes",
            "runtime_instances",
            "model_aliases",
            "settings",
            "download_jobs",
        }
        assert expected.issubset(tables)
    finally:
        engine.dispose()


def test_settings_survive_new_engine_restart(test_config: ChassisConfig) -> None:
    run_migrations(test_config.database_path)

    engine1 = create_db_engine(test_config.database_path)
    try:
        with create_session_factory(engine1)() as session:
            upsert_persisted_settings(
                session,
                {
                    "defaults.context_length": 16384,
                    "defaults.runtime": "ollama",
                },
            )
    finally:
        engine1.dispose()

    engine2 = create_db_engine(test_config.database_path)
    try:
        with create_session_factory(engine2)() as session:
            saved = get_persisted_settings(session)
            assert saved["defaults.context_length"] == 16384
            assert saved["defaults.runtime"] == "ollama"
    finally:
        engine2.dispose()


def test_foreign_keys_enabled_on_sqlite(test_config: ChassisConfig) -> None:
    run_migrations(test_config.database_path)
    engine = create_db_engine(test_config.database_path)
    try:
        with engine.connect() as conn:
            raw: sqlite3.Connection = conn.connection.driver_connection  # type: ignore[assignment]
            pragma = raw.execute("PRAGMA foreign_keys;").fetchone()
            assert pragma is not None and pragma[0] == 1
    finally:
        engine.dispose()
