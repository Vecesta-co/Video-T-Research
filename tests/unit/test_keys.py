# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Credential storage, fallback permissions, and log-redaction tests."""

from __future__ import annotations

import logging
import os
import stat
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from keyring.errors import KeyringError

from video_t_research.keys import (
    KeyStore,
    mask_secret,
    redact_secrets,
)
from video_t_research.logging import (
    add_null_handler_for_tests,
    clear_registered_secrets,
    redact_text,
    register_secret,
)
from video_t_research.utils import paths as paths_module
from video_t_research.utils.paths import restrict_file_permissions

TEST_SECRET = "sk-test-1234567890abcdef"  # noqa: S105 - fake credential for tests


def test_null_keyring_environment_override_avoids_os_credential_store() -> None:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
        "WINDIR": os.environ.get("WINDIR", ""),
        "PYTHON_KEYRING_BACKEND": "keyring.backends.null.Keyring",
    }
    code = """
import keyring

backend = keyring.get_keyring()
assert type(backend).__module__ == "keyring.backends.null"
assert type(backend).__name__ == "Keyring"
backend.set_password("test-service", "test-user", "dummy-only-test-value")
assert backend.get_password("test-service", "test-user") is None
backend.delete_password("test-service", "test-user")
print(type(backend).__module__ + "." + type(backend).__name__)
"""

    result = subprocess.run(
        [sys.executable, "-c", code],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )

    assert result.stdout.strip() == "keyring.backends.null.Keyring"
    assert result.stderr == ""


class BrokenKeyring:
    """Keyring backend that is unavailable, forcing the file fallback."""

    def get_password(self, service_name: str, username: str) -> str | None:
        raise KeyringError("unavailable")

    def set_password(self, service_name: str, username: str, password: str) -> None:
        raise KeyringError("unavailable")

    def delete_password(self, service_name: str, username: str) -> None:
        raise KeyringError("unavailable")


def test_keyring_round_trip(tmp_path: Path) -> None:
    store = KeyStore(tmp_path / "keys.json")

    store.set("OpenAI", f"  {TEST_SECRET}  ")

    assert store.get("openai") == TEST_SECRET
    assert not (tmp_path / "keys.json").exists()

    store.delete("openai")

    assert store.get("openai") is None


def test_environment_wins_over_keyring(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = KeyStore(tmp_path / "keys.json")
    store.set("deepseek", "keyring-key")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "environment-key")

    assert store.get("deepseek") == "environment-key"


def test_file_fallback_is_owner_only(tmp_path: Path) -> None:
    fallback = tmp_path / "keys.json"
    store = KeyStore(fallback, backend=BrokenKeyring())

    store.set("gemini", TEST_SECRET)

    assert store.get("gemini") == TEST_SECRET
    payload = fallback.read_text(encoding="utf-8")
    assert TEST_SECRET in payload
    if os.name == "posix":
        assert stat.S_IMODE(fallback.stat().st_mode) == 0o600


def test_delete_clears_keyring_and_fallback(tmp_path: Path) -> None:
    fallback = tmp_path / "keys.json"
    fallback.write_text('{"nvidia": "old-key"}\n', encoding="utf-8")
    store = KeyStore(fallback)

    store.delete("nvidia")

    assert store.get("nvidia") is None
    assert "old-key" not in fallback.read_text(encoding="utf-8")


def test_empty_key_deletes_existing_value(tmp_path: Path) -> None:
    store = KeyStore(tmp_path / "keys.json")
    store.set("custom", "value")

    store.set("custom", "   ")

    assert store.get("custom") is None


def test_redact_helpers_never_reveal_the_full_key() -> None:
    redacted = redact_secrets(f"failed with {TEST_SECRET}", [TEST_SECRET])

    assert TEST_SECRET not in redacted
    assert "[redacted]" in redacted
    assert TEST_SECRET not in mask_secret(TEST_SECRET)
    assert mask_secret("short") == "•••••"


def test_log_filter_redacts_registered_and_key_shaped_secrets() -> None:
    clear_registered_secrets()
    records = add_null_handler_for_tests()
    try:
        register_secret(TEST_SECRET)
        logger = logging.getLogger("video_t_research.tests.redaction")
        logger.warning("provider rejected %s", TEST_SECRET)
        logger.warning("Authorization: Bearer abcdefghijklmnopqrstuvwxyz")

        rendered = "\n".join(record.getMessage() for record in records)
        assert TEST_SECRET not in rendered
        assert "abcdefghijklmnopqrstuvwxyz" not in rendered
        assert "[redacted]" in rendered
        assert "[redacted]" in redact_text(f"api_key={TEST_SECRET}")
    finally:
        clear_registered_secrets()


def test_windows_fallback_file_gets_an_explicit_acl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[tuple[list[str], dict[str, object]]] = []

    def fake_run(command: list[str], **kwargs: object) -> SimpleNamespace:
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0)

    monkeypatch.setenv("USERNAME", "tester")
    monkeypatch.setattr(paths_module.subprocess, "run", fake_run)
    target = tmp_path / "keys.json"
    target.write_text("{}", encoding="utf-8")

    assert restrict_file_permissions(target, platform="win32") is True
    command, kwargs = calls[0]
    assert command[0] == "icacls"
    assert command[1] == str(target)
    assert "/inheritance:r" in command
    assert "tester:F" in command
    assert kwargs["check"] is False
    assert kwargs["timeout"] == 15


def test_posix_permissions_skip_the_windows_acl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []
    monkeypatch.setattr(
        paths_module.subprocess, "run", lambda command, **_kwargs: calls.append(command)
    )
    target = tmp_path / "keys.json"
    target.write_text("{}", encoding="utf-8")

    assert restrict_file_permissions(target, platform="linux") is False
    assert calls == []
    if os.name == "posix":
        assert stat.S_IMODE(target.stat().st_mode) == 0o600
