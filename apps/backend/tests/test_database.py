"""Integration tests for SQLite schema, Alembic migrations, and persistence."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import inspect

from app.core.config import ChassisConfig
from app.models.database import (
    build_sqlite_url,
    create_db_engine,
    create_session_factory,
    run_migrations,
)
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
            "settings",
            "download_jobs",
        }
        assert expected.issubset(tables)
        assert "model_aliases" not in tables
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


def test_upgrade_from_initial_schema_drops_model_aliases_and_fallback_settings(
    test_config: ChassisConfig,
) -> None:
    backend_root = Path(__file__).resolve().parents[1]
    alembic_cfg = AlembicConfig(str(backend_root / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_root / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", build_sqlite_url(test_config.database_path))

    test_config.database_path.parent.mkdir(parents=True, exist_ok=True)
    command.upgrade(alembic_cfg, "0001_initial_schema")
    with sqlite3.connect(test_config.database_path) as conn:
        conn.execute(
            "INSERT INTO settings (key, value_json, updated_at) "
            "VALUES ('alias_fallback.1', '\"backup\"', '2027-01-01T00:00:00Z')"
        )
        conn.commit()

    run_migrations(test_config.database_path)
    engine = create_db_engine(test_config.database_path)
    try:
        tables = set(inspect(engine).get_table_names())
        assert "model_aliases" not in tables
        with sqlite3.connect(test_config.database_path) as conn:
            rows = conn.execute(
                "SELECT key FROM settings WHERE key LIKE 'alias_%'"
            ).fetchall()
            assert rows == []
    finally:
        engine.dispose()
