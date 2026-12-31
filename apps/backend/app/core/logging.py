"""Structured logging setup with basic secret redaction."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

_TOKEN_PATTERN = re.compile(r"(Bearer\s+)[A-Za-z0-9._\-]+", re.IGNORECASE)


class SecretRedactionFilter(logging.Filter):
    """Redact accidental bearer credentials from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = _TOKEN_PATTERN.sub(r"\1[REDACTED]", record.msg)
        return True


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

    return root_logger


def close_logging() -> None:
    """Close and detach handlers so log files are not held open after shutdown."""
    root_logger = logging.getLogger("chassis")
    for handler in list(root_logger.handlers):
        root_logger.removeHandler(handler)
        handler.close()
