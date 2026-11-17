# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""yt-dlp environment detection and plain-language failure mapping."""

from __future__ import annotations

import subprocess

import pytest

from video_t_research.settings import AppSettings
from video_t_research.utils import ytdlp
from video_t_research.utils.ytdlp import (
    JsRuntime,
    classify_failure,
    cookie_arguments,
    detect_js_runtime,
    ejs_available,
    js_runtime_arguments,
    version_is_old,
    ytdlp_version,
)


def test_detect_js_runtime_prefers_deno() -> None:
    installed = {"deno": "/bin/deno", "node": "/bin/node"}

    runtime = detect_js_runtime(which=installed.get)

    assert runtime == JsRuntime(name="deno", path="/bin/deno")


def test_detect_js_runtime_falls_back_to_node() -> None:
    runtime = detect_js_runtime(which={"node": "/bin/node"}.get)
    assert runtime is not None
    assert runtime.name == "node"


def test_detect_js_runtime_honours_explicit_choice() -> None:
    installed = {"deno": "/bin/deno", "node": "/bin/node"}
    runtime = detect_js_runtime("node", which=installed.get)
    assert runtime == JsRuntime(name="node", path="/bin/node")


def test_detect_js_runtime_returns_none_when_missing() -> None:
    assert detect_js_runtime(which=lambda _name: None) is None


def test_js_runtime_arguments_are_explicit() -> None:
    assert js_runtime_arguments(JsRuntime("node", "/bin/node")) == ["--js-runtimes", "node"]
    assert js_runtime_arguments(None) == []


def test_cookie_arguments_are_opt_in(tmp_path) -> None:
    settings = AppSettings(config_file=tmp_path / "config.json", data_dir=tmp_path / "data")
    assert cookie_arguments(settings) == []

    enabled = settings.model_copy(update={"yt_dlp_cookies_from_browser": "firefox:default"})
    assert cookie_arguments(enabled) == ["--cookies-from-browser", "firefox:default"]


def test_invalid_cookie_spec_is_rejected(tmp_path) -> None:
    with pytest.raises(ValueError, match="cookies"):
        AppSettings(
            config_file=tmp_path / "config.json",
            data_dir=tmp_path / "data",
            yt_dlp_cookies_from_browser="chrome; rm -rf /",
        )


def test_ejs_available_uses_importlib(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ytdlp.importlib.util, "find_spec", lambda name: object())
    assert ejs_available() is True


def test_version_is_old_compares_dates() -> None:
    assert version_is_old("2024.01.01", "2024.12.13") is True
    assert version_is_old("2026.10.26", "2024.12.13") is False
    assert version_is_old("not-a-version", "2024.12.13") is False


def test_version_lookup_does_not_import_yt_dlp(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reading the version must not import yt-dlp's subprocess-dependent modules."""

    def broken_popen(*_args: object, **_kwargs: object) -> object:
        raise AssertionError("yt-dlp should not be imported for a version check")

    monkeypatch.setattr(subprocess, "Popen", broken_popen)

    assert ytdlp_version() is None or isinstance(ytdlp_version(), str)


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("ERROR: Sign in to confirm you're not a bot", "bot check"),
        ("ERROR: No supported JavaScript runtime could be found", "JavaScript runtime"),
        ("ERROR: Private video. Sign in if you've been granted access", "private"),
        ("ERROR: This video is age-restricted", "age-restricted"),
        ("ERROR: Please sign in to continue", "sign in"),
        ("ERROR: The uploader has not made this video available in your country", "region"),
        ("ERROR: Video unavailable", "unavailable"),
        ("ERROR: Unable to download webpage: timed out", "network"),
        ("ERROR: Unsupported URL: https://example.com", "unsupported"),
        ("ERROR: File is larger than max-filesize (9999 bytes > 10 bytes)", "size cap"),
    ],
)
def test_failures_map_to_plain_language(output: str, expected: str) -> None:
    explanation = classify_failure(output)
    assert expected.lower() in explanation.message.lower()
    assert explanation.hint


def test_unknown_failure_keeps_a_safe_fallback() -> None:
    explanation = classify_failure("ERROR: something entirely new")
    assert "could not download" in explanation.message.lower()
    assert "right to process" in explanation.hint.lower()
