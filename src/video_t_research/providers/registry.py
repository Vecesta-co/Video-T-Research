# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Resolve model slots and build provider instances.

``auto`` means: faster-whisper for speech, Ollama for vision/reasoning/embedding,
using the model names recommended by the active hardware profile. Explicit human
choices always win. ``VTR_FAKE_PROVIDERS=1`` routes every slot to deterministic
fakes for tests and demos.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import httpx

from video_t_research.errors import ConfigurationError
from video_t_research.hardware import ProfileSpec
from video_t_research.keys import KeyStore
from video_t_research.providers.base import (
    EmbeddingProvider,
    LLMProvider,
    STTProvider,
    VisionProvider,
)
from video_t_research.providers.fake import (
    FakeEmbeddingProvider,
    FakeLLMProvider,
    FakeSTTProvider,
    FakeVisionProvider,
)
from video_t_research.providers.faster_whisper import FasterWhisperProvider
from video_t_research.providers.gemini import GeminiProvider
from video_t_research.providers.ollama import OllamaProvider
from video_t_research.providers.openai_compat import OpenAICompatProvider
from video_t_research.providers.presets import (
    OPENAI_COMPATIBLE,
    default_model_for,
    normalise_provider,
    preset_for,
)
from video_t_research.settings import AppSettings, SlotName, SlotSettings


@dataclass(frozen=True)
class SlotChoice:
    """Resolved provider and model for one slot."""

    slot: SlotName
    provider: str
    model: str

    @property
    def label(self) -> str:
        """Human-readable provider/model pair."""
        return f"{self.provider} / {self.model}"


PROFILE_MODEL_ATTR = {
    SlotName.STT: "stt_model",
    SlotName.VISION: "vision_model",
    SlotName.REASONING: "reasoning_model",
    SlotName.EMBEDDING: "embedding_model",
}


def fake_mode_enabled() -> bool:
    """Whether deterministic fake providers are requested."""
    return os.environ.get("VTR_FAKE_PROVIDERS", "").strip().lower() in {"1", "true", "yes", "on"}


def resolve_slot(
    settings: AppSettings,
    slot: SlotName | str,
    spec: ProfileSpec,
) -> SlotChoice:
    """Resolve ``auto`` or an explicit provider/model for a slot."""
    slot_name = SlotName(slot)
    selected: SlotSettings = settings.slot(slot_name)

    provider = normalise_provider(selected.provider)
    if fake_mode_enabled():
        provider = "fake"
    elif provider == "auto":
        provider = "faster-whisper" if slot_name is SlotName.STT else "ollama"

    _validate_capability(slot_name, provider)
    model = _resolve_model(settings, slot_name, provider, selected, spec)
    return SlotChoice(slot=slot_name, provider=provider, model=model)


def _validate_capability(slot: SlotName, provider: str) -> None:
    if slot is SlotName.STT and provider not in {"faster-whisper", "fake"}:
        raise ConfigurationError(
            f"STT does not support provider {provider!r} yet.",
            hint="Use faster-whisper (local, default) or fake providers for tests.",
        )
    if slot is not SlotName.STT and provider == "faster-whisper":
        raise ConfigurationError(
            f"{slot.value} cannot use faster-whisper, which is speech-to-text only.",
            hint="Choose ollama, gemini, an OpenAI-compatible provider, or fake.",
        )
    if slot is SlotName.VISION and not preset_for(provider).supports_vision:
        raise ConfigurationError(f"{provider!r} does not support vision.")
    if slot is SlotName.EMBEDDING and not preset_for(provider).supports_embeddings:
        raise ConfigurationError(
            f"{provider!r} does not expose embeddings in this app.",
            hint="Choose ollama, gemini, OpenAI, or another provider with embeddings.",
        )


def _resolve_model(
    settings: AppSettings,
    slot: SlotName,
    provider: str,
    selected: SlotSettings,
    spec: ProfileSpec,
) -> str:
    if selected.model and selected.model.strip().lower() not in {"auto", "default"}:
        return selected.model.strip()

    if provider == "fake":
        return default_model_for(provider, slot.value)
    if provider == "faster-whisper":
        return spec.stt_model
    if provider == "ollama":
        return str(getattr(spec, PROFILE_MODEL_ATTR[slot]))
    default = default_model_for(provider, slot.value)
    if not default:
        raise ConfigurationError(
            f"No default model for {provider!r} in the {slot.value} slot.",
            hint="Set an explicit model name in Settings.",
        )
    return default


def base_url_for(settings: AppSettings, provider: str) -> str | None:
    """Resolve a provider base URL from config, environment, or preset."""
    canonical = normalise_provider(provider)
    configured = settings.provider_base_urls.get(canonical)
    if configured:
        return configured
    env_name = f"VTR_{canonical.upper().replace('-', '_')}_BASE_URL"
    from_env = os.environ.get(env_name)
    if from_env:
        return from_env
    if canonical == "ollama":
        ollama_host = os.environ.get("OLLAMA_HOST")
        if ollama_host:
            if not ollama_host.startswith(("http://", "https://")):
                ollama_host = f"http://{ollama_host}"
            return ollama_host
    return preset_for(canonical).base_url


def _key_store(settings: AppSettings) -> KeyStore:
    return KeyStore(settings.config_file.parent / "keys.json")


