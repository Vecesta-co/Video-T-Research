# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""URL ingestion with SSRF checks and subprocess-safe yt-dlp.

Only ``http`` and ``https`` are accepted. Private, loopback, link-local, and
special-use addresses are rejected unless explicitly allow-listed. yt-dlp runs
from an argument list with no shell, no user config, and no playlist expansion.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import httpx

from video_t_research.errors import MediaError, ProviderUnavailable
from video_t_research.netguard import build_http_client, check_ingest_url, is_loopback_host
from video_t_research.pipeline.progress import ProgressCallback, emit
from video_t_research.settings import AppSettings
from video_t_research.utils.paths import ensure_dir, free_space_bytes, safe_filename
from video_t_research.utils.ytdlp import (
    classify_failure,
    cookie_arguments,
    detect_js_runtime,
    js_runtime_arguments,
    redact_cookie_spec,
    ytdlp_version,
)

MEDIA_SUFFIXES = {
    ".mp4",
    ".m4v",
    ".mov",
    ".mkv",
    ".webm",
    ".avi",
    ".mpg",
    ".mpeg",
    ".ts",
    ".m3u8",
    ".mp3",
    ".m4a",
    ".wav",
    ".flac",
    ".aac",
    ".ogg",
    ".opus",
}
MAX_REDIRECTS = 5
_CHUNK = 1024 * 1024
_PROGRESS = re.compile(r"\[download\]\s+(\d{1,3}(?:\.\d+)?)%")
_SENSITIVE_ENV = re.compile(r"(?i)(^VTR_|_API_KEY$|_TOKEN$|_SECRET$|_PASSWORD$)")


def _subprocess_env() -> dict[str, str]:
    """Copy the environment without API keys or app secrets.

    yt-dlp needs PATH and locale, not the user's provider credentials. Passing a
    scrubbed environment keeps keys out of third-party process memory and out of
    any child process that echoes its environment.
    """
    return {name: value for name, value in os.environ.items() if not _SENSITIVE_ENV.search(name)}


@dataclass(frozen=True)
class DownloadResult:
    """Downloaded media and provenance metadata."""

    path: Path
    source_url: str
    title: str
    size_bytes: int


def _looks_direct(url: str) -> bool:
    return Path(unquote(urlsplit(url).path)).suffix.lower() in MEDIA_SUFFIXES


def download_url(
    url: str,
    destination_dir: Path,
    settings: AppSettings,
    *,
    progress: ProgressCallback | None = None,
) -> DownloadResult:
    """Download a direct media URL or a page supported by yt-dlp."""
    check_ingest_url(url, settings)
    ensure_dir(destination_dir)
    if _looks_direct(url):
        return _download_direct(url, destination_dir, settings, progress)
    return _download_with_ytdlp(url, destination_dir, settings, progress)


def _download_direct(
    url: str,
    destination_dir: Path,
    settings: AppSettings,
    progress: ProgressCallback | None,
) -> DownloadResult:
    filename = safe_filename(
        unquote(Path(urlsplit(url).path).name) or "download.mp4",
        fallback="download.mp4",
    )
    destination = destination_dir / filename
    current = url
    headers = {"Accept": "*/*"}
    emit(progress, "ingest", 0.02, "Contacting media host")
    with build_http_client(settings, timeout=60.0, headers=headers, pin_hosts=True) as client:
        for _redirect in range(MAX_REDIRECTS + 1):
            check_ingest_url(current, settings)
            response = client.send(httpx.Request("GET", current), stream=True)
            try:
                if response.status_code in {301, 302, 303, 307, 308}:
                    location = response.headers.get("location")
                    if not location:
                        raise MediaError("Media host redirected without a Location header.")
                    current = urljoin(current, location)
                    continue
                if response.status_code >= 400:
                    raise MediaError(
                        f"Media download failed with HTTP {response.status_code}.",
                        hint="Check that the URL is public and still available.",
                    )
                content_type = (
                    response.headers.get("content-type", "").split(";")[0].strip().lower()
                )
                if content_type.startswith("text/html"):
                    raise MediaError(
                        "The URL returned an HTML page instead of a media stream.",
                        hint="Use the page URL (yt-dlp handles it) or a direct media file URL.",
                    )
                total = int(response.headers.get("content-length", "0") or 0)
                cap = settings.max_download_bytes
                if total and total > cap:
                    raise MediaError(
                        f"The download is {total} bytes, above the {cap} byte download cap.",
                        hint=(
                            "Download the file yourself and upload it, or raise "
                            "VTR_MAX_DOWNLOAD_BYTES for this install."
                        ),
                    )
                if total and free_space_bytes(destination_dir) < total + (64 * 1024 * 1024):
                    raise MediaError("Not enough free disk space to download this media.")
                temp_path = destination.with_suffix(destination.suffix + ".part")
                received = 0
                try:
                    with temp_path.open("wb") as handle:
                        for block in response.iter_bytes(_CHUNK):
                            received += len(block)
                            if received > cap:
                                raise MediaError(
                                    f"The download passed the {cap} byte download cap.",
                                    hint=(
                                        "A server that omits Content-Length can still stream "
                                        "more than the cap; download the file yourself and "
                                        "upload it, or raise VTR_MAX_DOWNLOAD_BYTES."
                                    ),
                                )
                            handle.write(block)
                            if total:
                                fraction = 0.05 + 0.9 * (received / total)
                            else:
                                fraction = min(0.95, received / (50 * 1024 * 1024))
                            emit(
                                progress,
                                "ingest",
                                fraction,
                                "Downloading media",
                                detail={"bytes_read": received, "bytes_total": total or None},
                            )
                except BaseException:
                    temp_path.unlink(missing_ok=True)
                    raise
                temp_path.replace(destination)
                emit(progress, "ingest", 1.0, "Download complete")
                return DownloadResult(
                    path=destination,
                    source_url=url,
                    title=filename,
                    size_bytes=received,
                )
            finally:
                response.close()
    raise MediaError("Too many redirects while downloading media.")


