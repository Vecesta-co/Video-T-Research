# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""The vision stage: describe each Moment's frames as validated JSON.

Frame text is untrusted. The prompt says so, the schema constrains the shapes,
and failures are retried before a Moment is left without a visual description.
Providers that cannot send several images in one request are called one frame at
a time and the results are merged deterministically.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from importlib.resources import files
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from video_t_research.errors import ProviderError
from video_t_research.models import Moment, MomentVision, VideoScript
from video_t_research.pipeline.progress import ProgressCallback, ProgressTracker
from video_t_research.providers.base import ImageInput, VisionProvider
from video_t_research.utils.text import normalise_whitespace, untrusted_block
from video_t_research.utils.timecode import format_timestamp

_IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
_MAX_DESCRIPTION = 2000
_MAX_OCR = 2000
_MAX_ITEM = 160
_MAX_ITEMS = 40


@dataclass
class VisionResult:
    """Outcome of describing a whole Script."""

    described: int = 0
    failed: int = 0
    warnings: list[str] = field(default_factory=list)


def load_vision_prompt() -> str:
    """Load the packaged vision prompt."""
    return files("video_t_research.prompts").joinpath("vision.md").read_text(encoding="utf-8")


def load_vision_schema() -> dict[str, Any]:
    """Load the packaged vision JSON schema."""
    raw = (
        files("video_t_research.prompts").joinpath("vision_schema.json").read_text(encoding="utf-8")
    )
    payload = json.loads(raw)
    if not isinstance(payload, dict):
        raise ProviderError("The packaged vision schema is not a JSON object.")
    return payload


def describe_script(
    script: VideoScript,
    job_dir: Path,
    provider: VisionProvider,
    *,
    progress: ProgressCallback | None = None,
    skip_existing: bool = True,
    max_attempts: int = 2,
    batch_images: int | None = None,
    on_update: Callable[[VideoScript], None] | None = None,
) -> VisionResult:
    """Describe every Moment that has frames, tolerating per-Moment failures."""
    prompt = load_vision_prompt()
    schema = load_vision_schema()
    targets = [
        moment
        for moment in script.moments
        if moment.frames and not (skip_existing and moment.vision is not None)
    ]
    result = VisionResult()
    tracker = ProgressTracker(
        "vision", len(targets), progress, start=0.02, span=0.96, label="Describing frames"
    )
    for moment in targets:
        image_paths = _resolve_frames(moment, job_dir)
        if not image_paths:
            result.failed += 1
            result.warnings.append(
                f"{moment.moment_id}: frames were listed but none could be read; vision skipped."
            )
            tracker.advance()
            continue
        try:
            vision = describe_moment(
                provider,
                moment,
                image_paths,
                prompt,
                schema,
                max_attempts=max_attempts,
                batch_images=batch_images,
            )
        except ProviderError as exc:
            result.failed += 1
            result.warnings.append(f"{moment.moment_id}: vision failed ({exc})")
        else:
            moment.vision = vision
            result.described += 1
        if on_update is not None:
            on_update(script)
        tracker.advance(message=f"Described {moment.moment_id}")
    return result


def describe_moment(
    provider: VisionProvider,
    moment: Moment,
    image_paths: list[Path],
    prompt: str,
    schema: dict[str, Any],
    *,
    max_attempts: int = 2,
    batch_images: int | None = None,
) -> MomentVision:
    """Describe one Moment with retries, optional batching, and a one-by-one fallback."""
    if not image_paths:
        raise ProviderError("Vision request contained no images.")
    context_prompt = (
        f"{prompt}\n\nMoment: {moment.moment_id}, "
        f"{format_timestamp(moment.t_start)} to {format_timestamp(moment.t_end)}.\n"
        "The transcript is provided only as context; visual claims must come from the frames."
    )
    if moment.transcript:
        context_prompt += "\n" + untrusted_block("transcript", moment.transcript[:800])

    images = [_load_image(path) for path in image_paths]
    limit = batch_images if batch_images and batch_images > 0 else len(images)
    batches = [images[index : index + limit] for index in range(0, len(images), limit)]
    if len(batches) == 1:
        return _describe_batch(provider, batches[0], context_prompt, schema, max_attempts)

    parts: list[MomentVision] = []
    last_error: Exception | None = None
    for index, batch in enumerate(batches, start=1):
        try:
            parts.append(
                _describe_batch(
                    provider,
                    batch,
                    f"{context_prompt}\nFrame batch {index} of {len(batches)}.",
                    schema,
                    max_attempts,
                )
            )
        except ProviderError as exc:
            last_error = exc
    if parts:
        return _merge(parts)
    raise ProviderError(
        f"Vision provider failed on every frame batch after {max_attempts} attempts: {last_error}"
    )


