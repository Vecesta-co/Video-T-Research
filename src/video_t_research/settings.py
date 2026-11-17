# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Application settings and the persisted user configuration file.

Settings are layered: environment variables override the user config file,
which overrides built-in defaults. API keys never live in this file; they are
stored by :mod:`video_t_research.keys`.
"""

from __future__ import annotations

import json
import os
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

from platformdirs import user_config_dir
from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from video_t_research.utils.paths import restrict_file_permissions

CONFIG_FILENAME = "config.json"
ENV_PREFIX = "VTR_"


class Profile(StrEnum):
    """Hardware profile selected by the user or auto-detected."""

    AUTO = "auto"
    LITE = "lite"
    STANDARD = "standard"
    PRO = "pro"
    MAX = "max"


class SlotName(StrEnum):
    """Model capability slots exposed in the UI and configuration."""

    STT = "stt"
    VISION = "vision"
    REASONING = "reasoning"
    EMBEDDING = "embedding"


class SlotSettings(BaseModel):
    """Provider and model chosen for one capability slot."""

    model_config = ConfigDict(extra="ignore")

    provider: str = "auto"
    model: str | None = None

    @field_validator("provider")
    @classmethod
    def _normalise_provider(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if not cleaned:
            raise ValueError("provider must not be empty; use 'auto' for the default")
        return cleaned

    @field_validator("model")
    @classmethod
    def _normalise_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


def default_config_file() -> Path:
    """Return the per-user config path, honouring ``VTR_CONFIG_FILE``."""
    override = os.environ.get(f"{ENV_PREFIX}CONFIG_FILE")
    if override:
        return Path(override).expanduser()
    return Path(user_config_dir("video-t-research", "Vecesta")) / CONFIG_FILENAME


def default_data_dir() -> Path:
    """Return the default media/artifact folder (``./data``)."""
    override = os.environ.get(f"{ENV_PREFIX}DATA_DIR")
    if override:
        return Path(override).expanduser()
    return Path.cwd() / "data"


class AppSettings(BaseSettings):
    """Resolved application settings.

    Environment variables use the ``VTR_`` prefix. Nested slot settings use a
    double underscore, for example ``VTR_STT__PROVIDER=ollama``.
    """

    model_config = SettingsConfigDict(
        env_prefix=ENV_PREFIX,
        env_nested_delimiter="__",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    config_file: Path = Field(default_factory=default_config_file)
    data_dir: Path = Field(default_factory=default_data_dir)
    runs_dir: Path | None = None
    offline: bool = True
    profile: Profile = Profile.AUTO
    host: str = "127.0.0.1"
    port: int = Field(default=8765, ge=1, le=65535)
    log_level: str = "INFO"
    allow_private_hosts: list[str] = Field(default_factory=list)
    provider_base_urls: dict[str, str] = Field(default_factory=dict)
    yt_dlp_cookies_from_browser: str | None = None
    yt_dlp_js_runtime: str = "auto"
    max_download_bytes: int = Field(default=8 * 1024**3, ge=1)

    stt: SlotSettings = Field(default_factory=SlotSettings)
    vision: SlotSettings = Field(default_factory=SlotSettings)
    reasoning: SlotSettings = Field(default_factory=SlotSettings)
    embedding: SlotSettings = Field(default_factory=SlotSettings)

    @field_validator("yt_dlp_cookies_from_browser")
    @classmethod
    def _validate_cookie_spec(cls, value: str | None) -> str | None:
        if value is None:
            return None
        from video_t_research.utils.ytdlp import validate_cookie_spec

        return validate_cookie_spec(value)

    @field_validator("yt_dlp_js_runtime")
    @classmethod
    def _validate_js_runtime(cls, value: str) -> str:
        cleaned = value.strip().lower() or "auto"
        if cleaned not in {"auto", "deno", "node", "bun", "qjs", "none"}:
            raise ValueError("yt_dlp_js_runtime must be auto, deno, node, bun, qjs, or none.")
        return cleaned

    @property
    def effective_runs_dir(self) -> Path:
        """Directory for QA runs; defaults to ``<data_dir>/runs``."""
        return self.runs_dir or (self.data_dir / "runs")

    @property
    def jobs_dir(self) -> Path:
        """Directory holding one folder per ingested video."""
        return self.data_dir / "jobs"

    @property
    def catalog_path(self) -> Path:
        """SQLite catalog path."""
        return self.data_dir / "catalog.db"

    @property
    def config_dir(self) -> Path:
        """Directory for fallback key storage and local caches."""
        return self.config_file.parent

    def slot(self, name: SlotName | str) -> SlotSettings:
        """Return the settings for a slot."""
        slot_name = SlotName(name)
        return cast(SlotSettings, getattr(self, slot_name.value))

    def ensure_directories(self) -> None:
        """Create the configured runtime directories if needed."""
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self.effective_runs_dir.mkdir(parents=True, exist_ok=True)


def _read_config(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read config file {path}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ValueError(f"Config file {path} must contain a JSON object")
    return raw


def _env_overrides() -> dict[str, Any]:
    """Read environment overrides so they win over the JSON config file."""
    overrides: dict[str, Any] = {}
    scalar_fields = {
        "DATA_DIR": "data_dir",
        "RUNS_DIR": "runs_dir",
        "OFFLINE": "offline",
        "PROFILE": "profile",
        "HOST": "host",
        "PORT": "port",
        "LOG_LEVEL": "log_level",
        "YT_DLP_COOKIES_FROM_BROWSER": "yt_dlp_cookies_from_browser",
        "YT_DLP_JS_RUNTIME": "yt_dlp_js_runtime",
        "MAX_DOWNLOAD_BYTES": "max_download_bytes",
    }
    for env_name, field_name in scalar_fields.items():
        raw = os.environ.get(f"{ENV_PREFIX}{env_name}")
        if raw is not None:
            overrides[field_name] = raw

    raw_hosts = os.environ.get(f"{ENV_PREFIX}ALLOW_PRIVATE_HOSTS")
    if raw_hosts is not None:
        overrides["allow_private_hosts"] = [
            host.strip() for host in raw_hosts.split(",") if host.strip()
        ]

    slot_data: dict[str, dict[str, str]] = {}
    for slot in SlotName:
        provider = os.environ.get(f"{ENV_PREFIX}{slot.value.upper()}__PROVIDER")
        model = os.environ.get(f"{ENV_PREFIX}{slot.value.upper()}__MODEL")
        if provider is not None or model is not None:
            slot_data[slot.value] = {}
            if provider is not None:
                slot_data[slot.value]["provider"] = provider
            if model is not None:
                slot_data[slot.value]["model"] = model
    overrides.update(slot_data)
    return overrides


def _merge_slot_config(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = {**merged[key], **value}
        else:
            merged[key] = value
    return merged


def load_settings(config_file: Path | None = None) -> AppSettings:
    """Load user settings, applying environment overrides last."""
    path = Path(config_file).expanduser() if config_file else default_config_file()
    file_data = _read_config(path)
    merged = _merge_slot_config(file_data, _env_overrides())
    merged["config_file"] = path
    return AppSettings(**merged)


def _write_private_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(f"{path.suffix}.tmp")
    fd = os.open(temp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)
    restrict_file_permissions(path)


def save_settings(settings: AppSettings) -> Path:
    """Persist settings to the user config file with owner-only permissions."""
    payload = settings.model_dump(mode="json", exclude={"config_file"})
    _write_private_json(settings.config_file, payload)
    return settings.config_file
