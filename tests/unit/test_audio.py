# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Audio extraction, chunk planning, and WAV edge-case tests."""

from __future__ import annotations

import itertools
import math
import struct
import wave
from pathlib import Path
from subprocess import CompletedProcess

import numpy as np
import pytest

from video_t_research.errors import MediaError
from video_t_research.pipeline import audio as audio_module
from video_t_research.pipeline.audio import (
    SAMPLE_RATE,
    _choose_cut,
    _plan_chunks,
    _window_rms,
    _write_wav_range,
    chunk_wav,
    extract_audio,
    write_audio_manifest,
)
from video_t_research.pipeline.probe import MediaMetadata


def _wav(path: Path, seconds: float, *, channels: int = 1, width: int = 2) -> Path:
    frames = int(seconds * SAMPLE_RATE)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(width)
        handle.setframerate(SAMPLE_RATE)
        if width == 2:
            payload = b"".join(
                struct.pack("<h", int(8000 * math.sin(index / 20.0))) for index in range(frames)
            )
        else:
            payload = bytes(frames)
        handle.writeframes(payload)
    return path


def _metadata(**updates: object) -> MediaMetadata:
    values: dict[str, object] = {
        "filename": "clip.mp4",
        "size_bytes": 100,
        "duration": 5.0,
        "has_audio": True,
        "has_video": True,
    }
    values.update(updates)
    return MediaMetadata.model_validate(values)


def test_extract_audio_without_stream_skips_ffmpeg(tmp_path: Path) -> None:
    extraction = extract_audio(
        tmp_path / "missing.mp4",
        tmp_path / "audio",
        _metadata(has_audio=False),
    )
    assert extraction.has_audio is False
    assert extraction.chunks == []
    assert extraction.warnings


def test_extract_audio_reports_ffmpeg_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        audio_module,
        "run_ffmpeg",
        lambda *_args, **_kwargs: CompletedProcess([], 1, stdout="", stderr="bad audio"),
    )
    with pytest.raises(MediaError, match="bad audio"):
        extract_audio(tmp_path / "clip.mp4", tmp_path / "audio", _metadata())


def test_chunk_wav_rejects_empty_and_wrong_format(tmp_path: Path) -> None:
    empty = _wav(tmp_path / "empty.wav", 0.0)
    assert chunk_wav(empty, tmp_path / "out") == []

    stereo = _wav(tmp_path / "stereo.wav", 1.0, channels=2)
    with pytest.raises(MediaError, match="16-bit mono"):
        chunk_wav(stereo, tmp_path / "out")

    narrow = _wav(tmp_path / "narrow.wav", 1.0, width=1)
    with pytest.raises(MediaError, match="16-bit mono"):
        chunk_wav(narrow, tmp_path / "out")


def test_chunk_wav_writes_one_chunk_for_short_audio(tmp_path: Path) -> None:
    source = _wav(tmp_path / "short.wav", 2.0)
    chunks = chunk_wav(source, tmp_path / "out")
    assert len(chunks) == 1
    assert chunks[0].start == 0.0
    assert chunks[0].end == pytest.approx(2.0, abs=0.01)
    assert (tmp_path / "out" / chunks[0].path).is_file()
    manifest = write_audio_manifest(
        tmp_path / "out",
        audio_module.AudioExtraction(has_audio=True, wav_path="audio.wav", chunks=chunks),
    )
    assert manifest.is_file()


def test_chunk_wav_uses_overlap_for_long_audio(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(audio_module, "CHUNK_TARGET_SECONDS", 10.0)
    monkeypatch.setattr(audio_module, "MIN_CHUNK_SECONDS", 1.0)
    source = _wav(tmp_path / "long.wav", 45.0)
    chunks = chunk_wav(source, tmp_path / "out")
    assert len(chunks) > 1
    assert chunks[0].start == 0.0
    assert chunks[-1].end == pytest.approx(45.0, abs=0.01)
    for previous, current in itertools.pairwise(chunks):
        assert current.start <= previous.end
        assert current.start >= previous.end - audio_module.CHUNK_OVERLAP_SECONDS - 1e-6


def test_window_rms_handles_blocks_and_tail(tmp_path: Path) -> None:
    source = _wav(tmp_path / "tone.wav", 0.35)
    values = _window_rms(source, SAMPLE_RATE)
    assert len(values) >= 3
    assert all(value >= 0 for value in values)


def test_plan_chunks_handles_empty_and_silent_rms() -> None:
    assert _plan_chunks(10.0, np.asarray([], dtype=np.float32))[0].end == 10.0
    plans = _plan_chunks(1800.0, np.asarray([], dtype=np.float32))
    assert plans[0].start == 0.0
    assert plans[-1].end == 1800.0

    silent = np.zeros(20_000, dtype=np.float32)
    plans = _plan_chunks(1800.0, silent)
    assert plans[0].start == 0.0
    assert plans[-1].end == 1800.0


def test_choose_cut_prefers_quiet_and_falls_back() -> None:
    rms = np.ones(2000, dtype=np.float32)
    rms[6000:6010] = 0.0001
    cut = _choose_cut(600.0, 1200.0, rms)
    assert 510.0 <= cut <= 690.0

    assert _choose_cut(600.0, 1200.0, np.asarray([], dtype=np.float32)) == 600.0
    assert _choose_cut(600.0, 1200.0, np.ones(10, dtype=np.float32)) == 600.0

    flat = np.ones(20_000, dtype=np.float32)
    assert 510.0 <= _choose_cut(600.0, 1200.0, flat) <= 690.0


def test_write_wav_range_clamps_to_file(tmp_path: Path) -> None:
    source = _wav(tmp_path / "source.wav", 1.0)
    destination = tmp_path / "slice.wav"
    _write_wav_range(source, destination, -5.0, 50.0, SAMPLE_RATE)
    with wave.open(str(destination), "rb") as handle:
        assert handle.getnframes() == SAMPLE_RATE
