# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Deterministic fake providers for tests, demos, and Playwright runs.

``VTR_FAKE_PROVIDERS=1`` routes every slot here. The fakes never touch the
network, produce schema-shaped JSON, and keep call counters so tests can prove
that resumed stages do not redo work.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import wave
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

from video_t_research.models import (
    Message,
    Transcription,
    TranscriptSegment,
    WordTiming,
)
from video_t_research.providers.base import ImageInput

_SENTENCES = [
    "Welcome to the quarterly research briefing.",
    "Revenue grew 42 percent across the Northwind project.",
    "The team identified three risks in the supply chain.",
    "The first risk is component delay.",
    "The second risk is rising logistics cost.",
    "The final recommendation is to diversify suppliers.",
    "We will review these findings with the board next week.",
    "Thank you for watching.",
]


class FakeSTTProvider:
    """Fast deterministic STT provider driven by audio duration."""

    name = "fake"
    model = "fake-stt"

    def __init__(self, text: str | None = None) -> None:
        self._custom_text = text
        self.calls: list[Path] = []
        self.unloaded = 0

    def transcribe(self, audio_path: Path, language: str | None = None) -> Transcription:
        """Return plausible word-timestamped speech for the file duration."""
        self.calls.append(Path(audio_path))
        duration = _wave_duration(Path(audio_path))
        sentences = [self._custom_text] if self._custom_text else _SENTENCES
        segments: list[TranscriptSegment] = []
        cursor = 0.0
        index = 0
        while cursor < max(duration, 1.0):
            sentence = sentences[index % len(sentences)]
            words = sentence.split()
            word_duration = 0.32
            sentence_duration = max(1.0, len(words) * word_duration)
            if cursor + 0.2 >= duration:
                break
            word_models: list[WordTiming] = []
            word_cursor = cursor
            for word in words:
                end = min(word_cursor + word_duration, max(duration, cursor + 0.1))
                word_models.append(
                    WordTiming(text=word, start=round(word_cursor, 3), end=round(end, 3))
                )
                word_cursor = end
            end_time = min(cursor + sentence_duration, max(duration, cursor + 0.1))
            segments.append(
                TranscriptSegment(
                    start=round(cursor, 3),
                    end=round(end_time, 3),
                    text=sentence,
                    words=word_models,
                    no_speech_prob=0.01,
                )
            )
            cursor = end_time + 0.15
            index += 1
            if index > 10_000:
                break
        return Transcription(
            segments=segments, language=language or "en", language_probability=0.99
        )

    def unload(self) -> None:
        """Record model eviction for Lite-profile tests."""
        self.unloaded += 1


