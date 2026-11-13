# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Deterministic property tests for time alignment and chunk merging.

The generators use a fixed seed so failures are reproducible. Each property is
checked over hundreds of randomised inputs instead of a handful of examples.
"""

# ruff: noqa: S311 - seeded PRNG is intentional and non-cryptographic.

from __future__ import annotations

import itertools
import random
from collections import Counter

import numpy as np

from video_t_research.models import (
    Transcription,
    TranscriptSegment,
    WordTiming,
)
from video_t_research.pipeline.audio import (
    CHUNK_OVERLAP_SECONDS,
    CHUNK_TARGET_SECONDS,
    AudioChunk,
    _plan_chunks,
)
from video_t_research.pipeline.transcribe import (
    ChunkResult,
    _merge_adjacent_duplicates,
    _normalise_for_match,
    _repair_timeline,
    _shift_segment,
    _similar_text,
    merge_chunk_transcriptions,
)

WORDS = ["alpha", "beta", "gamma", "delta", "evidence", "revenue", "risk", "42%"]


def _segment(rng: random.Random) -> TranscriptSegment:
    start = rng.uniform(0.0, 120.0)
    end = start + rng.uniform(0.0, 12.0)
    words = []
    for _ in range(rng.randint(0, 4)):
        word_start = rng.uniform(0.0, start + 6.0)
        words.append(
            WordTiming(
                text=rng.choice(WORDS),
                start=word_start,
                end=word_start + rng.uniform(0.0, 3.0),
            )
        )
    text = " ".join(word.text for word in words) or rng.choice(WORDS)
    return TranscriptSegment(
        start=start,
        end=end,
        text=text,
        words=words,
        no_speech_prob=rng.choice([None, 0.0, 0.2, 0.9]),
    )


def test_shifted_segments_are_non_negative_and_ordered() -> None:
    rng = random.Random(2026)
    for _ in range(500):
        offset = rng.uniform(0.0, 90.0)
        shifted = _shift_segment(_segment(rng), offset)
        assert shifted is not None
        assert shifted.start >= 0.0
        assert shifted.end >= shifted.start
        assert shifted.text == shifted.text.strip()
        assert shifted.text
        starts = [(word.start, word.end) for word in shifted.words]
        assert starts == sorted(starts)
        assert all(word.start >= 0.0 and word.end >= word.start for word in shifted.words)


def test_repair_timeline_never_overlaps_or_goes_backwards() -> None:
    rng = random.Random(7)
    for _ in range(500):
        segments = [_segment(rng) for _ in range(rng.randint(0, 8))]
        repaired = _repair_timeline(segments)
        previous_end = -1.0
        for segment in repaired:
            assert segment.start >= 0.0
            assert segment.start >= previous_end
            assert segment.end > segment.start
            word_start = segment.start
            for word in segment.words:
                assert word.start >= word_start
                assert word.start >= segment.start
                assert word.end >= word.start
                assert word.start < segment.end + 0.5
                word_start = word.end
            previous_end = segment.end


def test_adjacent_duplicate_merge_leaves_no_duplicate_pairs() -> None:
    rng = random.Random(11)
    for _ in range(300):
        segments = [_segment(rng) for _ in range(rng.randint(0, 10))]
        merged = _merge_adjacent_duplicates(segments)
        for previous, current in itertools.pairwise(merged):
            duplicate = _normalise_for_match(previous.text) == _normalise_for_match(current.text)
            assert not (duplicate and current.start - previous.end < 2.5)


def test_chunk_planner_covers_the_timeline_with_bounded_overlap() -> None:
    rng = random.Random(99)
    for _ in range(300):
        duration = rng.choice([0.1, 20.0, 600.0, 629.0, 630.1, 1800.0, 7200.0])
        duration += rng.uniform(0.0, 5.0)
        rms = [rng.random() for _ in range(rng.randint(0, 4000))]
        plans = _plan_chunks(duration, np.asarray(rms))
        assert plans
        assert plans[0].start == 0.0
        assert plans[-1].end == duration
        for plan in plans:
            assert plan.end > plan.start
            assert plan.start >= 0.0
            assert plan.end <= duration + 1e-9
        for previous, current in itertools.pairwise(plans):
            assert current.start <= previous.end
            assert current.start >= previous.end - CHUNK_OVERLAP_SECONDS - 1e-6
            if previous.end < duration:
                assert previous.end - previous.start >= min(20.0, duration)
        if duration <= CHUNK_TARGET_SECONDS + 30.0:
            assert len(plans) == 1


def _chunk_result(rng: random.Random, index: int, start: float, end: float) -> ChunkResult:
    segments = []
    cursor = 0.0
    for _ in range(rng.randint(0, 4)):
        length = rng.uniform(0.5, max(0.6, end - start - cursor))
        segments.append(
            TranscriptSegment(
                start=cursor,
                end=cursor + length,
                text=rng.choice(["alpha beta", "gamma delta", "evidence 42%"]),
                words=[
                    WordTiming(text="alpha", start=cursor, end=cursor + 0.2),
                ],
            )
        )
        cursor += length + 0.1
    language = rng.choice(["en", "en", "fr", None])
    probability = rng.choice([None, 0.5, 0.99])
    return ChunkResult(
        chunk=AudioChunk(index=index, start=start, end=end, path=f"chunk_{index}.wav"),
        transcription=Transcription(
            segments=segments,
            language=language,
            language_probability=probability,
        ),
    )


def test_merged_chunks_are_globally_ordered_and_non_overlapping() -> None:
    rng = random.Random(1234)
    for _ in range(300):
        results: list[ChunkResult] = []
        cursor = 0.0
        for index in range(rng.randint(0, 5)):
            length = rng.uniform(5.0, 60.0)
            results.append(_chunk_result(rng, index, cursor, cursor + length))
            cursor += length
        merged = merge_chunk_transcriptions(results)

        assert merged.segments == sorted(
            merged.segments, key=lambda segment: (segment.start, segment.end)
        )
        previous_end = -1.0
        for segment in merged.segments:
            assert segment.start >= 0.0
            assert segment.start >= previous_end
            assert segment.end > segment.start
            previous_end = segment.end

        languages = Counter(
            result.transcription.language for result in results if result.transcription.language
        )
        assert merged.language == (languages.most_common(1)[0][0] if languages else None)


def test_empty_merge_is_empty() -> None:
    merged = merge_chunk_transcriptions([])
    assert merged.segments == []
    assert merged.language is None


def test_similar_text_is_symmetric_and_bounded() -> None:
    rng = random.Random(5)
    for _ in range(300):
        left = " ".join(rng.choice(WORDS) for _ in range(rng.randint(0, 8)))
        right = " ".join(rng.choice(WORDS) for _ in range(rng.randint(0, 8)))
        assert _similar_text(left, right) == _similar_text(right, left)
        if _similar_text(left, right):
            assert left.strip()
            assert right.strip()


def test_overlap_duplicate_is_removed() -> None:
    results = [
        ChunkResult(
            chunk=AudioChunk(index=0, start=0.0, end=30.0, path="chunk_1.wav"),
            transcription=Transcription(
                segments=[
                    TranscriptSegment(start=0.0, end=10.0, text="alpha beta gamma"),
                    TranscriptSegment(start=10.0, end=28.5, text="revenue grew 42 percent"),
                ],
                language="en",
            ),
        ),
        ChunkResult(
            chunk=AudioChunk(index=1, start=28.0, end=60.0, path="chunk_2.wav"),
            transcription=Transcription(
                segments=[
                    TranscriptSegment(start=0.0, end=2.5, text="revenue grew 42 percent"),
                    TranscriptSegment(start=2.5, end=20.0, text="risk remains"),
                ],
                language="en",
            ),
        ),
    ]
    merged = merge_chunk_transcriptions(results)
    texts = [segment.text for segment in merged.segments]
    assert texts.count("revenue grew 42 percent") == 1
    assert "risk remains" in texts
