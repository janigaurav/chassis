"""Structured logging setup with secret redaction."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

_BEARER_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)
_LOCAL_KEY_PATTERN = re.compile(r"\bch_local_[A-Za-z0-9_\-]{8,}\b")
_THIRD_PARTY_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access", "httpx", "httpcore")


def redact_secrets(text: str) -> str:
    """Scrub bearer tokens and bare Chassis local API keys from log strings."""
    scrubbed = _BEARER_PATTERN.sub(r"\1[REDACTED]", text)
    return _LOCAL_KEY_PATTERN.sub("ch_local_[REDACTED]", scrubbed)


def _redact_arg(value: Any) -> Any:
    if isinstance(value, str):
        return redact_secrets(value)
    if isinstance(value, tuple):
        return tuple(_redact_arg(item) for item in value)
    if isinstance(value, dict):
        return {k: _redact_arg(v) for k, v in value.items()}
    return value


class SecretRedactionFilter(logging.Filter):
    """Redact accidental bearer credentials and API keys from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_secrets(record.msg)
        if record.args:
            record.args = _redact_arg(record.args)
        if isinstance(record.exc_text, str):
            record.exc_text = redact_secrets(record.exc_text)
        return True


def _attach_filter_idempotently(target: logging.Logger | logging.Handler) -> None:
    if not any(isinstance(item, SecretRedactionFilter) for item in target.filters):
        target.addFilter(SecretRedactionFilter())


def configure_logging(log_level: str, logs_dir: Path) -> logging.Logger:
    """Configure console and rotating file logging for Chassis."""
    logs_dir.mkdir(parents=True, exist_ok=True)
    level = getattr(logging, log_level.upper(), logging.INFO)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    root_logger = logging.getLogger("chassis")
    root_logger.setLevel(level)
    root_logger.handlers.clear()
    root_logger.propagate = False

    redaction_filter = SecretRedactionFilter()

    console_handler = logging.StreamHandler()
    console_handler.setLevel(level)
    console_handler.setFormatter(formatter)
    console_handler.addFilter(redaction_filter)
    root_logger.addHandler(console_handler)

    file_handler = RotatingFileHandler(
        logs_dir / "chassis.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    file_handler.addFilter(redaction_filter)
    root_logger.addHandler(file_handler)

    for logger_name in _THIRD_PARTY_LOGGERS:
        ext_logger = logging.getLogger(logger_name)
        _attach_filter_idempotently(ext_logger)
        for handler in ext_logger.handlers:
            _attach_filter_idempotently(handler)

    return root_logger


def close_logging() -> None:
    """Close and detach handlers so log files are not held open after shutdown."""
    root_logger = logging.getLogger("chassis")
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        handler.close()
