# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""API-key storage using the OS keyring with a 0600 file fallback.

Keys are looked up from the environment first, then the OS keyring, then the
owner-only fallback file. No key is ever written to logs, run artifacts, or the
catalog. Use :func:`redact_secrets` before surfacing a provider error.
"""

from __future__ import annotations

import json
import os
from contextlib import suppress
from pathlib import Path
from typing import Any, Protocol

import keyring
from keyring.errors import KeyringError

from video_t_research.logging import register_secret
from video_t_research.utils.paths import restrict_file_permissions

SERVICE_NAME = "video-t-research"
FALLBACK_FILENAME = "keys.json"

PROVIDER_ENV_KEYS: dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "gemini": "GEMINI_API_KEY",
    "nvidia": "NVIDIA_API_KEY",
    "deepseek": "DEEPSEEK_API_KEY",
    "lmstudio": "LMSTUDIO_API_KEY",
    "llamacpp": "LLAMACPP_API_KEY",
    "vllm": "VLLM_API_KEY",
    "custom": "VTR_CUSTOM_API_KEY",
}


class KeyringBackend(Protocol):
    """Structural type for the small part of keyring we use."""

    def get_password(self, service_name: str, username: str) -> str | None: ...

    def set_password(self, service_name: str, username: str, password: str) -> None: ...

    def delete_password(self, service_name: str, username: str) -> None: ...


class KeyStore:
    """Resolve provider credentials without exposing them in config files."""

    def __init__(
        self,
        fallback_path: Path,
        *,
        backend: KeyringBackend | None = None,
        service_name: str = SERVICE_NAME,
    ) -> None:
        self.fallback_path = fallback_path
        self.backend = backend if backend is not None else keyring
        self.service_name = service_name

    def get(self, provider: str) -> str | None:
        """Return a key for ``provider``, or ``None`` when unconfigured."""
        normalised = provider.strip().lower()
        env_name = PROVIDER_ENV_KEYS.get(normalised, f"VTR_{normalised.upper()}_API_KEY")
        from_env = os.environ.get(env_name)
        if from_env:
            register_secret(from_env)
            return from_env

        try:
            stored = self.backend.get_password(self.service_name, normalised)
        except (KeyringError, OSError, RuntimeError, ValueError):
            stored = None
        if stored:
            register_secret(stored)
            return stored

        fallback = self._read_fallback().get(normalised)
        register_secret(fallback)
        return fallback

    def set(self, provider: str, value: str) -> None:
        """Store a key in the keyring, falling back to the 0600 file."""
        normalised = provider.strip().lower()
        cleaned = value.strip()
        if not cleaned:
            self.delete(normalised)
            return

        try:
            self.backend.set_password(self.service_name, normalised, cleaned)
            return
        except (KeyringError, OSError, RuntimeError, ValueError):
            pass

        payload = self._read_fallback()
        payload[normalised] = cleaned
        self._write_fallback(payload)

    def delete(self, provider: str) -> None:
        """Remove a provider key from every local store we control."""
        normalised = provider.strip().lower()
        with suppress(KeyringError, OSError, RuntimeError, ValueError):
            self.backend.delete_password(self.service_name, normalised)
        payload = self._read_fallback()
        if payload.pop(normalised, None) is not None:
            self._write_fallback(payload)

    def _read_fallback(self) -> dict[str, str]:
        if not self.fallback_path.is_file():
            return {}
        try:
            raw: Any = json.loads(self.fallback_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        if not isinstance(raw, dict):
            return {}
        return {str(key): str(value) for key, value in raw.items() if value}

    def _write_fallback(self, payload: dict[str, str]) -> None:
        self.fallback_path.parent.mkdir(parents=True, exist_ok=True)
        temp_path = self.fallback_path.with_suffix(".tmp")
        fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, sort_keys=True)
                handle.write("\n")
            os.replace(temp_path, self.fallback_path)
        finally:
            temp_path.unlink(missing_ok=True)
        restrict_file_permissions(self.fallback_path)


def redact_secrets(text: str, secrets: list[str]) -> str:
    """Replace known secret values in a diagnostic string."""
    redacted = text
    for secret in secrets:
        if secret:
            redacted = redacted.replace(secret, "[redacted]")
    return redacted


def mask_secret(value: str) -> str:
    """Return a short, non-sensitive hint for the settings UI."""
    if not value:
        return ""
    if len(value) <= 8:
        return "•" * len(value)
    return f"{value[:4]}…{value[-4:]}"
