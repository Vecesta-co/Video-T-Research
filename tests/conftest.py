# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Shared fixtures for the unit and integration suites.

Every test runs with deterministic fake model providers and an in-memory
keyring, so the suite never reaches a real model, the network, or the user's
credential store. The sample video is copied per test because ingestion moves
its source into the job folder.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from video_t_research import keys as keys_module
from video_t_research.keys import PROVIDER_ENV_KEYS
from video_t_research.settings import AppSettings, Profile
from video_t_research.store.jobs import JobStore

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_VIDEO = PROJECT_ROOT / "samples" / "sample.mp4"

os.environ.setdefault("VTR_FAKE_PROVIDERS", "1")


class FakeKeyring:
    """In-memory stand-in for the OS credential store."""

    def __init__(self) -> None:
        self.passwords: dict[tuple[str, str], str] = {}

    def get_password(self, service_name: str, username: str) -> str | None:
        return self.passwords.get((service_name, username))

    def set_password(self, service_name: str, username: str, password: str) -> None:
        self.passwords[(service_name, username)] = password

    def delete_password(self, service_name: str, username: str) -> None:
        self.passwords.pop((service_name, username), None)


@pytest.fixture(autouse=True)
def fake_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> FakeKeyring:
    """Strip developer environment overrides and install a fake keyring."""
    for name in list(os.environ):
        if name.startswith("VTR_") or name in set(PROVIDER_ENV_KEYS.values()):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("VTR_FAKE_PROVIDERS", "1")
    backend = FakeKeyring()
    monkeypatch.setattr(keys_module, "keyring", backend)
    return backend


@pytest.fixture
def app_settings(tmp_path: Path) -> AppSettings:
    """A fully isolated settings object rooted in the test's temp folder."""
    settings = AppSettings(
        config_file=tmp_path / "config" / "config.json",
        data_dir=tmp_path / "data",
        profile=Profile.LITE,
        offline=True,
    )
    settings.ensure_directories()
    return settings


@pytest.fixture
def store(app_settings: AppSettings) -> JobStore:
    """A job store backed by the isolated catalog."""
    return JobStore(app_settings.catalog_path)


@pytest.fixture
def sample_video(tmp_path: Path) -> Path:
    """A private copy of the deterministic acceptance fixture."""
    if not SAMPLE_VIDEO.is_file():
        pytest.skip("samples/sample.mp4 is missing; run scripts/make_fixture_video.py")
    destination = tmp_path / "sample.mp4"
    destination.write_bytes(SAMPLE_VIDEO.read_bytes())
    return destination
