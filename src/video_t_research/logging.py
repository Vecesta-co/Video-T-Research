# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Local structured logging with mandatory secret redaction.

No handler may forward logs off the machine. API keys and provider tokens are
registered as secrets and replaced before a record is formatted.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from typing import Any

REDACTED = "[redacted]"
_SECRET_REGISTRY: set[str] = set()
_PATTERNS = [
    re.compile(r"(?i)(authorization:\s*bearer\s+)[^\s,;]+"),
    re.compile(r"(?i)(x-goog-api-key:\s*)[^\s,;]+"),
    re.compile(r"(?i)(api[_-]?key[\"'=:\s]+)[A-Za-z0-9_\-]{12,}"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{12,}\b"),
]


def register_secret(value: str | None) -> None:
    """Register a secret value so every future log record redacts it."""
    if value and len(value) >= 4:
        _SECRET_REGISTRY.add(value)


def register_secrets(values: Iterable[str | None]) -> None:
    """Register several secret values."""
    for value in values:
        register_secret(value)


def clear_registered_secrets() -> None:
    """Forget registered secrets (used by tests)."""
    _SECRET_REGISTRY.clear()


def redact_text(text: str) -> str:
    """Redact registered secrets and common credential formats."""
    redacted = text
    for secret in sorted(_SECRET_REGISTRY, key=len, reverse=True):
        redacted = redacted.replace(secret, REDACTED)
    for pattern in _PATTERNS:
        redacted = pattern.sub(lambda match: f"{match.group(1)}{REDACTED}", redacted)
    return redacted


class SecretRedactingFilter(logging.Filter):
    """Rewrite log records so credentials never reach a handler."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            message = str(record.msg)
        record.msg = redact_text(message)
        record.args = None
        if record.exc_info and record.exc_info[1] is not None:
            exception_text = str(record.exc_info[1])
            redacted = redact_text(exception_text)
            if redacted != exception_text:
                record.exc_info = (
                    record.exc_info[0],
                    type(record.exc_info[1])(redacted),
                    record.exc_info[2],
                )
        return True


def configure_logging(level: str = "INFO", *, secrets: Iterable[str | None] = ()) -> None:
    """Configure one local stderr handler with redaction attached."""
    register_secrets(secrets)
    handler = logging.StreamHandler()
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s", "%H:%M:%S")
    )
    handler.addFilter(SecretRedactingFilter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    for noisy in ("httpx", "httpcore", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def add_null_handler_for_tests() -> list[logging.LogRecord]:
    """Attach and return a capturing handler (no output, redaction applied)."""
    records: list[logging.LogRecord] = []

    class _Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            records.append(record)

    handler = _Capture()
    handler.addFilter(SecretRedactingFilter())
    logging.getLogger().addHandler(handler)
    return records


def redact_mapping(payload: dict[str, Any]) -> dict[str, Any]:
    """Recursively redact strings in a JSON-like mapping."""
    output: dict[str, Any] = {}
    for key, value in payload.items():
        if isinstance(value, str):
            output[key] = redact_text(value)
        elif isinstance(value, dict):
            output[key] = redact_mapping(value)
        elif isinstance(value, list):
            output[key] = [redact_text(item) if isinstance(item, str) else item for item in value]
        else:
            output[key] = value
    return output
