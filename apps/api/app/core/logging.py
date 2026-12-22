from __future__ import annotations

import contextvars
import json
import logging
import re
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
    "refresh_token",
    "secret",
    "api_key",
    "s3_secret_key",
    "database_url",
    "redis_url",
    "anthropic_api_key",
    "openai_api_key",
    "gemini_api_key",
    "cookie",
    "set-cookie",
    "x-api-key",
    "client_secret",
    "private_key",
}


def redact_sensitive(data: dict[str, Any]) -> dict[str, Any]:
    """Return a copy with sensitive keys and secret-like strings masked recursively."""
    sanitized: dict[str, Any] = {}
    for key, value in data.items():
        if key.lower() in _REDACTED_KEYS:
            sanitized[key] = "***REDACTED***"
        else:
            sanitized[key] = _redact_value(value)
    return sanitized


def _redact_value(value: Any) -> Any:
    if isinstance(value, dict):
        return redact_sensitive(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    return value


def redact_text(text: str) -> str:
    """Redact bearer tokens, JWTs, API keys, DSN passwords, or secret assignments."""
    redacted = re.sub(r"(?i)(bearer\s+)[a-z0-9._\-]+", r"\1***REDACTED***", text)
    redacted = re.sub(
        r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b",
        "***REDACTED***",
        redacted,
    )
    redacted = re.sub(
        r"(?i)((?:postgres(?:ql(?:\+[a-z0-9]+)?)?|redis(?:s)?|mysql|amqp)://[^:/\s]*:)[^@\s]+(@)",
        r"\1***REDACTED***\2",
        redacted,
    )
    redacted = re.sub(r"(://[^:/\s]*:)[^@\s]+(@)", r"\1***REDACTED***\2", redacted)
    redacted = re.sub(r"\bsk-[a-zA-Z0-9_\-]{10,}\b", "***REDACTED***", redacted)
    redacted = re.sub(r"\bAIza[0-9A-Za-z\-_]{10,}\b", "***REDACTED***", redacted)
    return re.sub(
        r"(?i)\b(password|secret|token|api_key|jwt_secret_key|refresh_token|"
        r"s3_secret_key|client_secret|private_key)\s*[:=]\s*\S+",
        r"\1=***REDACTED***",
        redacted,
    )


class JsonLogFormatter(logging.Formatter):
    """Structured JSON formatter with UTC timestamp and correlation ID."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": redact_text(record.getMessage()),
        }
        corr_id = correlation_id_ctx.get()
        if corr_id:
            payload["correlation_id"] = corr_id

        extra = getattr(record, "extra_data", None)
        if isinstance(extra, dict):
            payload["context"] = redact_sensitive(extra)

        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))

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
