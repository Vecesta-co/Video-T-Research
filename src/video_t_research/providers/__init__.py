# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Capability adapters for hosted and local model providers."""

from __future__ import annotations

from video_t_research.providers.base import (
    EmbeddingProvider,
    ImageInput,
    LLMProvider,
    STTProvider,
    VisionProvider,
    complete_text,
    stream_text,
)
from video_t_research.providers.registry import (
    SlotChoice,
    build_embeddings,
    build_llm,
    build_stt,
    build_vision,
    close_provider,
    resolve_slot,
)

__all__ = [
    "EmbeddingProvider",
    "ImageInput",
    "LLMProvider",
    "STTProvider",
    "SlotChoice",
    "VisionProvider",
    "build_embeddings",
    "build_llm",
    "build_stt",
    "build_vision",
    "close_provider",
    "complete_text",
    "resolve_slot",
    "stream_text",
]
