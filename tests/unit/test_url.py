# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""URL ingestion tests: direct downloads, redirects, and yt-dlp safety.

All HTTP traffic is served by an httpx MockTransport and every subprocess is a
stub, so these tests never touch the network or spawn a child process.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from video_t_research.errors import MediaError, OfflineModeError, ProviderUnavailable
from video_t_research.netguard import build_http_client as real_build_http_client
from video_t_research.pipeline import url as url_module
from video_t_research.pipeline.progress import ProgressEvent
from video_t_research.pipeline.url import (
    DownloadResult,
    _download_direct,
    _download_with_ytdlp,
    _looks_direct,
    _ytdlp_command,
    download_url,
)
from video_t_research.settings import AppSettings
from video_t_research.utils.ytdlp import JsRuntime

Handler = Callable[[httpx.Request], httpx.Response]


def _settings(
    tmp_path: Path, *, offline: bool = True, allow: list[str] | None = None
) -> AppSettings:
    return AppSettings(
        config_file=tmp_path / "config.json",
        data_dir=tmp_path / "data",
        offline=offline,
        allow_private_hosts=allow or [],
    )


def _patch_client(monkeypatch: pytest.MonkeyPatch, handler: Handler) -> None:
    def builder(settings: AppSettings, **kwargs: object) -> httpx.Client:
        kwargs.pop("headers", None)
        return real_build_http_client(settings, transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(url_module, "build_http_client", builder)


def test_looks_direct_accepts_media_suffixes() -> None:
    assert _looks_direct("https://example.com/clip.MP4")
    assert _looks_direct("https://example.com/clip.webm?token=1")
    assert _looks_direct("https://example.com/my%20clip.m4a")
    assert not _looks_direct("https://example.com/watch?v=abc")
    assert not _looks_direct("https://example.com/page.html")


def test_direct_download_writes_file_and_reports_progress(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200,
            content=b"abcdef",
            headers={"content-type": "video/mp4", "content-length": "6"},
        ),
    )
    (tmp_path / "media").mkdir()
    events: list[ProgressEvent] = []
    result = _download_direct(
        "http://127.0.0.1:8000/clip.mp4",
        tmp_path / "media",
        _settings(tmp_path, allow=["127.0.0.1"]),
        events.append,
    )

    assert isinstance(result, DownloadResult)
    assert result.path == tmp_path / "media" / "clip.mp4"
    assert result.path.read_bytes() == b"abcdef"
    assert result.size_bytes == 6
    assert result.source_url.endswith("clip.mp4")
    assert result.title == "clip.mp4"
    assert events[-1].fraction == 1.0
    assert any(event.detail.get("bytes_read") == 6 for event in events)


def test_direct_download_without_content_length(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200, content=b"x" * 10, headers={"content-type": "video/webm"}
        ),
    )
    (tmp_path / "media").mkdir()
    events: list[ProgressEvent] = []
    result = _download_direct(
        "http://127.0.0.1:8000/clip.webm",
        tmp_path / "media",
        _settings(tmp_path, allow=["127.0.0.1"]),
        events.append,
    )
    assert result.path.suffix == ".webm"
    assert result.path.stat().st_size == 10
    assert events[-1].detail.get("bytes_total") is None


