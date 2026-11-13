# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Environment diagnostics and model installation helpers.

``doctor`` is deliberately useful on a machine with no Ollama: it explains what
is missing, recommends a profile from detected hardware, and prints the exact
commands needed next. It makes no cloud requests.
"""

from __future__ import annotations

import importlib.util
import json
import platform
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from typing import Literal

import httpx

from video_t_research import __version__
from video_t_research.errors import OfflineModeError, ProviderUnavailable
from video_t_research.hardware import (
    HardwareInfo,
    ResolvedProfile,
    detect_hardware,
    load_profiles,
    resolve_profile,
)
from video_t_research.netguard import build_http_client
from video_t_research.providers.ollama import (
    list_installed_models,
    ollama_unreachable_hint,
)
from video_t_research.providers.registry import base_url_for
from video_t_research.settings import AppSettings, Profile
from video_t_research.utils.ffmpeg import discover_tools, version_string

CheckStatus = Literal["ok", "warn", "fail", "info"]


@dataclass
class Check:
    """One diagnostic check."""

    name: str
    status: CheckStatus
    detail: str
    hint: str = ""

    @property
    def symbol(self) -> str:
        """Plain-text status marker (no ANSI, logs stay clean)."""
        return {"ok": "[ok]  ", "warn": "[warn]", "fail": "[fail]", "info": "[info]"}[self.status]


@dataclass
class DoctorReport:
    """Complete machine-readable diagnostic report."""

    version: str
    python: str
    platform: str
    offline: bool
    hardware: dict[str, object]
    requested_profile: str
    recommended_profile: str
    active_profile: str
    profile_reason: str
    checks: list[Check] = field(default_factory=list)
    pull_commands: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        """Serialise the report for ``--json``."""
        payload = asdict(self)
        payload["checks"] = [asdict(check) for check in self.checks]
        return payload

    def format_text(self) -> str:
        """Return a human-readable diagnostic summary."""
        lines = [
            f"Video-T-Research doctor ({self.version})",
            f"Python {self.python} | {self.platform} | offline={'on' if self.offline else 'off'}",
            "",
        ]
        width = max((len(check.name) for check in self.checks), default=10)
        for check in self.checks:
            lines.append(f"  {check.symbol} {check.name.ljust(width)}  {check.detail}")
            if check.hint:
                lines.append(f"         {' ' * width}  -> {check.hint}")
        lines.extend(
            [
                "",
                f"Profile: {self.active_profile} "
                f"(recommended {self.recommended_profile}; requested {self.requested_profile})",
                f"  {self.profile_reason}",
            ]
        )
        if self.warnings:
            lines.append("")
            lines.extend(f"  ! {warning}" for warning in self.warnings)
        if self.pull_commands:
            lines.extend(["", "Next steps - install the recommended local models:"])
            lines.extend(f"  {command}" for command in self.pull_commands)
        if self.failures:
            lines.extend(["", "Doctor found blocking problems. Fix the [fail] items above."])
        else:
            lines.extend(["", "Doctor is happy. Media tools and local model setup look usable."])
        return "\n".join(lines)


def _find_ollama() -> str | None:
    return shutil.which("ollama")


def _yt_dlp_version() -> str | None:
    try:
        from yt_dlp.version import __version__ as ytdlp_version

        return str(ytdlp_version)
    except ImportError:
        return None


def _ollama_reachable(settings: AppSettings, base_url: str) -> tuple[bool, list[str]]:
    """Check Ollama through the offline guard, never with a bare HTTP call."""
    try:
        with build_http_client(settings, timeout=2.0) as client:
            response = client.get(f"{base_url.rstrip('/')}/api/tags")
            response.raise_for_status()
    except (httpx.HTTPError, OfflineModeError):
        return False, []
    return True, list_installed_models(base_url, settings=settings)


def _model_present(model: str, installed: list[str]) -> bool:
    target = model if ":" in model else f"{model}:latest"
    for name in installed:
        candidate = name if ":" in name else f"{name}:latest"
        if candidate == target:
            return True
    # Ollama accepts the untagged name for the latest tag.
    return model in installed or f"{model}:latest" in installed


def _profile_models(resolved: ResolvedProfile) -> dict[str, str]:
    spec = resolved.spec
    return {
        "STT": f"faster-whisper {spec.stt_model}",
        "Vision": spec.vision_model,
        "Reasoning": spec.reasoning_model,
        "Embedding": spec.embedding_model,
    }


def run_doctor(settings: AppSettings, *, profile: Profile | None = None) -> DoctorReport:
    """Run all local diagnostics without any cloud calls."""
    tools = discover_tools()
    hardware: HardwareInfo = detect_hardware()
    requested = profile or settings.profile
    resolved = resolve_profile(requested, hardware, load_profiles())
    checks: list[Check] = []

    checks.append(
        Check(
            "Python",
            "ok" if sys.version_info >= (3, 11) else "fail",
            platform.python_version(),
            "" if sys.version_info >= (3, 11) else "Video-T-Research requires Python 3.11+.",
        )
    )

    if tools.ffmpeg:
        checks.append(Check("ffmpeg", "ok", version_string(tools.ffmpeg) or tools.ffmpeg))
    else:
        checks.append(
            Check(
                "ffmpeg",
                "fail",
                "not found",
                "Install with `winget install Gyan.FFmpeg` or your package manager.",
            )
        )
    if tools.ffprobe:
        checks.append(Check("ffprobe", "ok", version_string(tools.ffprobe) or tools.ffprobe))
    else:
        checks.append(Check("ffprobe", "fail", "not found", "ffprobe ships with ffmpeg."))

    ytdlp = _yt_dlp_version()
    checks.append(
        Check(
            "yt-dlp",
            "ok" if ytdlp else "warn",
            ytdlp or "not installed",
            "" if ytdlp else "URL ingest is unavailable; reinstall the package.",
        )
    )

    ollama_path = _find_ollama()
    ollama_url = base_url_for(settings, "ollama") or "http://127.0.0.1:11434"
    reachable, installed = _ollama_reachable(settings, ollama_url)
    if reachable:
        checks.append(
            Check(
                "Ollama",
                "ok",
                f"running at {ollama_url} | {len(installed)} model(s) installed",
            )
        )
    else:
        detail = f"not reachable at {ollama_url}"
        if not ollama_path:
            detail = "not installed"
        checks.append(
            Check(
                "Ollama",
                "warn",
                detail,
                ollama_unreachable_hint(ollama_url),
            )
        )

    gpu_detail = "CPU only"
    if hardware.gpu_names:
        memory = hardware.vram_gb or hardware.unified_memory_gb or 0.0
        gpu_detail = f"{', '.join(hardware.gpu_names)} | {memory:.0f} GB usable memory"
    checks.append(
        Check(
            "Hardware",
            "ok",
            f"{hardware.cpu_cores} CPU cores | {hardware.ram_gb:.0f} GB RAM | {gpu_detail}",
        )
    )
    checks.append(
        Check(
            "Profile",
            "ok" if not resolved.warnings else "warn",
            f"{resolved.profile.value} ({resolved.reason})",
            " ".join(resolved.warnings),
        )
    )

    models = _profile_models(resolved)
    if importlib.util.find_spec("faster_whisper") is None:
        checks.append(
            Check(
                "Speech model",
                "warn",
                "faster-whisper not installed",
                "Install with `uv sync --extra stt` (or pip install faster-whisper).",
            )
        )
    else:
        checks.append(Check("Speech model", "ok", models["STT"]))

    for label in ("Vision", "Reasoning", "Embedding"):
        model = models[label]
        if reachable and _model_present(model, installed):
            checks.append(Check(f"{label} model", "ok", model))
        elif reachable:
            checks.append(
                Check(
                    f"{label} model",
                    "warn",
                    f"{model} is not pulled",
                    f"Run: ollama pull {model}",
                )
            )
        else:
            checks.append(
                Check(
                    f"{label} model",
                    "info",
                    f"{model} (Ollama offline)",
                    "Start Ollama after installing the models.",
                )
            )

    pull_models = [
        models[label]
        for label in ("Vision", "Reasoning", "Embedding")
        if not (reachable and _model_present(models[label], installed))
    ]
    pull_commands = [f"ollama pull {model}" for model in pull_models]
    if not ollama_path:
        pull_commands.insert(0, "winget install Ollama.Ollama   # or https://ollama.com/download")

    report = DoctorReport(
        version=__version__,
        python=platform.python_version(),
        platform=f"{platform.system()} {platform.release()} ({platform.machine()})",
        offline=settings.offline,
        hardware=hardware.to_dict(),
        requested_profile=requested.value,
        recommended_profile=resolved.recommended.value,
        active_profile=resolved.profile.value,
        profile_reason=resolved.reason,
        checks=checks,
        pull_commands=pull_commands,
        warnings=list(resolved.warnings) + list(hardware.notes),
        failures=[check.name for check in checks if check.status == "fail"],
    )
    return report


def pull_profile_models(
    settings: AppSettings,
    *,
    profile: Profile | None = None,
    progress: bool = True,
) -> list[str]:
    """Pull every Ollama model recommended for a profile."""
    resolved = resolve_profile(profile or settings.profile)
    models = _profile_models(resolved)
    executable = _find_ollama()
    if not executable:
        raise ProviderUnavailable(
            "Ollama is not installed, so models cannot be pulled.",
            hint="Install Ollama from https://ollama.com/download, then rerun this command.",
        )
    installed = list_installed_models(base_url_for(settings, "ollama") or "http://127.0.0.1:11434")
    pulled: list[str] = []
    for label in ("Vision", "Reasoning", "Embedding"):
        model = models[label]
        if _model_present(model, installed):
            if progress:
                print(f"  [ok]   {label}: {model} already installed")
            continue
        if progress:
            print(f"  [pull] {label}: {model}")
        result = subprocess.run(
            [executable, "pull", model],
            check=False,
            text=True,
        )
        if result.returncode != 0:
            raise ProviderUnavailable(
                f"`ollama pull {model}` failed with exit code {result.returncode}.",
                hint="Check that Ollama is running and the model tag exists.",
            )
        pulled.append(model)
        if progress:
            print(f"  [ok]   {label}: {model}")
    if progress and not pulled:
        print("All recommended models are already installed.")
    return pulled


def report_json(report: DoctorReport) -> str:
    """Serialise doctor output as stable JSON."""
    return json.dumps(report.to_dict(), indent=2, ensure_ascii=False)
