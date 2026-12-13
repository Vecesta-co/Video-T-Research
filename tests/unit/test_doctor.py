# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Doctor diagnostics and model-pull command tests (offline)."""

from __future__ import annotations

import json
import subprocess

import pytest

from video_t_research import doctor
from video_t_research.errors import ProviderUnavailable
from video_t_research.hardware import HardwareInfo
from video_t_research.settings import AppSettings, Profile
from video_t_research.utils.ffmpeg import ToolPaths


def _hardware() -> HardwareInfo:
    return HardwareInfo(
        system="Windows",
        machine="AMD64",
        cpu_cores=8,
        ram_gb=8.0,
    )


@pytest.fixture
def offline_doctor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(doctor, "detect_hardware", _hardware)
    monkeypatch.setattr(
        doctor,
        "discover_tools",
        lambda: ToolPaths(ffmpeg="/usr/bin/ffmpeg", ffprobe="/usr/bin/ffprobe"),
    )
    monkeypatch.setattr(doctor, "version_string", lambda _tool: "test build")
    monkeypatch.setattr(doctor, "_find_ollama", lambda: None)
    monkeypatch.setattr(doctor, "_ollama_reachable", lambda _settings, _url: (False, []))


def test_doctor_is_clear_without_ollama(app_settings: AppSettings, offline_doctor: None) -> None:
    report = doctor.run_doctor(app_settings)

    assert report.recommended_profile == "lite"
    assert "Ollama" not in report.failures
    assert any(check.name == "Ollama" and check.status == "warn" for check in report.checks)
    assert any(command.startswith("ollama pull ") for command in report.pull_commands)
    assert any("winget install Ollama" in command for command in report.pull_commands)
    assert "Doctor" in report.format_text()
    assert report.format_text().isascii()


def test_doctor_reports_installed_models(
    app_settings: AppSettings, monkeypatch: pytest.MonkeyPatch, offline_doctor: None
) -> None:
    monkeypatch.setattr(
        doctor,
        "_ollama_reachable",
        lambda _settings, _url: (
            True,
            ["qwen3-vl:2b", "qwen3:1.7b", "nomic-embed-text"],
        ),
    )
    monkeypatch.setattr(doctor, "_find_ollama", lambda: "ollama")

    report = doctor.run_doctor(app_settings, profile=Profile.LITE)

    model_checks = [
        check
        for check in report.checks
        if check.name in {"Vision model", "Reasoning model", "Embedding model"}
    ]
    assert all(check.status == "ok" for check in model_checks)
    assert not any(command.startswith("ollama pull ") for command in report.pull_commands)
    assert report.to_dict()["active_profile"] == "lite"


def test_doctor_reports_missing_models_with_pull_commands(
    app_settings: AppSettings, monkeypatch: pytest.MonkeyPatch, offline_doctor: None
) -> None:
    monkeypatch.setattr(doctor, "_ollama_reachable", lambda _settings, _url: (True, []))
    monkeypatch.setattr(doctor, "_find_ollama", lambda: "ollama")

    report = doctor.run_doctor(app_settings, profile=Profile.PRO)

    pull_checks = [
        check
        for check in report.checks
        if check.name.endswith("model") and check.name != "Speech model"
    ]
    assert all(check.status == "warn" for check in pull_checks)
    assert len([c for c in report.pull_commands if c.startswith("ollama pull ")]) == 3
    payload = json.loads(doctor.report_json(report))
    assert payload["offline"] is True


def test_doctor_does_not_suggest_install_when_daemon_is_reachable(
    app_settings: AppSettings, monkeypatch: pytest.MonkeyPatch, offline_doctor: None
) -> None:
    # The Windows installer can leave ollama.exe off PATH; a reachable daemon
    # still proves it is installed, so no install command belongs here.
    monkeypatch.setattr(doctor, "_ollama_reachable", lambda _settings, _url: (True, []))
    monkeypatch.setattr(doctor, "_find_ollama", lambda: None)

    report = doctor.run_doctor(app_settings, profile=Profile.LITE)

    assert not any("install Ollama" in command for command in report.pull_commands)
    assert report.format_text().count("install the recommended local models") == 1


def test_pull_profile_models_runs_ollama_pull(
    app_settings: AppSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def fake_run(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(args)
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    monkeypatch.setattr(doctor, "_find_ollama", lambda: "ollama")
    monkeypatch.setattr(doctor, "list_installed_models", lambda _url: [])
    monkeypatch.setattr(doctor.subprocess, "run", fake_run)

    pulled = doctor.pull_profile_models(app_settings, profile=Profile.LITE, progress=False)

    assert len(pulled) == 3
    assert calls == [
        ["ollama", "pull", model] for model in ("qwen3-vl:2b", "qwen3:1.7b", "nomic-embed-text")
    ]


def test_pull_profile_models_requires_ollama(
    app_settings: AppSettings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(doctor, "_find_ollama", lambda: None)

    with pytest.raises(ProviderUnavailable, match="Ollama is not installed"):
        doctor.pull_profile_models(app_settings, progress=False)


def test_doctor_json_is_serialisable_without_paths(
    app_settings: AppSettings, offline_doctor: None
) -> None:
    payload = doctor.run_doctor(app_settings).to_dict()

    text = json.dumps(payload)
    assert str(app_settings.data_dir) not in text


def test_doctor_checks_youtube_javascript_requirements(
    app_settings: AppSettings,
    monkeypatch: pytest.MonkeyPatch,
    offline_doctor: None,
) -> None:
    monkeypatch.setattr(doctor, "detect_js_runtime", lambda *args, **kwargs: None)
    monkeypatch.setattr(doctor, "ejs_available", lambda: False)
    monkeypatch.setattr(doctor, "ytdlp_version", lambda: "2024.01.01")

    report = doctor.run_doctor(app_settings)
    checks = {check.name: check for check in report.checks}

    assert checks["yt-dlp"].status == "warn"
    assert "update" in checks["yt-dlp"].hint.lower()
    assert checks["JavaScript runtime"].status == "warn"
    assert "deno" in checks["JavaScript runtime"].hint.lower()
    assert checks["yt-dlp EJS"].status == "warn"
    assert "yt-dlp-ejs" in checks["yt-dlp EJS"].hint
    assert checks["Browser cookies"].status == "info"
    assert "off" in checks["Browser cookies"].detail.lower()


def test_doctor_does_not_claim_success_with_warnings(
    app_settings: AppSettings, offline_doctor: None
) -> None:
    text = doctor.run_doctor(app_settings).format_text()

    assert "Doctor is happy" not in text
    assert "warning" in text.lower()
    assert "fix" in text.lower()


def test_doctor_every_problem_has_a_one_line_fix(
    app_settings: AppSettings,
    monkeypatch: pytest.MonkeyPatch,
    offline_doctor: None,
) -> None:
    monkeypatch.setattr(doctor, "detect_js_runtime", lambda *args, **kwargs: None)
    monkeypatch.setattr(doctor, "ejs_available", lambda: False)

    report = doctor.run_doctor(app_settings)

    for check in report.checks:
        if check.status in {"warn", "fail"}:
            assert check.hint, f"{check.name} has no fix"
            assert "\n" not in check.hint
