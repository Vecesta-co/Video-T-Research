# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Provider-slot resolution and factory tests without network access."""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from video_t_research.errors import ConfigurationError
from video_t_research.hardware import resolve_profile
from video_t_research.providers.fake import (
    FakeEmbeddingProvider,
    FakeLLMProvider,
    FakeSTTProvider,
    FakeVisionProvider,
)
from video_t_research.providers.gemini import GeminiProvider
from video_t_research.providers.ollama import OllamaProvider
from video_t_research.providers.openai_compat import OpenAICompatProvider
from video_t_research.providers.registry import (
    SlotChoice,
    base_url_for,
    build_embeddings,
    build_llm,
    build_stt,
    build_vision,
    close_provider,
    fake_mode_enabled,
    provider_key_path,
    resolve_slot,
)
from video_t_research.settings import AppSettings, SlotName, SlotSettings

SPEC = resolve_profile("lite").spec


def _settings(tmp_path: Path, **updates: object) -> AppSettings:
    return AppSettings(
        config_file=tmp_path / "config.json",
        data_dir=tmp_path / "data",
        offline=True,
        **updates,
    )


def test_fake_mode_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VTR_FAKE_PROVIDERS", "yes")
    assert fake_mode_enabled() is True
    monkeypatch.setenv("VTR_FAKE_PROVIDERS", "0")
    assert fake_mode_enabled() is False


def test_slot_choice_label() -> None:
    choice = SlotChoice(slot=SlotName.STT, provider="ollama", model="m")
    assert choice.label == "ollama / m"


def test_resolve_slot_auto_defaults(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VTR_FAKE_PROVIDERS", raising=False)
    settings = _settings(tmp_path)
    assert resolve_slot(settings, SlotName.STT, SPEC).provider == "faster-whisper"
    assert resolve_slot(settings, SlotName.VISION, SPEC).provider == "ollama"
    assert resolve_slot(settings, SlotName.REASONING, SPEC).model == SPEC.reasoning_model


def test_resolve_slot_explicit_model_and_fake(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VTR_FAKE_PROVIDERS", raising=False)
    settings = _settings(
        tmp_path,
        vision=SlotSettings(provider="ollama", model="my-vision"),
    )
    choice = resolve_slot(settings, "vision", SPEC)
    assert choice.model == "my-vision"

    monkeypatch.setenv("VTR_FAKE_PROVIDERS", "1")
    assert resolve_slot(settings, SlotName.REASONING, SPEC).provider == "fake"
    assert resolve_slot(settings, SlotName.REASONING, SPEC).model


def test_resolve_slot_capability_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VTR_FAKE_PROVIDERS", raising=False)
    settings = _settings(
        tmp_path,
        stt=SlotSettings(provider="ollama"),
        vision=SlotSettings(provider="faster-whisper"),
    )
    with pytest.raises(ConfigurationError, match="STT does not support"):
        resolve_slot(settings, SlotName.STT, SPEC)
    with pytest.raises(ConfigurationError, match="speech-to-text only"):
        resolve_slot(settings, SlotName.VISION, SPEC)


def test_resolve_slot_rejects_missing_default_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VTR_FAKE_PROVIDERS", raising=False)
    settings = _settings(
        tmp_path,
        reasoning=SlotSettings(provider="custom", model=None),
    )
    with pytest.raises(ConfigurationError, match="No default model"):
        resolve_slot(settings, SlotName.REASONING, SPEC)


def test_base_url_precedence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VTR_OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_HOST", raising=False)
    settings = _settings(tmp_path)
    assert base_url_for(settings, "ollama") == "http://127.0.0.1:11434"
    assert base_url_for(settings, "openai") == "https://api.openai.com/v1"

    configured = _settings(tmp_path, provider_base_urls={"openai": "http://127.0.0.1:9000/v1"})
    assert base_url_for(configured, "openai") == "http://127.0.0.1:9000/v1"

    monkeypatch.setenv("VTR_DEEPSEEK_BASE_URL", "http://127.0.0.1:7000/v1")
    assert base_url_for(settings, "deepseek") == "http://127.0.0.1:7000/v1"

    monkeypatch.setenv("OLLAMA_HOST", "127.0.0.1:9999")
    assert base_url_for(settings, "ollama") == "http://127.0.0.1:9999"


def test_missing_key_has_actionable_hint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VTR_FAKE_PROVIDERS", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    settings = _settings(
        tmp_path,
        reasoning=SlotSettings(provider="gemini", model="gemini-test"),
    )
    with pytest.raises(ConfigurationError, match="no API key"):
        build_llm(settings, SPEC)


def test_builders_use_fakes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VTR_FAKE_PROVIDERS", "1")
    settings = _settings(tmp_path)
    assert isinstance(build_llm(settings, SPEC), FakeLLMProvider)
    assert isinstance(build_vision(settings, SPEC), FakeVisionProvider)
    assert isinstance(build_embeddings(settings, SPEC), FakeEmbeddingProvider)
    assert isinstance(build_stt(settings, SPEC), FakeSTTProvider)


def test_builders_use_ollama(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VTR_FAKE_PROVIDERS", raising=False)
    settings = _settings(tmp_path)
    transport = httpx.MockTransport(lambda _request: httpx.Response(200))
    assert isinstance(build_llm(settings, SPEC, transport=transport), OllamaProvider)
    assert isinstance(build_vision(settings, SPEC, transport=transport), OllamaProvider)
    assert isinstance(build_embeddings(settings, SPEC, transport=transport), OllamaProvider)


def test_builders_use_gemini_and_openai(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("VTR_FAKE_PROVIDERS", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "gemini-test-key")
    monkeypatch.setenv("OPENAI_API_KEY", "openai-test-key")
    transport = httpx.MockTransport(lambda _request: httpx.Response(200))
    gemini = _settings(
        tmp_path,
        reasoning=SlotSettings(provider="gemini", model="gemini-test"),
        vision=SlotSettings(provider="gemini", model="gemini-test"),
        embedding=SlotSettings(provider="gemini", model="gemini-test"),
    )
    assert isinstance(build_llm(gemini, SPEC, transport=transport), GeminiProvider)
    assert isinstance(build_vision(gemini, SPEC, transport=transport), GeminiProvider)
    assert isinstance(build_embeddings(gemini, SPEC, transport=transport), GeminiProvider)

    openai = _settings(
        tmp_path,
        reasoning=SlotSettings(provider="openai", model="gpt-test"),
        vision=SlotSettings(provider="openai", model="gpt-test"),
        embedding=SlotSettings(provider="openai", model="text-embedding-test"),
    )
    assert isinstance(build_llm(openai, SPEC, transport=transport), OpenAICompatProvider)
    assert isinstance(build_vision(openai, SPEC, transport=transport), OpenAICompatProvider)
    assert isinstance(build_embeddings(openai, SPEC, transport=transport), OpenAICompatProvider)


def test_close_provider_calls_both_hooks() -> None:
    class Closable:
        def __init__(self) -> None:
            self.unloaded = False
            self.closed = False

        def unload(self) -> None:
            self.unloaded = True

        def close(self) -> None:
            self.closed = True

    provider = Closable()
    close_provider(provider)
    assert provider.unloaded is True
    assert provider.closed is True
    close_provider(object())


def test_provider_key_path_is_not_the_key(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    assert provider_key_path(settings) == tmp_path / "keys.json"