def _api_key(settings: AppSettings, provider: str, *, required: bool) -> str | None:
    key = _key_store(settings).get(provider)
    if required and not key:
        env_names = {
            "openai": "OPENAI_API_KEY",
            "gemini": "GEMINI_API_KEY",
            "nvidia": "NVIDIA_API_KEY",
            "deepseek": "DEEPSEEK_API_KEY",
        }
        env_name = env_names.get(provider, f"VTR_{provider.upper().replace('-', '_')}_API_KEY")
        raise ConfigurationError(
            f"{preset_for(provider).label} is selected but no API key is configured.",
            hint=f"Add a key in Settings or set {env_name}.",
        )
    return key


def build_llm(
    settings: AppSettings,
    spec: ProfileSpec,
    slot: SlotName = SlotName.REASONING,
    *,
    transport: httpx.BaseTransport | None = None,
) -> LLMProvider:
    """Build the reasoning-slot provider."""
    choice = resolve_slot(settings, slot, spec)
    if choice.provider == "fake":
        return FakeLLMProvider()
    if choice.provider == "ollama":
        return OllamaProvider(
            settings,
            choice.model,
            base_url=base_url_for(settings, "ollama"),
            transport=transport,
        )
    if choice.provider == "gemini":
        return GeminiProvider(
            settings,
            choice.model,
            api_key=_api_key(settings, "gemini", required=True),
            base_url=base_url_for(settings, "gemini")
            or "https://generativelanguage.googleapis.com/v1beta",
            transport=transport,
        )
    if choice.provider in OPENAI_COMPATIBLE:
        preset = preset_for(choice.provider)
        return OpenAICompatProvider(
            settings,
            choice.model,
            provider=choice.provider,
            api_key=_api_key(settings, choice.provider, required=preset.requires_key),
            base_url=base_url_for(settings, choice.provider),
            transport=transport,
        )
    raise ConfigurationError(f"Cannot build a language model for {choice.provider!r}.")


def build_vision(
    settings: AppSettings,
    spec: ProfileSpec,
    *,
    transport: httpx.BaseTransport | None = None,
) -> VisionProvider:
    """Build the vision-slot provider."""
    choice = resolve_slot(settings, SlotName.VISION, spec)
    if choice.provider == "fake":
        return FakeVisionProvider()
    if choice.provider == "ollama":
        return OllamaProvider(
            settings,
            choice.model,
            base_url=base_url_for(settings, "ollama"),
            transport=transport,
        )
    if choice.provider == "gemini":
        return GeminiProvider(
            settings,
            choice.model,
            api_key=_api_key(settings, "gemini", required=True),
            base_url=base_url_for(settings, "gemini")
            or "https://generativelanguage.googleapis.com/v1beta",
            transport=transport,
        )
    if choice.provider in OPENAI_COMPATIBLE:
        preset = preset_for(choice.provider)
        return OpenAICompatProvider(
            settings,
            choice.model,
            provider=choice.provider,
            api_key=_api_key(settings, choice.provider, required=preset.requires_key),
            base_url=base_url_for(settings, choice.provider),
            transport=transport,
        )
    raise ConfigurationError(f"Cannot build a vision model for {choice.provider!r}.")


def build_embeddings(
    settings: AppSettings,
    spec: ProfileSpec,
    *,
    transport: httpx.BaseTransport | None = None,
) -> EmbeddingProvider:
    """Build the embedding-slot provider."""
    choice = resolve_slot(settings, SlotName.EMBEDDING, spec)
    if choice.provider == "fake":
        return FakeEmbeddingProvider()
    if choice.provider == "ollama":
        return OllamaProvider(
            settings,
            choice.model,
            base_url=base_url_for(settings, "ollama"),
            transport=transport,
        )
    if choice.provider == "gemini":
        return GeminiProvider(
            settings,
            choice.model,
            api_key=_api_key(settings, "gemini", required=True),
            base_url=base_url_for(settings, "gemini")
            or "https://generativelanguage.googleapis.com/v1beta",
            transport=transport,
        )
    if choice.provider in OPENAI_COMPATIBLE:
        preset = preset_for(choice.provider)
        return OpenAICompatProvider(
            settings,
            choice.model,
            provider=choice.provider,
            api_key=_api_key(settings, choice.provider, required=preset.requires_key),
            base_url=base_url_for(settings, choice.provider),
            transport=transport,
        )
    raise ConfigurationError(f"Cannot build embeddings for {choice.provider!r}.")


def build_stt(settings: AppSettings, spec: ProfileSpec) -> STTProvider:
    """Build the speech-to-text provider."""
    choice = resolve_slot(settings, SlotName.STT, spec)
    if choice.provider == "fake":
        return FakeSTTProvider()
    if choice.provider == "faster-whisper":
        return FasterWhisperProvider(settings, choice.model)
    raise ConfigurationError(f"Cannot build a speech provider for {choice.provider!r}.")


def close_provider(provider: object) -> None:
    """Close HTTP clients and release model weights when supported."""
    unload = getattr(provider, "unload", None)
    if callable(unload):
        unload()
    close = getattr(provider, "close", None)
    if callable(close):
        close()


def provider_key_path(settings: AppSettings) -> Path:
    """Expose the key fallback path for diagnostics (not the keys themselves)."""
    return settings.config_file.parent / "keys.json"
