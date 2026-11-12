# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Transcript merging, overlap deduplication, and hallucination tests."""

from __future__ import annotations

from video_t_research.models import (
    Transcription,
    TranscriptSegment,
    WordTiming,
)
from video_t_research.pipeline.audio import AudioChunk
from video_t_research.pipeline.transcribe import (
    ChunkResult,
    merge_chunk_transcriptions,
)


def _chunk(index: int, start: float, end: float) -> AudioChunk:
    return AudioChunk(index=index, start=start, end=end, path=f"chunk_{index:05d}.wav")


def _segment(
    text: str,
    start: float,
    end: float,
    *,
    no_speech: float | None = None,
) -> TranscriptSegment:
    words = [WordTiming(text=word, start=start, end=end) for word in text.split()]
    return TranscriptSegment(
        text=text,
        start=start,
        end=end,
        words=words,
        no_speech_prob=no_speech,
    )


def test_empty_merge_returns_empty_transcription() -> None:
    merged = merge_chunk_transcriptions([])

    assert merged.segments == []
    assert merged.language is None


def test_chunk_times_are_shifted_into_video_time() -> None:
    first = ChunkResult(
        chunk=_chunk(0, 0.0, 10.0),
        transcription=Transcription(
            segments=[_segment("Opening remarks.", 0.0, 2.0)],
            language="en",
            language_probability=0.9,
        ),
    )
    second = ChunkResult(
        chunk=_chunk(1, 10.0, 20.0),
        transcription=Transcription(
            segments=[_segment("Second section begins.", 0.5, 3.0)],
            language="en",
            language_probability=0.7,
        ),
    )

    merged = merge_chunk_transcriptions([first, second])

    assert [segment.text for segment in merged.segments] == [
        "Opening remarks.",
        "Second section begins.",
    ]
    assert merged.segments[1].start == 10.5
    assert merged.language == "en"
    assert merged.language_probability == 0.8


def test_overlap_repeats_are_removed() -> None:
    sentence = "The supply chain risk is component delay."
    first = ChunkResult(
        chunk=_chunk(0, 0.0, 10.0),
        transcription=Transcription(
            segments=[
                _segment("Revenue grew 42 percent.", 1.0, 4.0),
                _segment(sentence, 8.0, 10.0),
            ],
            language="en",
        ),
    )
    second = ChunkResult(
        chunk=_chunk(1, 8.0, 18.0),
        transcription=Transcription(
            segments=[
                _segment(sentence, 0.1, 2.0),
                _segment("Logistics cost is rising.", 2.2, 6.0),
            ],
            language="en",
        ),
    )

    merged = merge_chunk_transcriptions([first, second])

    texts = [segment.text for segment in merged.segments]
    assert texts.count(sentence) == 1
    assert "Revenue grew 42 percent." in texts
    assert "Logistics cost is rising." in texts


def test_repeated_silence_hallucinations_are_dropped() -> None:
    result = ChunkResult(
        chunk=_chunk(0, 0.0, 30.0),
        transcription=Transcription(
            segments=[
                _segment("Thank you for watching.", 0.0, 1.0, no_speech=0.1),
                _segment("Thank you for watching.", 1.5, 2.5, no_speech=0.1),
                _segment("Thank you for watching.", 3.0, 4.0, no_speech=0.1),
                _segment("Real content stays.", 5.0, 8.0, no_speech=0.1),
            ],
            language="en",
        ),
    )

    merged = merge_chunk_transcriptions([result])

    assert [segment.text for segment in merged.segments] == ["Real content stays."]


def test_high_silence_probability_speech_is_dropped() -> None:
    result = ChunkResult(
        chunk=_chunk(0, 0.0, 20.0),
        transcription=Transcription(
            segments=[
                _segment("Background noise words.", 0.0, 2.0, no_speech=0.95),
                _segment("Actual narration continues.", 3.0, 7.0, no_speech=0.1),
            ],
            language="en",
        ),
    )

    merged = merge_chunk_transcriptions([result])

    assert [segment.text for segment in merged.segments] == ["Actual narration continues."]


def test_overlapping_timeline_is_repaired() -> None:
    result = ChunkResult(
        chunk=_chunk(0, 0.0, 20.0),
        transcription=Transcription(
            segments=[
                _segment("First sentence here.", 5.0, 10.0),
                _segment("Second sentence here.", 8.0, 12.0),
            ],
            language="en",
        ),
    )

    merged = merge_chunk_transcriptions([result])

    starts = [segment.start for segment in merged.segments]
    ends = [segment.end for segment in merged.segments]
    assert starts == sorted(starts)
    assert ends == sorted(ends)
    assert merged.segments[1].start >= merged.segments[0].start