def test_direct_download_follows_redirect(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/old.mp4":
            return httpx.Response(302, headers={"location": "/new.mp4"})
        return httpx.Response(200, content=b"data", headers={"content-type": "video/mp4"})

    _patch_client(monkeypatch, handler)
    (tmp_path / "media").mkdir()
    result = _download_direct(
        "http://127.0.0.1:8000/old.mp4",
        tmp_path / "media",
        _settings(tmp_path, allow=["127.0.0.1"]),
        None,
    )
    assert result.path.read_bytes() == b"data"


def test_direct_download_rejects_redirect_without_location(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, lambda _request: httpx.Response(302))
    with pytest.raises(MediaError, match="without a Location"):
        _download_direct(
            "http://127.0.0.1:8000/clip.mp4",
            tmp_path / "media",
            _settings(tmp_path, allow=["127.0.0.1"]),
            None,
        )


def test_direct_download_stops_after_too_many_redirects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(
        monkeypatch,
        lambda _request: httpx.Response(302, headers={"location": "/again.mp4"}),
    )
    with pytest.raises(MediaError, match="Too many redirects"):
        _download_direct(
            "http://127.0.0.1:8000/clip.mp4",
            tmp_path / "media",
            _settings(tmp_path, allow=["127.0.0.1"]),
            None,
        )


def test_direct_download_reports_http_and_html_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(monkeypatch, lambda _request: httpx.Response(404))
    with pytest.raises(MediaError, match="HTTP 404"):
        _download_direct(
            "http://127.0.0.1:8000/clip.mp4",
            tmp_path / "media",
            _settings(tmp_path, allow=["127.0.0.1"]),
            None,
        )

    _patch_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200, content=b"<html>", headers={"content-type": "text/html; charset=utf-8"}
        ),
    )
    with pytest.raises(MediaError, match="HTML page"):
        _download_direct(
            "http://127.0.0.1:8000/clip.mp4",
            tmp_path / "media",
            _settings(tmp_path, allow=["127.0.0.1"]),
            None,
        )


def test_direct_download_checks_free_disk_space(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(
        monkeypatch,
        lambda _request: httpx.Response(200, content=b"data", headers={"content-length": "4"}),
    )
    monkeypatch.setattr(url_module, "free_space_bytes", lambda _path: 0)
    with pytest.raises(MediaError, match="free disk space"):
        _download_direct(
            "http://127.0.0.1:8000/clip.mp4",
            tmp_path / "media",
            _settings(tmp_path, allow=["127.0.0.1"]),
            None,
        )


def test_direct_download_rejects_declared_size_over_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200, content=b"x" * 8, headers={"content-length": "8", "content-type": "video/mp4"}
        ),
    )
    settings = _settings(tmp_path, allow=["127.0.0.1"]).model_copy(update={"max_download_bytes": 4})
    with pytest.raises(MediaError, match="download cap"):
        _download_direct(
            "http://127.0.0.1:8000/clip.mp4",
            tmp_path / "media",
            settings,
            None,
        )
    assert not (tmp_path / "media" / "clip.mp4").exists()


def test_direct_download_stops_a_stream_that_exceeds_the_cap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No Content-Length: the cap must be enforced while bytes arrive, not only
    # from the declared size, or a chunked response can fill the disk.
    _patch_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200, content=b"y" * 4096, headers={"content-type": "video/mp4"}
        ),
    )
    settings = _settings(tmp_path, allow=["127.0.0.1"]).model_copy(
        update={"max_download_bytes": 1024}
    )
    (tmp_path / "media").mkdir()
    with pytest.raises(MediaError, match="download cap"):
        _download_direct(
            "http://127.0.0.1:8000/clip.mp4",
            tmp_path / "media",
            settings,
            None,
        )
    assert list((tmp_path / "media").glob("*")) == []


def test_direct_download_cap_is_configurable_from_the_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VTR_MAX_DOWNLOAD_BYTES", "1234")
    settings = url_module.AppSettings(
        config_file=tmp_path / "config.json",
        data_dir=tmp_path / "data",
        offline=False,
        allow_private_hosts=["127.0.0.1"],
    )
    assert settings.max_download_bytes == 1234


def test_direct_download_uses_safe_fallback_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_client(
        monkeypatch,
        lambda _request: httpx.Response(
            200, content=b"data", headers={"content-type": "video/mp4"}
        ),
    )
    (tmp_path / "media").mkdir()
    result = _download_direct(
        "http://127.0.0.1:8000/",
        tmp_path / "media",
        _settings(tmp_path, allow=["127.0.0.1"]),
        None,
    )
    assert result.path.name == "download.mp4"


