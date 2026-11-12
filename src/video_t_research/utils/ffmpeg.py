# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Locating and invoking ffmpeg/ffprobe, with actionable install errors."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from video_t_research.errors import MediaError

FFMPEG_ENV = "VTR_FFMPEG"
FFPROBE_ENV = "VTR_FFPROBE"


@dataclass(frozen=True)
class ToolPaths:
    """Resolved media tool executables."""

    ffmpeg: str | None
    ffprobe: str | None

    @property
    def ready(self) -> bool:
        """Whether both tools were found."""
        return bool(self.ffmpeg and self.ffprobe)


def _candidate_paths(name: str) -> list[Path]:
    suffix = ".exe" if sys.platform == "win32" else ""
    candidates: list[Path] = []
    for root in (
        os.environ.get("LOCALAPPDATA"),
        os.environ.get("PROGRAMFILES"),
        os.environ.get("PROGRAMFILES(X86)"),
        r"C:\ffmpeg",
    ):
        if not root:
            continue
        base = Path(root)
        candidates.extend(
            [
                base / "ffmpeg" / "bin" / f"{name}{suffix}",
                base / "ffmpeg" / "bin" / f"{name}{suffix}",
            ]
        )
        winget = base / "Microsoft" / "WinGet" / "Packages"
        if winget.is_dir():
            try:
                for package in winget.glob("Gyan.FFmpeg*"):
                    candidates.extend(package.glob(f"**/bin/{name}{suffix}"))
            except OSError:
                pass
    return candidates


def find_tool(name: str, override_env: str | None = None) -> str | None:
    """Find ``ffmpeg``/``ffprobe`` via env, PATH, then known install folders."""
    if override_env:
        override = os.environ.get(override_env)
        if override:
            candidate = Path(override).expanduser()
            if candidate.is_dir():
                candidate = candidate / ("ffprobe.exe" if name == "ffprobe" else "ffmpeg.exe")
            if candidate.is_file():
                return str(candidate)
    from_path = shutil.which(name)
    if from_path:
        return from_path
    for candidate in _candidate_paths(name):
        if candidate.is_file():
            return str(candidate)
    return None


@lru_cache(maxsize=1)
def discover_tools() -> ToolPaths:
    """Return the discovered tools once per process."""
    return ToolPaths(
        ffmpeg=find_tool("ffmpeg", FFMPEG_ENV),
        ffprobe=find_tool("ffprobe", FFPROBE_ENV),
    )


def clear_tool_cache() -> None:
    """Clear discovery cache (used after installing ffmpeg)."""
    discover_tools.cache_clear()


def require_ffmpeg() -> str:
    """Return ffmpeg's path or raise a clear installation error."""
    path = discover_tools().ffmpeg
    if not path:
        raise MediaError(
            "ffmpeg was not found.",
            hint=(
                "Install it with `winget install Gyan.FFmpeg` (Windows), "
                "`brew install ffmpeg` (macOS), or `apt install ffmpeg` (Linux)."
            ),
        )
    return path


def require_ffprobe() -> str:
    """Return ffprobe's path or raise a clear installation error."""
    path = discover_tools().ffprobe
    if not path:
        raise MediaError(
            "ffprobe was not found.",
            hint="Install ffmpeg, which includes ffprobe.",
        )
    return path


def run_tool(
    args: list[str],
    *,
    timeout: float | None = None,
    check: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Run a media command without a shell and capture text output."""
    try:
        result = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
        )
    except FileNotFoundError as exc:
        raise MediaError(f"Command not found: {args[0]}") from exc
    except subprocess.TimeoutExpired as exc:
        raise MediaError(f"Media command timed out after {timeout}s: {Path(args[0]).name}") from exc
    if check and result.returncode != 0:
        detail = (result.stderr or result.stdout)[-800:].strip()
        raise MediaError(f"Media command failed ({result.returncode}): {detail}")
    return result


def run_ffmpeg(
    args: list[str], *, timeout: float | None = None, check: bool = True
) -> subprocess.CompletedProcess[str]:
    """Run ffmpeg with a pre-pended executable path."""
    return run_tool([require_ffmpeg(), *args], timeout=timeout, check=check)


def run_ffprobe(
    args: list[str], *, timeout: float | None = None, check: bool = True
) -> subprocess.CompletedProcess[str]:
    """Run ffprobe with a pre-pended executable path."""
    return run_tool([require_ffprobe(), *args], timeout=timeout, check=check)


def probe_json(path: Path, *, timeout: float = 60.0) -> dict[str, Any]:
    """Return ffprobe's JSON document for a media file."""
    result = run_ffprobe(
        [
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            "-show_chapters",
            str(path),
        ],
        timeout=timeout,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout)[-800:].strip()
        raise MediaError(
            f"ffprobe could not read {path.name!r}: {detail or 'unknown media error'}",
            hint="The file may be corrupt or not a supported media container.",
        )
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        raise MediaError(f"ffprobe returned invalid JSON for {path.name!r}.") from exc
    if not isinstance(payload, dict):
        raise MediaError(f"ffprobe returned an unexpected document for {path.name!r}.")
    return payload


def version_string(tool_path: str) -> str | None:
    """Return the first line of a tool's version output."""
    try:
        result = subprocess.run(
            [tool_path, "-version"],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    first = result.stdout.splitlines()[0] if result.stdout else None
    return first.strip() if first else None