def _ytdlp_command(
    url: str, destination_dir: Path, settings: AppSettings | None = None
) -> list[str]:
    command = [
        sys.executable,
        "-m",
        "yt_dlp",
        "--ignore-config",
        "--no-playlist",
        "--no-warnings",
        "--newline",
        "--continue",
        "--restrict-filenames",
    ]
    if settings is not None:
        runtime = detect_js_runtime(settings.yt_dlp_js_runtime)
        command.extend(js_runtime_arguments(runtime))
        command.extend(cookie_arguments(settings))
        command.extend(["--max-filesize", str(settings.max_download_bytes)])
    command.extend(
        [
            "--output",
            str(destination_dir / "download.%(ext)s"),
            "--",
            url,
        ]
    )
    return command


def _download_with_ytdlp(
    url: str,
    destination_dir: Path,
    settings: AppSettings,
    progress: ProgressCallback | None,
) -> DownloadResult:
    hostname = urlsplit(url).hostname
    if settings.offline and not is_loopback_host(hostname):
        from video_t_research.errors import OfflineModeError

        raise OfflineModeError(hostname or "unknown host")
    if is_loopback_host(hostname):
        # check_ingest_url already blocks loopback unless allow-listed.
        emit(progress, "ingest", 0.05, "Downloading from an allow-listed local host")
    if ytdlp_version() is None:
        raise ProviderUnavailable(
            "yt-dlp is not installed.",
            hint="Install it with `uv sync` or `pip install yt-dlp`.",
        )
    command = _ytdlp_command(url, destination_dir, settings)
    emit(progress, "ingest", 0.02, "Inspecting URL with yt-dlp")
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_subprocess_env(),
        )
    except FileNotFoundError as exc:
        raise ProviderUnavailable(
            "yt-dlp is not installed.",
            hint="Install it with `uv sync` or `pip install yt-dlp`.",
        ) from exc
    lines: list[str] = []
    assert process.stderr is not None
    for line in process.stderr:
        lines.append(line.rstrip())
        if len(lines) > 200:
            lines.pop(0)
        match = _PROGRESS.search(line)
        if match:
            percentage = float(match.group(1)) / 100.0
            emit(
                progress,
                "ingest",
                0.05 + 0.9 * min(1.0, percentage),
                "Downloading media",
                detail={"percent": match.group(1)},
            )
    return_code = process.wait()
    if return_code != 0:
        detail = redact_cookie_spec(" | ".join(lines[-5:])[-800:], settings)
        explanation = classify_failure(detail)
        raise MediaError(explanation.message, hint=explanation.hint)

    candidates = sorted(
        destination_dir.glob("download.*"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    media = next((path for path in candidates if not path.name.endswith(".part")), None)
    if media is None:
        raise MediaError("yt-dlp reported success but produced no media file.")
    emit(progress, "ingest", 1.0, "Download complete")
    return DownloadResult(
        path=media,
        source_url=url,
        title=media.stem,
        size_bytes=media.stat().st_size,
    )
