# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Moment construction: sentence safety, duration bounds, and frames."""

from __future__ import annotations

from video_t_research.hardware import ProfileSpec, load_profiles
from video_t_research.models import (
    MomentVision,
    Transcription,
    TranscriptSegment,
    VideoScript,
)
from video_t_research.pipeline.frames import (
    FrameExtraction,
    FrameInfo,
    frame_budget,
    select_timestamps,
)
from video_t_research.pipeline.moments import build_moments, build_script, frames_for_window
from video_t_research.pipeline.scenes import Scene


def _speech(*spans: tuple[float, float, str], language: str = "en") -> Transcription:
    return Transcription(
        segments=[TranscriptSegment(start=start, end=end, text=text) for start, end, text in spans],
        language=language,
    )


def _frame(index: int, timestamp: float) -> FrameInfo:
    return FrameInfo(
        index=index,
        timestamp=timestamp,
        path=f"frames/frame_{index:06d}.jpg",
        dhash="0" * 16,
        width=640,
        height=360,
        size_bytes=100,
    )


def _lite_spec() -> ProfileSpec:
    return load_profiles().profiles["lite"]


def test_build_script_validates_moments_and_language() -> None:
    transcription = _speech((0.0, 30.0, "The quarterly briefing starts now."))

    script = build_script(
        job_id="job1",
        source_name="sample.mp4",
        duration=30.0,
        transcription=transcription,
    )

    assert isinstance(script, VideoScript)
    assert script.language == "en"
    assert len(script.moments) == 1
    assert script.moments[0].moment_id == "m_000001"
    assert script.moments[0].t_start == 0.0
    assert script.moments[0].t_end == 30.0
    assert script.moments[0].duration == 30.0


def test_moments_never_split_sentences_and_respect_duration_bounds() -> None:
    sentences = [
        f"Sentence number {index} explains another part of the briefing." for index in range(12)
    ]
    spans = [
        (index * 10.0, index * 10.0 + 9.0, sentence) for index, sentence in enumerate(sentences)
    ]

    moments = build_moments(_speech(*spans), 120.0)

    assert moments
    assert all(moment.duration <= 60.5 for moment in moments)
    assert all(moment.duration >= 19.0 for moment in moments)
    joined = " ".join(moment.transcript for moment in moments)
    for sentence in sentences:
        assert joined.count(sentence) == 1
    assert all(moment.transcript.rstrip().endswith(".") for moment in moments)


def test_silent_video_gets_visual_only_moments() -> None:
    moments = build_moments(_speech((0.0, 10.0, "A short introduction.")), 100.0)

    assert len(moments) == 3
    assert moments[-1].transcript == ""
    assert all(moment.duration <= 60.5 for moment in moments)
    assert moments[0].t_start == 0.0
    assert moments[-1].t_end == 100.0


def test_short_video_is_one_moment() -> None:
    moments = build_moments(_speech((0.0, 12.0, "A very short clip.")), 12.0)

    assert len(moments) == 1
    assert moments[0].t_end == 12.0


def test_zero_duration_has_no_moments() -> None:
    assert build_moments(_speech((0.0, 5.0, "Hello.")), 0.0) == []


def test_rounding_never_pushes_a_moment_past_the_video_end() -> None:
    moments = build_moments(_speech((0.0, 1.59375, "A short line.")), 1.59375)

    assert moments
    assert moments[-1].t_end <= 1.59375


def test_frames_are_limited_to_three_per_moment() -> None:
    frames = FrameExtraction(
        budget=10,
        interval_seconds=6.0,
        frames=[_frame(index, index * 6.0) for index in range(10)],
    )

    moments = build_moments(_speech((0.0, 55.0, "A long section of narration.")), 55.0, frames)

    assert len(moments[0].frames) == 3
    assert moments[0].frames[0] == "frames/frame_000000.jpg"
    assert moments[0].frames[-1] == "frames/frame_000009.jpg"


def test_frames_for_window_prefers_inside_frames() -> None:
    frames = [_frame(index, float(index)) for index in range(5)]

    selected = frames_for_window(frames, 1.0, 3.0)

    assert [frame.timestamp for frame in selected] == [1.0, 2.0, 3.0]


def test_frame_budget_has_a_minimum_and_respects_profile_maximum() -> None:
    spec = _lite_spec()

    short_count, short_interval = frame_budget(5.0, spec)
    long_count, _ = frame_budget(6.0 * 60.0 * 60.0, spec)

    assert short_count == 3
    assert short_interval == 5.0 / 3.0
    assert long_count == spec.max_frames


def test_select_timestamps_snaps_near_scene_changes() -> None:
    scenes = [Scene(index=0, start=0.0, end=30.0), Scene(index=1, start=30.0, end=80.0)]

    timestamps = select_timestamps(80.0, scenes, budget=4)

    assert len(timestamps) == 4
    assert all(0.0 <= timestamp < 80.0 for timestamp in timestamps)
    assert timestamps == sorted(timestamps)
    assert any(abs(timestamp - 30.5) < 0.01 for timestamp in timestamps)


def test_moment_vision_defaults_are_stable() -> None:
    vision = MomentVision()

    assert vision.content_type == "unknown"
    assert vision.entities == []
