# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Fuzz-style media edge cases: empty, corrupt, silent, audio-only, odd codecs.

Real ffmpeg is used to generate tiny fixtures so the probe and audio stages see
genuine container quirks. The module is skipped when ffmpeg is unavailable.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from video_t_research.errors import MediaError, ProbeError
from video_t_research.pipeline.audio import extract_audio
from video_t_research.pipeline.probe import parse_probe, probe_media
from video_t_research.utils.ffmpeg import discover_tools

pytestmark = pytest.mark.skipif(
    not discover_tools().ready, reason="ffmpeg and ffprobe are required for media fuzzing"
)


def _ffmpeg(*args: str) -> None:
    result = subprocess.run(
        [discover_tools().ffmpeg or "ffmpeg", "-hide_banner", "-nostdin", "-y", *args],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-800:]


def _no_audio_video(path: Path) -> Path:
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "color=c=black:s=160x120:d=2",
        "-an",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(path),
    )
    return path


def _audio_only(path: Path) -> Path:
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=440:duration=2",
        "-c:a",
        "libvorbis",
        str(path),
    )
    return path


def _odd_codecs(path: Path) -> Path:
    _ffmpeg(
        "-f",
        "lavfi",
        "-i",
        "testsrc=size=160x120:rate=5:duration=1",
        "-f",
        "lavfi",
        "-i",
        "sine=frequency=220:duration=1",
        "-c:v",
        "ffv1",
        "-c:a",
        "flac",
        str(path),
    )
    return path


def test_empty_and_corrupt_files_fail_cleanly(tmp_path: Path) -> None:
    empty = tmp_path / "empty.mp4"
    empty.write_bytes(b"")
    with pytest.raises(MediaError):
        probe_media(empty)

    corrupt = tmp_path / "corrupt.mp4"
    corrupt.write_bytes(b"\x00\x01not a real container" * 40)
    with pytest.raises(MediaError):
        probe_media(corrupt)

    truncated = tmp_path / "truncated.mp4"
    sample = Path(__file__).resolve().parents[2] / "samples" / "sample.mp4"
    if sample.is_file():
        truncated.write_bytes(sample.read_bytes()[:1024])
        with pytest.raises(MediaError):
            probe_media(truncated)


def test_probe_without_streams_is_a_probe_error() -> None:
    with pytest.raises(ProbeError, match="no audio or video"):
        parse_probe({"format": {"duration": "10.0"}}, filename="blank.mp4", size_bytes=0)


def test_no_audio_video_skips_transcription(tmp_path: Path) -> None:
    source = _no_audio_video(tmp_path / "silent.mp4")
    metadata = probe_media(source)
    assert metadata.has_video is True
    assert metadata.has_audio is False
    assert metadata.duration > 0
    assert any("No audio" in warning for warning in metadata.warnings)

    extraction = extract_audio(source, tmp_path / "audio", metadata)
    assert extraction.has_audio is False
    assert extraction.chunks == []
    assert extraction.warnings


def test_audio_only_ogg_is_probed_and_chunked(tmp_path: Path) -> None:
    source = _audio_only(tmp_path / "voice.ogg")
    metadata = probe_media(source)
    assert metadata.has_audio is True
    assert metadata.has_video is False
    assert metadata.audio_codec == "vorbis"

    extraction = extract_audio(source, tmp_path / "audio", metadata)
    assert extraction.has_audio is True
    assert extraction.chunks
    assert all((tmp_path / "audio" / chunk.path).is_file() for chunk in extraction.chunks)
    assert extraction.chunks[-1].end == pytest.approx(metadata.duration, abs=0.2)


def test_odd_codecs_are_probed_and_converted(tmp_path: Path) -> None:
    source = _odd_codecs(tmp_path / "odd.mkv")
    metadata = probe_media(source)
    assert metadata.has_audio is True
    assert metadata.has_video is True
    assert metadata.video_codec == "ffv1"
    assert metadata.audio_codec == "flac"

    extraction = extract_audio(source, tmp_path / "audio", metadata)
    assert extraction.has_audio is True
    assert extraction.chunks
    assert (tmp_path / "audio" / "audio.wav").is_file()
