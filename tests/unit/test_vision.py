# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Vision-stage tests: retries, per-frame fallback, validation, and path safety."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from video_t_research.errors import ProviderError
from video_t_research.models import Moment, VideoScript
from video_t_research.pipeline.vision import (
    _clean_list,
    _merge,
    _resolve_frames,
    _validate,
    describe_moment,
    describe_script,
    load_vision_prompt,
    load_vision_schema,
)
from video_t_research.providers.base import ImageInput

SCHEMA = {"type": "object"}


class StubVision:
    supports_multi_image = True

    def __init__(self, outcomes: list[object] | None = None) -> None:
        self.outcomes = outcomes or []
        self.calls: list[int] = []

    def describe(
        self,
        images: list[ImageInput],
        prompt: str,
        json_schema: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.calls.append(len(images))
        if self.outcomes:
            outcome = self.outcomes.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome  # type: ignore[return-value]
        return {
            "description": f"Frame {len(images)}",
            "on_screen_text": "RESULTS",
            "content_type": "chart",
            "entities": ["Northwind"],
            "numbers": ["42%"],
        }


def _moment(tmp_path: Path, index: int = 1) -> Moment:
    frame = tmp_path / "frames" / f"m_{index:06d}_0.jpg"
    frame.parent.mkdir(parents=True, exist_ok=True)
    frame.write_bytes(b"\xff\xd8frame\xff\xd9")
    return Moment(
        moment_id=f"m_{index:06d}",
        t_start=0.0,
        t_end=10.0,
        transcript="Revenue grew 42 percent.",
        frames=[f"frames/{frame.name}"],
    )


def test_prompt_and_schema_are_packaged() -> None:
    assert "JSON" in load_vision_prompt()
    schema = load_vision_schema()
    assert schema["type"] == "object"


def test_describe_script_updates_moments_and_skips_existing(tmp_path: Path) -> None:
    first = _moment(tmp_path, 1)
    second = _moment(tmp_path, 2)
    second.vision = _validate({"description": "Already described"})
    script = VideoScript(duration=20.0, moments=[first, second])
    updates: list[str] = []

    result = describe_script(
        script,
        tmp_path,
        StubVision(),
        on_update=lambda current: updates.append(current.moments[0].moment_id),
    )

    assert result.described == 1
    assert result.failed == 0
    assert first.vision is not None
    assert first.vision.on_screen_text == "RESULTS"
    assert updates == ["m_000001"]


def test_describe_script_records_unreadable_frames(tmp_path: Path) -> None:
    moment = Moment(
        moment_id="m_000001",
        t_start=0.0,
        t_end=1.0,
        transcript="",
        frames=["frames/missing.jpg"],
    )
    result = describe_script(VideoScript(duration=1.0, moments=[moment]), tmp_path, StubVision())
    assert result.described == 0
    assert result.failed == 1
    assert "none could be read" in result.warnings[0]


def test_describe_script_tolerates_provider_failure(tmp_path: Path) -> None:
    moment = _moment(tmp_path)
    script = VideoScript(duration=10.0, moments=[moment])
    provider = StubVision([ProviderError("down"), ProviderError("down"), ProviderError("down")])
    result = describe_script(script, tmp_path, provider)
    assert result.described == 0
    assert result.failed == 1
    assert "vision failed" in result.warnings[0]


def test_describe_moment_multi_image_success(tmp_path: Path) -> None:
    moment = _moment(tmp_path)
    second = tmp_path / "frames" / "second.jpg"
    second.write_bytes(b"\xff\xd8second\xff\xd9")
    provider = StubVision()
    vision = describe_moment(
        provider,
        moment,
        [tmp_path / "frames" / "m_000001_0.jpg", second],
        "Describe",
        SCHEMA,
    )
    assert vision.description
    assert provider.calls == [2]


def _frames(tmp_path: Path, count: int) -> list[Path]:
    paths: list[Path] = []
    for index in range(count):
        frame = tmp_path / "frames" / f"batch_{index}.jpg"
        frame.parent.mkdir(parents=True, exist_ok=True)
        frame.write_bytes(b"\xff\xd8frame\xff\xd9")
        paths.append(frame)
    return paths


def test_describe_moment_respects_batch_images(tmp_path: Path) -> None:
    provider = StubVision()
    describe_moment(
        provider,
        _moment(tmp_path),
        _frames(tmp_path, 3),
        "Describe",
        SCHEMA,
        batch_images=1,
    )
    assert provider.calls == [1, 1, 1]


def test_describe_moment_merges_partial_batches(tmp_path: Path) -> None:
    provider = StubVision(
        [
            {"description": "first batch"},
            ProviderError("bad frame"),
            ProviderError("bad frame"),
        ]
    )
    vision = describe_moment(
        provider,
        _moment(tmp_path),
        _frames(tmp_path, 3),
        "Describe",
        SCHEMA,
        batch_images=2,
    )
    assert "first batch" in vision.description
    assert provider.calls == [2, 1, 1]


def test_describe_moment_falls_back_to_one_by_one(tmp_path: Path) -> None:
    moment = _moment(tmp_path)
    second = tmp_path / "frames" / "second.jpg"
    second.write_bytes(b"\xff\xd8second\xff\xd9")
    provider = StubVision(
        [
            ProviderError("bad json"),
            ProviderError("bad json"),
            {"description": "first frame"},
            {"description": "second frame"},
        ]
    )
    vision = describe_moment(
        provider,
        moment,
        [tmp_path / "frames" / "m_000001_0.jpg", second],
        "Describe",
        SCHEMA,
    )
    assert "first frame" in vision.description
    assert "second frame" in vision.description
    assert provider.calls == [2, 2, 1, 1]


def test_describe_moment_raises_when_every_attempt_fails(tmp_path: Path) -> None:
    moment = _moment(tmp_path)
    provider = StubVision([ProviderError("bad"), ProviderError("bad")])
    with pytest.raises(ProviderError, match="frame 1"):
        describe_moment(
            provider,
            moment,
            [tmp_path / "frames" / "m_000001_0.jpg"],
            "Describe",
            SCHEMA,
            max_attempts=2,
        )


def test_describe_moment_requires_images(tmp_path: Path) -> None:
    with pytest.raises(ProviderError, match="no images"):
        describe_moment(StubVision(), _moment(tmp_path), [], "Describe", SCHEMA)


def test_validate_and_clean_lists_are_bounded() -> None:
    vision = _validate(
        {
            "description": "  A   chart  ",
            "on_screen_text": "RESULTS",
            "entities": ["Northwind", "Northwind", "  ", 42],
            "numbers": ["42%", "42%"],
        }
    )
    assert vision.description == "A chart"
    assert vision.content_type == "unknown"
    assert vision.entities == ["Northwind", "42"]
    assert _clean_list("not-a-list") == []
    assert len(_clean_list([f"item-{index}" for index in range(100)])) == 40


def test_merge_deduplicates_and_limits() -> None:
    left = _validate({"description": "A chart", "entities": ["A"], "numbers": ["1"]})
    right = _validate({"description": "A chart", "entities": ["A", "B"], "numbers": ["1", "2"]})
    merged = _merge([left, right])
    assert merged.description == "A chart"
    assert merged.entities == ["A", "B"]
    assert merged.numbers == ["1", "2"]


def test_resolve_frames_rejects_escape_and_non_images(tmp_path: Path) -> None:
    job_dir = tmp_path / "job"
    job_dir.mkdir()
    outside = tmp_path / "secret.jpg"
    outside.write_bytes(b"secret")
    (job_dir / "notes.txt").write_text("not an image")
    moment = Moment(
        moment_id="m_000001",
        t_start=0.0,
        t_end=1.0,
        transcript="",
        frames=["../secret.jpg", "notes.txt", "frames/ok.jpg"],
    )
    (job_dir / "frames").mkdir()
    (job_dir / "frames" / "ok.jpg").write_bytes(b"\xff\xd8ok\xff\xd9")
    resolved = _resolve_frames(moment, job_dir)
    assert [path.name for path in resolved] == ["ok.jpg"]
