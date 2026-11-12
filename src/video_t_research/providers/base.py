# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Provider protocols and shared request types.

Adapters translate vendor responses into these types and raise domain errors.
Protocols are intentionally small so tests can substitute deterministic fakes
without any network access.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from video_t_research.models import Message, Transcription


@dataclass(frozen=True)
class ImageInput:
    """A JPEG/PNG image passed to a vision model."""

    data: bytes
    mime_type: str = "image/jpeg"
    name: str | None = None

    @classmethod
    def from_path(cls, path: Path | str, mime_type: str | None = None) -> ImageInput:
        """Read an image file from disk."""
        resolved = Path(path)
        guessed = mime_type or _mime_for_suffix(resolved.suffix.lower())
        return cls(data=resolved.read_bytes(), mime_type=guessed, name=resolved.name)


def _mime_for_suffix(suffix: str) -> str:
    if suffix in {".png"}:
        return "image/png"
    if suffix in {".webp"}:
        return "image/webp"
    return "image/jpeg"


@runtime_checkable
class STTProvider(Protocol):
    """Speech-to-text provider with word timestamps."""

    name: str
    model: str

    def transcribe(self, audio_path: Path, language: str | None = None) -> Transcription:
        """Transcribe one audio file; timestamps are relative to that file."""
        ...


@runtime_checkable
class VisionProvider(Protocol):
    """Image description provider returning a JSON object."""

    name: str
    model: str

    @property
    def supports_multi_image(self) -> bool:
        """Whether several images may be sent in one request."""
        ...

    def describe(
        self,
        images: Sequence[ImageInput],
        prompt: str,
        json_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Describe one or more frames and return a JSON object."""
        ...


@runtime_checkable
class LLMProvider(Protocol):
    """Chat completion provider."""

    name: str
    model: str

    def complete(
        self,
        messages: Sequence[Message],
        json_schema: dict[str, Any] | None = None,
        stream: bool = False,
    ) -> str | Iterator[str]:
        """Return text, or an iterator of text chunks when ``stream`` is true."""
        ...


@runtime_checkable
class EmbeddingProvider(Protocol):
    """Text embedding provider."""

    name: str
    model: str

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed a batch of texts, preserving input order."""
        ...


class Unloadable(Protocol):
    """Optional protocol implemented by providers that hold large models."""

    def unload(self) -> None:
        """Release any loaded model weights."""
        ...


def complete_text(provider: LLMProvider, messages: Sequence[Message], **kwargs: Any) -> str:
    """Call a non-streaming completion and enforce the string return type."""
    result = provider.complete(messages, stream=False, **kwargs)
    if not isinstance(result, str):
        raise TypeError("provider returned a stream for a non-streaming request")
    return result


def stream_text(provider: LLMProvider, messages: Sequence[Message], **kwargs: Any) -> Iterator[str]:
    """Return a text iterator from a streaming completion."""
    result = provider.complete(messages, stream=True, **kwargs)
    if isinstance(result, str):
        yield result
        return
    yield from result