class FakeVisionProvider:
    """Deterministic structured vision descriptions."""

    name = "fake"
    model = "fake-vision"
    supports_multi_image = True

    def __init__(self) -> None:
        self.calls: list[int] = []

    def describe(
        self,
        images: Sequence[ImageInput],
        prompt: str,
        json_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Describe images with stable values and a schema-shaped result."""
        self.calls.append(len(images))
        digest = hashlib.blake2b(
            b"".join(image.data[:512] for image in images), digest_size=4
        ).hexdigest()
        content_types = ["presentation", "talking_head", "screen_recording", "b_roll"]
        content_type = content_types[int(digest, 16) % len(content_types)]
        base: dict[str, Any] = {
            "description": (
                f"A {content_type.replace('_', ' ')} frame from the recording, showing a speaker "
                "and a results slide with legible headings."
            ),
            "on_screen_text": "QUARTERLY RESULTS 42% GROWTH",
            "content_type": content_type,
            "entities": ["Northwind", "Revenue", "Supply chain"],
            "numbers": ["42%", "three", "next week"],
        }
        if json_schema:
            filled = _fill_schema(json_schema, base=base, text=prompt)
            return filled if isinstance(filled, dict) else base
        return base


class FakeLLMProvider:
    """Deterministic chat provider with schema-aware JSON output."""

    name = "fake"
    model = "fake-chat"

    def __init__(self) -> None:
        self.calls: list[list[Message]] = []

    def complete(
        self,
        messages: Sequence[Message],
        json_schema: dict[str, Any] | None = None,
        stream: bool = False,
    ) -> str | Iterator[str]:
        """Return a deterministic answer; generators are used when streaming."""
        self.calls.append([dict(message) for message in messages])  # type: ignore[misc]
        text = self._answer(messages, json_schema)
        if stream:
            return _chunked(text)
        return text

    def _answer(self, messages: Sequence[Message], json_schema: dict[str, Any] | None) -> str:
        joined = "\n".join(message["content"] for message in messages)
        user_text = "\n".join(
            message["content"] for message in messages if message["role"] != "system"
        )
        if json_schema is not None:
            moment_ids = list(dict.fromkeys(re.findall(r"m_\d{6}", joined)))
            context = _clean_context(user_text)
            base = {
                "answer": (
                    "Based on the recording, revenue grew 42 percent on the Northwind project, "
                    "and the main recommendation is to diversify suppliers."
                ),
                "cited_moment_ids": moment_ids[:3],
                "moment_ids": moment_ids[:3],
                "summary": (
                    "The chapter reports 42 percent revenue growth on the Northwind project and "
                    "outlines supply-chain risks before recommending supplier diversification."
                ),
                "title": "Quarterly research briefing",
                "tldr": (
                    "Revenue grew 42 percent on the Northwind project, while component delays "
                    "and rising logistics costs are the main supply-chain risks."
                ),
                "executive_summary": (
                    "The briefing reports 42 percent revenue growth on the Northwind project.\n\n"
                    "It identifies three supply-chain risks: component delay, rising logistics "
                    "cost, and concentration among suppliers. The team recommends diversifying "
                    "suppliers and will review the findings with the board next week."
                ),
                "key_takeaways": [
                    "Revenue grew 42 percent on the Northwind project.",
                    "Component delay is the first supply-chain risk.",
                    "Rising logistics cost is the second risk.",
                    "The team recommends diversifying suppliers.",
                ],
                "glossary": [
                    {
                        "term": "Northwind project",
                        "definition": "The revenue programme discussed in the briefing.",
                    },
                    {
                        "term": "Supplier diversification",
                        "definition": "Reducing dependence on a single supply-chain source.",
                    },
                ],
                "mind_map": (
                    "# Quarterly research briefing\n\n"
                    "## Growth\n- Revenue grew 42 percent\n- Northwind project\n\n"
                    "## Risks\n- Component delay\n- Rising logistics cost\n"
                    "- Supplier concentration\n\n"
                    "## Recommendation\n- Diversify suppliers\n- Review with the board"
                ),
                "text": "Revenue grew 42 percent across the Northwind project.",
                "description": "A concise summary of the moment.",
                "key_points": [
                    "Revenue grew 42 percent.",
                    "Supply-chain risk is the main concern.",
                ],
                "name": "Northwind",
                "type": "project",
                "label": "Revenue growth",
                "value": "42",
                "unit": "%",
                "term": "Northwind project",
                "definition": "The revenue programme discussed in the briefing.",
                "question": "What were the main findings?",
                "confidence": 0.8,
            }
            return json.dumps(
                _fill_schema(json_schema, base=base, text=context, moment_ids=moment_ids)
            )
        citations = re.findall(r"\[\d{1,2}:\d{2}\]", joined)
        suffix = f" {citations[0]}" if citations else ""
        return (
            f"The recording covers the quarterly briefing, key risks, and recommendations.{suffix}"
        )


class FakeEmbeddingProvider:
    """Stable bag-of-words hashed embeddings for offline retrieval tests."""

    name = "fake"
    model = "fake-embed"
    dimensions = 96

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Embed texts into a normalised hashed token space."""
        self.calls += 1
        return [self._one(text) for text in texts]

    def _one(self, text: str) -> list[float]:
        vector = [0.0] * self.dimensions
        tokens = re.findall(r"[a-z0-9%']+", text.lower())
        for token in tokens:
            digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
            index = int.from_bytes(digest[:4], "little") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign * (1.0 + len(token) / 10.0)
        norm = math.sqrt(sum(value * value for value in vector))
        if norm == 0.0:
            return vector
        return [value / norm for value in vector]


def _wave_duration(path: Path) -> float:
    if not path.is_file():
        return 30.0
    try:
        with wave.open(str(path), "rb") as handle:
            rate = handle.getframerate()
            frames = handle.getnframes()
            if rate:
                return frames / float(rate)
    except (OSError, wave.Error, EOFError):
        return 30.0
    return 30.0


def _chunked(text: str, size: int = 16) -> Iterator[str]:
    for start in range(0, len(text), size):
        yield text[start : start + size]


def _clean_context(text: str) -> str:
    lowered = re.sub(r"\s+", " ", text)
    lowered = re.sub(r"<[^>]+>", " ", lowered)
    return lowered.strip()


def _fill_schema(
    schema: dict[str, Any],
    *,
    base: dict[str, Any],
    text: str,
    moment_ids: Sequence[str] | None = None,
    depth: int = 0,
) -> Any:
    if depth > 6:
        return base.get("text", "…")
    if not isinstance(schema, dict):
        return base.get("text", "…")
    if "enum" in schema and isinstance(schema["enum"], list) and schema["enum"]:
        return schema["enum"][0]
    if "const" in schema:
        return schema["const"]
    for key in ("anyOf", "oneOf", "allOf"):
        alternatives = schema.get(key)
        if isinstance(alternatives, list) and alternatives:
            return _fill_schema(
                alternatives[0], base=base, text=text, moment_ids=moment_ids, depth=depth + 1
            )
    schema_type = schema.get("type")
    if isinstance(schema_type, list):
        schema_type = next((item for item in schema_type if item != "null"), "string")
    if schema_type == "object" or "properties" in schema:
        properties = schema.get("properties", {})
        required = schema.get("required", list(properties))
        result: dict[str, Any] = {}
        for name in required:
            child = properties.get(name, {"type": "string"}) if isinstance(properties, dict) else {}
            result[name] = _value_for_property(
                name, child, base=base, text=text, moment_ids=moment_ids, depth=depth + 1
            )
        return result
    if schema_type == "array":
        items = schema.get("items", {"type": "string"})
        count = int(schema.get("minItems", 2))
        count = min(max(count, 1), 3)
        return [
            _fill_schema(items, base=base, text=text, moment_ids=moment_ids, depth=depth + 1)
            for _ in range(count)
        ]
    if schema_type in {"number", "integer"}:
        minimum = schema.get("minimum")
        maximum = schema.get("maximum")
        value = 1 if schema_type == "integer" else 0.8
        if isinstance(minimum, (int, float)):
            value = max(value, float(minimum))
        if isinstance(maximum, (int, float)):
            value = min(value, float(maximum))
        return int(value) if schema_type == "integer" else value
    if schema_type == "boolean":
        return True
    return base.get("text", text[:120] or "evidence")


def _value_for_property(
    name: str,
    schema: dict[str, Any],
    *,
    base: dict[str, Any],
    text: str,
    moment_ids: Sequence[str] | None,
    depth: int,
) -> Any:
    ids = list(moment_ids or [])
    if name in {"moment_id"}:
        return ids[0] if ids else "m_000001"
    if name in {"moment_ids", "cited_moment_ids"}:
        return ids[:3] if ids else ["m_000001"]
    if name == "t_start":
        return 0.0
    if name == "t_end":
        return 30.0
    if name == "score":
        return 0.6
    if name == "frames":
        return []
    if name == "quotes":
        return [
            {
                "text": base.get("text", "A representative quote."),
                "moment_id": ids[0] if ids else "m_000001",
            }
        ]
    if name in base:
        value = base[name]
        if isinstance(value, list):
            return value
        return value
    return _fill_schema(schema, base=base, text=text, moment_ids=moment_ids, depth=depth + 1)
