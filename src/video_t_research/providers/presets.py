# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Provider presets verified against official documentation on 2026-11-10.

Model names are defaults, not restrictions: every slot can override the model in
Settings. Sources are recorded in ``docs/PROVIDERS.md``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderPreset:
    """Static connection and capability defaults for one provider."""

    name: str
    label: str
    kind: str
    base_url: str | None
    docs_url: str
    requires_key: bool = False
    supports_multi_image: bool = True
    supports_json_schema: bool = True
    supports_embeddings: bool = True
    supports_vision: bool = True
    default_llm_model: str = ""
    default_vision_model: str = ""
    default_embedding_model: str = ""
    default_stt_model: str = ""

    @property
    def is_local(self) -> bool:
        """Whether the default endpoint runs on the user's machine."""
        return self.kind in {"local", "fake"}


PRESETS: dict[str, ProviderPreset] = {
    "ollama": ProviderPreset(
        name="ollama",
        label="Ollama (local)",
        kind="local",
        base_url="http://127.0.0.1:11434",
        docs_url="https://docs.ollama.com/api",
        default_llm_model="qwen3:4b",
        default_vision_model="qwen3-vl:4b",
        default_embedding_model="nomic-embed-text",
    ),
    "openai": ProviderPreset(
        name="openai",
        label="OpenAI",
        kind="cloud",
        base_url="https://api.openai.com/v1",
        docs_url="https://platform.openai.com/docs/api-reference/chat",
        requires_key=True,
        default_llm_model="gpt-5-mini",
        default_vision_model="gpt-5-mini",
        default_embedding_model="text-embedding-3-small",
    ),
    "gemini": ProviderPreset(
        name="gemini",
        label="Google Gemini",
        kind="cloud",
        base_url="https://generativelanguage.googleapis.com/v1beta",
        docs_url="https://ai.google.dev/gemini-api/docs",
        requires_key=True,
        default_llm_model="gemini-3.8-flash",
        default_vision_model="gemini-3.8-flash",
        default_embedding_model="gemini-embedding-001",
    ),
    "nvidia": ProviderPreset(
        name="nvidia",
        label="NVIDIA NIM",
        kind="cloud",
        base_url="https://integrate.api.nvidia.com/v1",
        docs_url="https://docs.api.nvidia.com/nim/reference/llm-apis",
        requires_key=True,
        default_llm_model="meta/llama-3.3-70b-instruct",
        default_vision_model="meta/llama-3.2-11b-vision-instruct",
        default_embedding_model="nvidia/llama-3.2-nv-embedqa-1b-v2",
    ),
    "deepseek": ProviderPreset(
        name="deepseek",
        label="DeepSeek",
        kind="cloud",
        base_url="https://api.deepseek.com/v1",
        docs_url="https://api-docs.deepseek.com/",
        requires_key=True,
        supports_multi_image=False,
        supports_json_schema=False,
        supports_embeddings=False,
        default_llm_model="deepseek-flash",
        default_vision_model="deepseek-flash",
    ),
    "lmstudio": ProviderPreset(
        name="lmstudio",
        label="LM Studio (local)",
        kind="local",
        base_url="http://127.0.0.1:1234/v1",
        docs_url="https://lmstudio.ai/docs/app/api/endpoints/openai",
        default_llm_model="local-model",
        default_vision_model="local-model",
        default_embedding_model="local-model",
    ),
    "llamacpp": ProviderPreset(
        name="llamacpp",
        label="llama.cpp server (local)",
        kind="local",
        base_url="http://127.0.0.1:8080/v1",
        docs_url="https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md",
        default_llm_model="local-model",
        default_vision_model="local-model",
        default_embedding_model="local-model",
    ),
    "vllm": ProviderPreset(
        name="vllm",
        label="vLLM (local)",
        kind="local",
        base_url="http://127.0.0.1:8000/v1",
        docs_url="https://docs.vllm.ai/en/latest/serving/openai_compatible_server.html",
        default_llm_model="local-model",
        default_vision_model="local-model",
        default_embedding_model="local-model",
    ),
    "custom": ProviderPreset(
        name="custom",
        label="Custom OpenAI-compatible",
        kind="cloud",
        base_url=None,
        docs_url="https://platform.openai.com/docs/api-reference/chat",
        default_llm_model="",
        default_vision_model="",
        default_embedding_model="",
    ),
    "fake": ProviderPreset(
        name="fake",
        label="Fake (tests)",
        kind="fake",
        base_url=None,
        docs_url="https://github.com/vanshdhawan/Video-T-Research",
        default_llm_model="fake-chat",
        default_vision_model="fake-vision",
        default_embedding_model="fake-embed",
        default_stt_model="fake-stt",
    ),
    "faster-whisper": ProviderPreset(
        name="faster-whisper",
        label="faster-whisper (local)",
        kind="local",
        base_url=None,
        docs_url="https://github.com/SYSTRAN/faster-whisper",
        supports_embeddings=False,
        supports_vision=False,
        default_stt_model="base",
    ),
}

SLOT_DEFAULT_ATTR: dict[str, str] = {
    "stt": "default_stt_model",
    "vision": "default_vision_model",
    "reasoning": "default_llm_model",
    "embedding": "default_embedding_model",
}

OPENAI_COMPATIBLE = frozenset(
    {"openai", "nvidia", "deepseek", "lmstudio", "llamacpp", "vllm", "custom"}
)
PROVIDER_CHOICES = tuple(
    sorted({"auto", "faster-whisper", *PRESETS.keys()}),
)


def normalise_provider(name: str) -> str:
    """Map user aliases to canonical provider names."""
    cleaned = name.strip().lower().replace("_", "-")
    aliases = {
        "fasterwhisper": "faster-whisper",
        "whisper": "faster-whisper",
        "openai-compatible": "custom",
        "openai-compat": "custom",
        "llama.cpp": "llamacpp",
        "llama-cpp": "llamacpp",
        "lm-studio": "lmstudio",
        "google": "gemini",
        "nvidia-nim": "nvidia",
        "test": "fake",
    }
    return aliases.get(cleaned, cleaned)


def preset_for(provider: str) -> ProviderPreset:
    """Return a preset or raise a helpful configuration error."""
    from video_t_research.errors import ConfigurationError

    canonical = normalise_provider(provider)
    try:
        return PRESETS[canonical]
    except KeyError as exc:
        choices = ", ".join(PROVIDER_CHOICES)
        raise ConfigurationError(
            f"Unknown provider {provider!r}.",
            hint=f"Choose one of: {choices}.",
        ) from exc


def default_model_for(provider: str, slot: str) -> str:
    """Return the documented default model for a provider/slot pair."""
    preset = preset_for(provider)
    return str(getattr(preset, SLOT_DEFAULT_ATTR[slot]))
