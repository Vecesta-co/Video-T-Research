# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""yt-dlp capability detection and plain-language failure mapping.

Recent yt-dlp releases need an external JavaScript runtime for some YouTube
formats (Deno is enabled by default; Node, Bun, and QuickJS are supported) and
the optional ``yt-dlp-ejs`` component. YouTube can still demand a sign-in or
return a bot check. This module keeps those requirements in one place so
``doctor`` and URL ingest agree on what is missing and what to do next.

Nothing here reads cookie contents. The browser-cookie option is a spec string
(``firefox`` or ``chrome:Profile``) that is passed straight to yt-dlp; it is
never logged, copied, or persisted outside the user config file.
"""

from __future__ import annotations

import importlib.util
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as package_version

from video_t_research.settings import AppSettings

#: yt-dlp enables Deno by default. The order below is the recommended fallback.
JS_RUNTIMES: tuple[str, ...] = ("deno", "node", "bun", "qjs")

_RUNTIME_BINARIES: dict[str, tuple[str, ...]] = {
    "deno": ("deno",),
    "node": ("node", "nodejs"),
    "bun": ("bun",),
    "qjs": ("qjs", "quickjs"),
}

#: The version shipped in pyproject.toml. Older versions are warned about.
MINIMUM_YTDLP_VERSION = "2024.12.13"

_COOKIE_SPEC = re.compile(
    r"^(chrome|chromium|edge|firefox|safari|brave|opera|vivaldi|whale)"
    r"(?::[^:\s]+)?(?:::[^:\s]+)?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class JsRuntime:
    """A JavaScript runtime yt-dlp can use."""

    name: str
    path: str


@dataclass(frozen=True)
class FailureExplanation:
    """A plain-language failure and the next action."""

    message: str
    hint: str


def detect_js_runtime(
    preferred: str = "auto",
    *,
    which: Callable[[str], str | None] = shutil.which,
) -> JsRuntime | None:
    """Return the first usable JavaScript runtime, honouring an explicit choice."""
    choice = (preferred or "auto").strip().lower()
    order = (
        (choice, *[name for name in JS_RUNTIMES if name != choice])
        if choice in JS_RUNTIMES
        else JS_RUNTIMES
    )
    if choice in {"none", "off", "disabled"}:
        return None
    for name in order:
        for binary in _RUNTIME_BINARIES[name]:
            path = which(binary)
            if path:
                return JsRuntime(name=name, path=path)
    return None


def ytdlp_version() -> str | None:
    """Return the installed yt-dlp version without importing its heavy modules."""
    try:
        return package_version("yt-dlp")
    except PackageNotFoundError:
        return None


def ejs_available() -> bool:
    """Return whether the optional ``yt-dlp-ejs`` component is installed."""
    return importlib.util.find_spec("yt_dlp_ejs") is not None


def version_is_old(version: str | None, minimum: str = MINIMUM_YTDLP_VERSION) -> bool:
    """Compare dotted calendar versions; unparseable versions are not called old."""
    if not version:
        return False

    def parts(value: str) -> tuple[int, ...] | None:
        try:
            return tuple(int(piece) for piece in value.split(".")[:3])
        except ValueError:
            return None

    current = parts(version)
    floor = parts(minimum)
    if current is None or floor is None:
        return False
    return current < floor


def validate_cookie_spec(value: str | None) -> str | None:
    """Normalise and validate a yt-dlp browser-cookie spec.

    yt-dlp accepts ``BROWSER[:PROFILE][::KEYRING]``. Rejecting anything else
    keeps a typo from turning into a confusing subprocess error and makes it
    obvious that this is a selector, not cookie data.
    """
    if value is None:
        return None
    cleaned = value.strip()
    if not cleaned:
        return None
    if not _COOKIE_SPEC.fullmatch(cleaned):
        raise ValueError(
            "Browser cookies must look like 'firefox', 'chrome:Default', or "
            "'chrome::keyring'; see `yt-dlp --help` for the browser list."
        )
    return cleaned


def cookie_arguments(settings: AppSettings) -> list[str]:
    """Return the opt-in yt-dlp cookie arguments (empty by default)."""
    spec = validate_cookie_spec(settings.yt_dlp_cookies_from_browser)
    if not spec:
        return []
    return ["--cookies-from-browser", spec]


def js_runtime_arguments(runtime: JsRuntime | None) -> list[str]:
    """Return explicit ``--js-runtimes`` arguments for a detected runtime."""
    if runtime is None:
        return []
    return ["--js-runtimes", runtime.name]


def redact_cookie_spec(text: str, settings: AppSettings) -> str:
    """Remove the configured cookie selector from third-party output."""
    spec = validate_cookie_spec(settings.yt_dlp_cookies_from_browser)
    if spec and spec in text:
        return text.replace(spec, "[browser cookies]")
    return text


def _install_hint(tool: str) -> str:
    """Return a one-line, platform-appropriate install command."""
    import platform

    system = platform.system()
    if tool == "deno":
        if system == "Windows":
            return "Install with `winget install DenoLand.Deno`, then reopen the terminal."
        if system == "Darwin":
            return "Install with `brew install deno`, then reopen the terminal."
        return (
            "Install with `curl -fsSL https://deno.land/install.sh | sh`, then reopen the terminal."
        )
    if tool == "node":
        if system == "Windows":
            return (
                "Install Node.js with `winget install OpenJS.NodeJS.LTS`, then reopen the terminal."
            )
        if system == "Darwin":
            return "Install Node.js with `brew install node`, then reopen the terminal."
        return "Install Node.js with your package manager, then reopen the terminal."
    return "Install Deno from https://deno.com and reopen the terminal."


def classify_failure(output: str) -> FailureExplanation:
    """Map yt-dlp stderr to a plain-language message and a next action."""
    text = (output or "").lower()

    if any(
        phrase in text
        for phrase in (
            "not a bot",
            "bot check",
            "confirm you're not a bot",
            "confirm you are not a bot",
        )
    ):
        return FailureExplanation(
            "YouTube asked for a bot check, so the download stopped.",
            "Update yt-dlp, install Deno plus yt-dlp-ejs, or enable opt-in browser "
            "cookies in Settings. You can also download the file yourself and upload it.",
        )
    if "javascript runtime" in text or "yt-dlp-ejs" in text or " ejs" in text:
        return FailureExplanation(
            "yt-dlp needs a JavaScript runtime for this site.",
            "Install Deno (recommended) or Node, then install yt-dlp-ejs with "
            "`uv pip install yt-dlp-ejs`.",
        )
    if "private video" in text or "this video is private" in text:
        return FailureExplanation(
            "This video is private.",
            "Use a video you can access, or download it yourself and upload the file.",
        )
    if "age" in text and "restrict" in text:
        return FailureExplanation(
            "This video is age-restricted.",
            "Sign in with an account that can view it and enable opt-in browser cookies, "
            "or download it yourself and upload the file.",
        )
    if any(phrase in text for phrase in ("sign in", "login", "log in", "authentication")):
        return FailureExplanation(
            "This site needs you to sign in before it will serve the video.",
            "Enable opt-in browser cookies in Settings, or download the file yourself "
            "and upload it. Video-T-Research does not bypass logins.",
        )
    if any(
        phrase in text
        for phrase in (
            "not available in your country",
            "not made this video available in your country",
            "geo",
            "region",
            "blocked it in your country",
        )
    ):
        return FailureExplanation(
            "This video is region-blocked.",
            "Use a source that is available in your region, or download the file "
            "yourself and upload it.",
        )
    if any(
        phrase in text
        for phrase in (
            "video unavailable",
            "has been removed",
            "does not exist",
            "http error 404",
            "not found",
        )
    ):
        return FailureExplanation(
            "This video is unavailable or has been removed.",
            "Check the URL in a browser, or download the file yourself and upload it.",
        )
    if "file is larger than" in text or "max-filesize" in text:
        return FailureExplanation(
            "The download is larger than the configured size cap.",
            "Raise VTR_MAX_DOWNLOAD_BYTES, or download the file yourself and upload it.",
        )
    if any(
        phrase in text
        for phrase in (
            "timed out",
            "timeout",
            "connection",
            "network",
            "temporary failure",
            "getaddrinfo",
            "unable to download webpage",
            "ssl",
            "proxy",
        )
    ):
        return FailureExplanation(
            "The network request failed.",
            "Check your connection, proxy, and firewall, then retry. You can also "
            "download the file yourself and upload it.",
        )
    if "unsupported url" in text or "no suitable" in text:
        return FailureExplanation(
            "yt-dlp could not download this URL: unsupported site.",
            "Use a public page or a direct media URL, or download the file yourself and upload it.",
        )
    if "requested format is not available" in text or "format not available" in text:
        return FailureExplanation(
            "The requested video format is no longer available.",
            "Update yt-dlp with `uv pip install -U yt-dlp`, then retry.",
        )
    return FailureExplanation(
        "yt-dlp could not download this URL.",
        "Update yt-dlp, check that the URL is public, and confirm you have the right "
        "to process it. You can also download the file yourself and upload it.",
    )
