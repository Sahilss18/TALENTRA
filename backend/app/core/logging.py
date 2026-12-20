"""Structured logging with correlation IDs and sensitive-key redaction."""

from __future__ import annotations

import json
import logging
import re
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


_NON_SECRET_KEYS = frozenset(
    {
        "token_count",
        "tokens_count",
        "token_limit",
        "token_budget",
        "prompt_token_count",
        "completion_token_count",
    }
)

_SENSITIVE_SEGMENT_PATTERN = re.compile(
    r"(?:^|_)(password|passwd|pwd|secret|api_key|apikey|private_key|"
    r"encryption_key|lookup_hash_key|credential|authorization|cookie|"
    r"database_url|direct_database_url|dsn|token)(?:_|$)"
)
_SENSITIVE_SUFFIX_PATTERN = re.compile(r"(?:^|_)(encrypted|hash)$")


def _normalize_key_for_match(key: str) -> str:
    """Convert CamelCase, hyphens, dots, and spaces to lower snake_case."""
    step1 = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", key)
    step2 = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1_\2", step1)
    step3 = re.sub(r"[-\s.]+", "_", step2)
    return re.sub(r"_+", "_", step3).strip("_").lower()


def _is_sensitive_key(key: str) -> bool:
    normalized = _normalize_key_for_match(key)
    if normalized in _NON_SECRET_KEYS:
        return False
    if key.lower() in SENSITIVE_KEYS or normalized in SENSITIVE_KEYS:
        return True
    return bool(
        _SENSITIVE_SEGMENT_PATTERN.search(normalized)
        or _SENSITIVE_SUFFIX_PATTERN.search(normalized)
    )


def _redact_value(value: Any) -> Any:
    if isinstance(value, dict):
        return redact_mapping(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    return value


def redact_mapping(data: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact values whose keys match exact or compound sensitive names."""
    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        if _is_sensitive_key(key):
            sanitized[key] = REDACTED
        else:
            sanitized[key] = _redact_value(value)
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