def test_download_url_dispatches_direct_and_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def fake_direct(*_args: object, **_kwargs: object) -> DownloadResult:
        calls.append("direct")
        return DownloadResult(tmp_path / "a.mp4", "u", "a", 0)

    def fake_ytdlp(*_args: object, **_kwargs: object) -> DownloadResult:
        calls.append("ytdlp")
        return DownloadResult(tmp_path / "b.mp4", "u", "b", 0)

    monkeypatch.setattr(url_module, "check_ingest_url", lambda *_a, **_k: None)
    monkeypatch.setattr(url_module, "_download_direct", fake_direct)
    monkeypatch.setattr(url_module, "_download_with_ytdlp", fake_ytdlp)

    download_url("https://example.com/a.mp4", tmp_path, _settings(tmp_path))
    download_url("https://example.com/watch?v=1", tmp_path, _settings(tmp_path))
    assert calls == ["direct", "ytdlp"]


def test_download_url_rejects_offline_non_loopback(tmp_path: Path) -> None:
    with pytest.raises(OfflineModeError):
        download_url("https://example.com/a.mp4", tmp_path / "media", _settings(tmp_path))


class _FakeProcess:
    def __init__(self, lines: list[str], return_code: int) -> None:
        self.stderr = lines
        self._return_code = return_code

    def wait(self) -> int:
        return self._return_code


def _patch_popen(
    monkeypatch: pytest.MonkeyPatch, lines: list[str], return_code: int
) -> list[list[str]]:
    recorded: list[list[str]] = []

    def fake_popen(command: list[str], **_kwargs: object) -> _FakeProcess:
        recorded.append(command)
        return _FakeProcess(lines, return_code)

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    return recorded


def test_ytdlp_command_is_an_argument_list() -> None:
    command = _ytdlp_command("https://example.com/watch?v=1", Path("out"))
    assert command[:3] == [url_module.sys.executable, "-m", "yt_dlp"]
    assert "--ignore-config" in command
    assert "--no-playlist" in command
    assert "--" in command
    assert command[command.index("--") + 1] == "https://example.com/watch?v=1"
    assert command[-2] == "--"


