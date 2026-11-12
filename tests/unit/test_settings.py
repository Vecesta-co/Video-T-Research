# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Settings layering, validation, and persistence tests."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from video_t_research.settings import (
    AppSettings,
    Profile,
    SlotSettings,
    load_settings,
    save_settings,
)


def test_defaults_are_offline_and_auto() -> None:
    settings = AppSettings()

    assert settings.offline is True
    assert settings.profile is Profile.AUTO
    assert settings.slot("stt").provider == "auto"
    assert settings.jobs_dir == settings.data_dir / "jobs"
    assert settings.catalog_path == settings.data_dir / "catalog.db"
    assert settings.effective_runs_dir == settings.data_dir / "runs"


def test_load_settings_layers_file_then_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config = tmp_path / "config.json"
    config.write_text(
        json.dumps(
            {
                "profile": "pro",
                "offline": False,
                "allow_private_hosts": ["media.example"],
                "stt": {"provider": "faster-whisper", "model": "small"},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("VTR_PROFILE", "max")
    monkeypatch.setenv("VTR_OFFLINE", "true")
    monkeypatch.setenv("VTR_STT__PROVIDER", "fake")

    settings = load_settings(config)

    assert settings.config_file == config
    assert settings.profile is Profile.MAX
    assert settings.offline is True
    assert settings.allow_private_hosts == ["media.example"]
    assert settings.stt.provider == "fake"
    assert settings.stt.model == "small"


def test_load_settings_rejects_invalid_json(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text("{ not json", encoding="utf-8")

    with pytest.raises(ValueError, match="Could not read config file"):
        load_settings(config)


def test_load_settings_rejects_non_object_json(tmp_path: Path) -> None:
    config = tmp_path / "config.json"
    config.write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="must contain a JSON object"):
        load_settings(config)


def test_save_settings_round_trips_without_secrets(app_settings: AppSettings) -> None:
    app_settings.offline = False
    app_settings.profile = Profile.PRO
    app_settings.stt = SlotSettings(provider="fake", model="tiny")

    path = save_settings(app_settings)
    payload = json.loads(path.read_text(encoding="utf-8"))

    assert payload["offline"] is False
    assert payload["profile"] == "pro"
    assert payload["stt"] == {"provider": "fake", "model": "tiny"}
    assert "config_file" not in payload
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_empty_provider_is_rejected() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        SlotSettings(provider="   ")


def test_blank_model_normalises_to_auto() -> None:
    slot = SlotSettings(provider="auto", model="   ")

    assert slot.model is None


def test_invalid_profile_is_rejected() -> None:
    with pytest.raises(ValueError, match="profile"):
        AppSettings(profile="enormous")  # type: ignore[arg-type]