def _describe_batch(
    provider: VisionProvider,
    images: list[ImageInput],
    context_prompt: str,
    schema: dict[str, Any],
    max_attempts: int,
) -> MomentVision:
    multi = bool(getattr(provider, "supports_multi_image", False)) and len(images) > 1
    if multi:
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                raw = provider.describe(images, _retry_prompt(context_prompt, attempt), schema)
                return _validate(raw)
            except (ProviderError, ValidationError, ValueError, KeyError) as exc:
                last_error = exc
        if len(images) > 1:
            merged = _describe_one_by_one(provider, images, context_prompt, schema, max_attempts)
            if merged is not None:
                return merged
        raise ProviderError(f"Vision provider failed after {max_attempts} attempts: {last_error}")
    return (
        _describe_one_by_one(provider, images, context_prompt, schema, max_attempts)
        or _raise_vision_failure()
    )


def _describe_one_by_one(
    provider: VisionProvider,
    images: list[ImageInput],
    prompt: str,
    schema: dict[str, Any],
    max_attempts: int,
) -> MomentVision | None:
    descriptions: list[MomentVision] = []
    for index, image in enumerate(images, start=1):
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                raw = provider.describe(
                    [image],
                    _retry_prompt(f"{prompt}\nFrame {index} of {len(images)}.", attempt),
                    schema,
                )
                descriptions.append(_validate(raw))
                break
            except (ProviderError, ValidationError, ValueError, KeyError) as exc:
                last_error = exc
        else:
            if descriptions:
                continue
            raise ProviderError(
                f"Vision provider failed on frame {index} after "
                f"{max_attempts} attempts: {last_error}"
            )
    if not descriptions:
        return None
    return _merge(descriptions)


def _merge(items: list[MomentVision]) -> MomentVision:
    descriptions: list[str] = []
    on_screen: list[str] = []
    content_type = "unknown"
    entities: list[str] = []
    numbers: list[str] = []
    for item in items:
        description = normalise_whitespace(item.description)
        if description and description not in descriptions:
            descriptions.append(description)
        text = normalise_whitespace(item.on_screen_text)
        if text and text not in on_screen:
            on_screen.append(text)
        if content_type == "unknown" and item.content_type not in {"", "unknown"}:
            content_type = item.content_type
        for entity in item.entities:
            cleaned = normalise_whitespace(entity)[:_MAX_ITEM]
            if cleaned and cleaned not in entities:
                entities.append(cleaned)
        for number in item.numbers:
            cleaned = normalise_whitespace(number)[:_MAX_ITEM]
            if cleaned and cleaned not in numbers:
                numbers.append(cleaned)
    return MomentVision(
        description=" ".join(descriptions)[:_MAX_DESCRIPTION],
        on_screen_text=" | ".join(on_screen)[:_MAX_OCR],
        content_type=content_type,
        entities=entities[:_MAX_ITEMS],
        numbers=numbers[:_MAX_ITEMS],
    )


def _validate(raw: dict[str, Any]) -> MomentVision:
    if not isinstance(raw, dict):
        raise ValueError("vision response was not a JSON object")
    payload = dict(raw)
    payload["description"] = _clean_text(payload.get("description"), _MAX_DESCRIPTION)
    payload["on_screen_text"] = _clean_text(payload.get("on_screen_text"), _MAX_OCR)
    payload.setdefault("content_type", "unknown")
    payload["entities"] = _clean_list(payload.get("entities"))
    payload["numbers"] = _clean_list(payload.get("numbers"))
    return MomentVision.model_validate(payload)


def _clean_text(value: Any, limit: int) -> str:
    return normalise_whitespace(str(value))[:limit] if value is not None else ""


def _clean_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    output: list[str] = []
    for item in value:
        cleaned = normalise_whitespace(str(item))[:_MAX_ITEM]
        if cleaned and cleaned not in output:
            output.append(cleaned)
    return output[:_MAX_ITEMS]


def _retry_prompt(prompt: str, attempt: int) -> str:
    if attempt <= 1:
        return prompt
    return (
        f"{prompt}\n\nPrevious attempt did not return valid JSON. Return only one JSON "
        "object that exactly matches the schema. Do not add a markdown fence or prose."
    )


def _resolve_frames(moment: Moment, job_dir: Path) -> list[Path]:
    paths: list[Path] = []
    for relative in moment.frames:
        candidate = (job_dir / relative).resolve()
        try:
            candidate.relative_to(job_dir.resolve())
        except ValueError:
            continue
        if candidate.is_file() and candidate.suffix.lower() in _IMAGE_SUFFIXES:
            paths.append(candidate)
    return paths


def _load_image(path: Path) -> ImageInput:
    try:
        return ImageInput.from_path(path)
    except OSError as exc:
        raise ProviderError(f"Could not read frame {path.name}: {exc}") from exc


def _raise_vision_failure() -> MomentVision:
    raise ProviderError("Vision provider returned no usable description.")