def test_ytdlp_success_reports_progress_and_finds_media(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    media = tmp_path / "media" / "download.mp4"
    media.parent.mkdir(parents=True)
    media.write_bytes(b"media-bytes")
    recorded = _patch_popen(
        monkeypatch,
        ["[download]  50.0% of 10MiB", "[download] 100.0% of 10MiB"],
        0,
    )
    events: list[ProgressEvent] = []
    result = _download_with_ytdlp(
        "http://127.0.0.1:8000/watch?v=1",
        tmp_path / "media",
        _settings(tmp_path, allow=["127.0.0.1"]),
        events.append,
    )
    assert result.path == media
    assert result.title == "download"
    assert result.size_bytes == len(b"media-bytes")
    assert any(event.detail.get("percent") == "100.0" for event in events)
    assert recorded
    assert "--no-playlist" in recorded[0]


def test_ytdlp_offline_non_loopback_is_blocked(tmp_path: Path) -> None:
    with pytest.raises(OfflineModeError):
        _download_with_ytdlp(
            "https://example.com/watch?v=1",
            tmp_path / "media",
            _settings(tmp_path),
            None,
        )


def test_ytdlp_failure_includes_login_hint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_popen(monkeypatch, ["ERROR: Please sign in to continue"], 1)
    with pytest.raises(MediaError, match="sign in"):
        _download_with_ytdlp(
            "http://127.0.0.1:8000/watch?v=1",
            tmp_path / "media",
            _settings(tmp_path, allow=["127.0.0.1"]),
            None,
        )


def test_ytdlp_failure_without_media_and_missing_binary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_popen(monkeypatch, ["ERROR: unsupported URL"], 1)
    with pytest.raises(MediaError, match="could not download"):
        _download_with_ytdlp(
            "http://127.0.0.1:8000/watch?v=1",
            tmp_path / "media",
            _settings(tmp_path, allow=["127.0.0.1"]),
            None,
        )

    _patch_popen(monkeypatch, [], 0)
    with pytest.raises(MediaError, match="no media file"):
        _download_with_ytdlp(
            "http://127.0.0.1:8000/watch?v=2",
            tmp_path / "media",
            _settings(tmp_path, allow=["127.0.0.1"]),
            None,
        )

    def missing(*_args: object, **_kwargs: object) -> None:
        raise FileNotFoundError("yt-dlp")

    monkeypatch.setattr(subprocess, "Popen", missing)
    with pytest.raises(ProviderUnavailable, match="yt-dlp is not installed"):
        _download_with_ytdlp(
            "http://127.0.0.1:8000/watch?v=3",
            tmp_path / "media",
            _settings(tmp_path, allow=["127.0.0.1"]),
            None,
        )


def test_ytdlp_subprocess_does_not_receive_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    media = tmp_path / "media" / "download.mp4"
    media.parent.mkdir(parents=True)
    media.write_bytes(b"media-bytes")
    recorded: list[dict[str, object]] = []

    def fake_popen(_command: list[str], **kwargs: object) -> _FakeProcess:
        recorded.append(kwargs)
        return _FakeProcess([], 0)

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-should-not-leak")
    monkeypatch.setenv("VTR_SECRET_TOKEN", "also-secret")
    monkeypatch.setenv("PATH", url_module.os.environ.get("PATH", ""))
    _download_with_ytdlp(
        "http://127.0.0.1:8000/watch?v=1",
        tmp_path / "media",
        _settings(tmp_path, allow=["127.0.0.1"]),
        None,
    )
    assert recorded
    env = recorded[0]["env"]
    assert isinstance(env, dict)
    assert "OPENAI_API_KEY" not in env
    assert "VTR_SECRET_TOKEN" not in env
    assert env.get("PATH") == url_module.os.environ.get("PATH")


def test_ytdlp_command_passes_detected_runtime_and_cookies(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        url_module,
        "detect_js_runtime",
        lambda *args, **kwargs: JsRuntime("node", "/bin/node"),
    )
    settings = _settings(tmp_path).model_copy(
        update={"yt_dlp_cookies_from_browser": "firefox:default"}
    )

    command = _ytdlp_command("https://example.com/watch?v=1", tmp_path, settings)

    assert command[command.index("--js-runtimes") + 1] == "node"
    assert command[command.index("--cookies-from-browser") + 1] == "firefox:default"


def test_ytdlp_command_enforces_the_download_cap(tmp_path: Path) -> None:
    settings = _settings(tmp_path).model_copy(update={"max_download_bytes": 2048})

    command = _ytdlp_command("https://example.com/watch?v=1", tmp_path, settings)

    assert command[command.index("--max-filesize") + 1] == "2048"


def test_ytdlp_bot_check_is_explained_in_plain_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_popen(monkeypatch, ["ERROR: Sign in to confirm you're not a bot"], 1)

    with pytest.raises(MediaError) as caught:
        _download_with_ytdlp(
            "http://127.0.0.1:8000/watch?v=1",
            tmp_path / "media",
            _settings(tmp_path, allow=["127.0.0.1"]),
            None,
        )

    assert "bot check" in caught.value.message.lower()
    assert "deno" in (caught.value.hint or "").lower()


def test_ytdlp_cookie_spec_is_never_echoed_in_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _patch_popen(monkeypatch, ["ERROR: could not extract cookies from firefox:secret"], 1)
    settings = _settings(tmp_path, allow=["127.0.0.1"]).model_copy(
        update={"yt_dlp_cookies_from_browser": "firefox:secret"}
    )

    with pytest.raises(MediaError) as caught:
        _download_with_ytdlp(
            "http://127.0.0.1:8000/watch?v=1",
            tmp_path / "media",
            settings,
            None,
        )

    assert "firefox:secret" not in str(caught.value)
