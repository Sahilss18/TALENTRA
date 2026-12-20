"""Structured logging with correlation IDs and sensitive-key redaction."""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

from app.core.context import get_request_context

REDACTED = "[REDACTED]"

SENSITIVE_KEYS = frozenset(
    {
        "password",
        "password_hash",
        "secret",
        "jwt_secret",
        "access_token",
        "refresh_token",
        "refresh_token_hash",
        "authorization",
        "cookie",
        "api_key",
        "cloud_ai_api_key",
        "database_url",
        "direct_database_url",
        "field_encryption_key",
        "lookup_hash_key",
        "contact_value_encrypted",
        "identifier_value_encrypted",
        "result_token",
    }
)


def redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact values whose keys match sensitive names."""
    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        if key.lower() in SENSITIVE_KEYS:
            sanitized[key] = REDACTED
        elif isinstance(value, dict):
            sanitized[key] = redact_mapping(value)
        elif isinstance(value, list):
            sanitized[key] = [
                redact_mapping(item) if isinstance(item, dict) else item for item in value
            ]
        else:
            sanitized[key] = value
    return sanitized


class CorrelationIdFilter(logging.Filter):
    """Attach active request correlation_id to every log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        ctx = get_request_context()
        record.correlation_id = ctx.correlation_id if ctx else "-"
        return True


class JsonLogFormatter(logging.Formatter):
    """Minimal JSON formatter suitable for container/cloud log collectors."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "correlation_id": getattr(record, "correlation_id", "-"),
        }
        extra = getattr(record, "extra_data", None)
        if isinstance(extra, dict):
            payload["data"] = redact_mapping(extra)
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO", log_format: str = "json") -> None:
    """Configure root logger idempotently."""
    root = logging.getLogger()
    root.setLevel(level.upper())

    # Replace existing Talentra handlers without duplicating on repeated create_app().
    handler = logging.StreamHandler(sys.stdout)
    handler.addFilter(CorrelationIdFilter())
    if log_format == "json":
        handler.setFormatter(JsonLogFormatter())
    else:
        handler.setFormatter(
            logging.Formatter(
                "%(asctime)s %(levelname)s [%(correlation_id)s] %(name)s: %(message)s"
            )
        )

    root.handlers.clear()
    root.addHandler(handler)
