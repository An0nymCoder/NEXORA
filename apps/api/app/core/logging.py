from __future__ import annotations

import contextvars
import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

correlation_id_ctx: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "correlation_id", default=None
)

_REDACTED_KEYS = {
    "password",
    "password_hash",
    "ceo_initial_password",
    "jwt_secret_key",
    "authorization",
    "token",
    "access_token",
    "secret",
    "api_key",
}


def redact_sensitive(data: dict[str, Any]) -> dict[str, Any]:
    """Return a shallow copy with sensitive fields masked."""
    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        if key.lower() in _REDACTED_KEYS:
            sanitized[key] = "***REDACTED***"
        elif isinstance(value, dict):
            sanitized[key] = redact_sensitive(value)
        else:
            sanitized[key] = value
    return sanitized


class JsonLogFormatter(logging.Formatter):
    """Structured JSON formatter with UTC timestamp and correlation ID."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        corr_id = correlation_id_ctx.get()
        if corr_id:
            payload["correlation_id"] = corr_id

        extra = getattr(record, "extra_data", None)
        if isinstance(extra, dict):
            payload["context"] = redact_sensitive(extra)

        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)

        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    """Configure root and application loggers to output structured JSON."""
    root = logging.getLogger()
    root.setLevel(level.upper())

    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonLogFormatter())

    root.handlers.clear()
    root.addHandler(handler)

    for noisy in ("uvicorn.access", "sqlalchemy.engine"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
