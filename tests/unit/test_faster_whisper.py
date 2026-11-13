# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""faster-whisper adapter tests with a stubbed model (no weights, no audio)."""

from __future__ import annotations

import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from video_t_research.errors import ProviderUnavailable, TranscriptionError
from video_t_research.providers.faster_whisper import FasterWhisperProvider
from video_t_research.settings import AppSettings


def _settings(tmp_path: Path, *, offline: bool = True) -> AppSettings:
    return AppSettings(
        config_file=tmp_path / "config.json",
        data_dir=tmp_path / "data",
        offline=offline,
    )


def _install_module(monkeypatch: pytest.MonkeyPatch, model_factory: object) -> None:
    module = types.ModuleType("faster_whisper")
    module.WhisperModel = model_factory  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "faster_whisper", module)


def _install_ctranslate(monkeypatch: pytest.MonkeyPatch, count: int) -> None:
    module = types.ModuleType("ctranslate2")
    module.get_cuda_device_count = lambda: count  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "ctranslate2", module)


def test_unknown_model_is_rejected(tmp_path: Path) -> None:
    provider = FasterWhisperProvider(_settings(tmp_path), "not-a-model")
    with pytest.raises(ProviderUnavailable, match="Unknown faster-whisper model"):
        provider._load()


def test_missing_package_has_install_hint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    provider = FasterWhisperProvider(_settings(tmp_path), "base")
    with pytest.raises(ProviderUnavailable, match="not installed"):
        provider._load()


def test_load_uses_cpu_int8_and_is_cached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, object]] = []

    class FakeModel:
        def __init__(self, model: str, **kwargs: object) -> None:
            calls.append({"model": model, **kwargs})

    _install_module(monkeypatch, FakeModel)
    _install_ctranslate(monkeypatch, 0)
    provider = FasterWhisperProvider(_settings(tmp_path), "base")

    first = provider._load()
    second = provider._load()
    assert first is second
    assert len(calls) == 1
    assert calls[0]["device"] == "cpu"
    assert calls[0]["compute_type"] == "int8"
    assert calls[0]["local_files_only"] is True
    assert (tmp_path / "data" / "models" / "faster-whisper").is_dir()


def test_load_uses_cuda_and_falls_back_when_probe_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[dict[str, object]] = []

    class FakeModel:
        def __init__(self, _model: str, **kwargs: object) -> None:
            calls.append(kwargs)

    _install_module(monkeypatch, FakeModel)
    _install_ctranslate(monkeypatch, 1)
    provider = FasterWhisperProvider(_settings(tmp_path), "small")
    provider._load()
    assert calls[0]["device"] == "cuda"
    assert calls[0]["compute_type"] == "float16"

    class BrokenCuda:
        def get_cuda_device_count(self) -> int:
            raise RuntimeError("no driver")

    monkeypatch.setitem(sys.modules, "ctranslate2", BrokenCuda())
    provider = FasterWhisperProvider(_settings(tmp_path), "small")
    provider._load()
    assert calls[1]["device"] == "cpu"


def test_offline_load_failure_mentions_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Failing:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            raise OSError("model missing")

    _install_module(monkeypatch, Failing)
    provider = FasterWhisperProvider(_settings(tmp_path, offline=True), "base")
    with pytest.raises(ProviderUnavailable, match="not cached"):
        provider._load()


def test_online_load_failure_includes_reason(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Failing:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            raise OSError("network down")

    _install_module(monkeypatch, Failing)
    provider = FasterWhisperProvider(_settings(tmp_path, offline=False), "base")
    with pytest.raises(ProviderUnavailable, match="network down"):
        provider._load()


def test_transcribe_missing_audio(tmp_path: Path) -> None:
    provider = FasterWhisperProvider(_settings(tmp_path), "base")
    with pytest.raises(TranscriptionError, match="Audio file not found"):
        provider.transcribe(tmp_path / "missing.wav")


def test_transcribe_builds_segments_and_words(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"RIFF")

    class FakeModel:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def transcribe(self, path: str, **kwargs: object) -> tuple[list[object], object]:
            assert path == str(audio)
            assert kwargs["word_timestamps"] is True
            assert kwargs["vad_filter"] is True
            segments = [
                SimpleNamespace(
                    start=-1.0,
                    end=2.5,
                    text=" Hello world ",
                    no_speech_prob=0.1,
                    words=[
                        SimpleNamespace(word=" Hello", start=-0.5, end=0.4),
                        SimpleNamespace(word="", start=0.4, end=0.5),
                        SimpleNamespace(word="world", start=None, end=0.6),
                        SimpleNamespace(word="world", start=0.5, end=1.0),
                    ],
                ),
                SimpleNamespace(start=2.5, end=3.0, text="   ", words=None),
            ]
            info = SimpleNamespace(language="en", language_probability=0.97)
            return segments, info

    _install_module(monkeypatch, FakeModel)
    provider = FasterWhisperProvider(_settings(tmp_path), "base")
    transcription = provider.transcribe(audio, language="en")

    assert transcription.language == "en"
    assert transcription.language_probability == 0.97
    assert len(transcription.segments) == 1
    segment = transcription.segments[0]
    assert segment.text == "Hello world"
    assert segment.start == 0.0
    assert segment.end == 2.5
    assert segment.no_speech_prob == 0.1
    assert [word.text for word in segment.words] == ["Hello", "world"]
    assert segment.words[0].start == 0.0
    assert segment.words[1].end == 1.0


def test_transcribe_falls_back_to_requested_language(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"RIFF")

    class FakeModel:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def transcribe(self, *_args: object, **_kwargs: object) -> tuple[list[object], object]:
            return [SimpleNamespace(start=0, end=1, text="Hi", words=[])], SimpleNamespace()

    _install_module(monkeypatch, FakeModel)
    provider = FasterWhisperProvider(_settings(tmp_path), "base")
    transcription = provider.transcribe(audio, language="fr")
    assert transcription.language == "fr"
    assert transcription.language_probability is None


def test_transcribe_wraps_model_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    audio = tmp_path / "audio.wav"
    audio.write_bytes(b"RIFF")

    class FakeModel:
        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def transcribe(self, *_args: object, **_kwargs: object) -> tuple[list[object], object]:
            raise RuntimeError("decoder exploded")

    _install_module(monkeypatch, FakeModel)
    provider = FasterWhisperProvider(_settings(tmp_path), "base")
    with pytest.raises(TranscriptionError, match="decoder exploded"):
        provider.transcribe(audio)


def test_unload_releases_weights(tmp_path: Path) -> None:
    provider = FasterWhisperProvider(_settings(tmp_path), "base")
    provider._loaded = object()
    provider.unload()
    assert provider._loaded is None
