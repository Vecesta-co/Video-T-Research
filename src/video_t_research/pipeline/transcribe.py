# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Chunked transcription merging and hallucination filtering.

Audio chunks overlap by two seconds, so consecutive transcripts repeat a little
speech. This module offsets each chunk into global video time, removes repeated
boundary segments, repairs impossible word timings, and drops the classic
Whisper hallucinations (silence boilerplate, repeated loops, music notes).
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from video_t_research.models import (
    Transcription,
    TranscriptSegment,
    WordTiming,
)
from video_t_research.pipeline.audio import AudioChunk
from video_t_research.pipeline.progress import ProgressCallback, ProgressTracker
from video_t_research.providers.base import STTProvider
from video_t_research.utils.text import normalise_whitespace

_HALLUCINATIONS = {
    "thank you for watching",
    "thanks for watching",
    "thank you for watching!",
    "thanks for watching!",
    "please subscribe",
    "please subscribe to my channel",
    "subscribe to my channel",
    "like and subscribe",
    "like and subscribe!",
    "see you next time",
    "see you in the next video",
    "subtitles by the amara.org community",
    "字幕由amara.org社区提供",
    "amara.org",
    "you",
}
_MUSIC = re.compile(r"^[\s♪♫\[\]()\-\u2013\u2014.,!?\u2026]*$")
_WORD = re.compile(r"[^\W_]+", re.UNICODE)


@dataclass(frozen=True)
class ChunkResult:
    """Transcription for one audio chunk."""

    chunk: AudioChunk
    transcription: Transcription


def transcribe_chunks(
    chunks: list[AudioChunk],
    provider: STTProvider,
    audio_dir: Path,
    *,
    language: str | None = None,
    progress: ProgressCallback | None = None,
) -> Transcription:
    """Transcribe every audio chunk and merge the overlapping results."""
    results: list[ChunkResult] = []
    tracker = ProgressTracker(
        "stt", len(chunks), progress, start=0.02, span=0.95, label="Transcribing audio"
    )
    for chunk in chunks:
        audio_path = audio_dir / chunk.path
        transcription = provider.transcribe(audio_path, language=language)
        results.append(ChunkResult(chunk=chunk, transcription=transcription))
        tracker.advance(message=f"Transcribed chunk {chunk.index + 1}/{len(chunks)}")
    return merge_chunk_transcriptions(results)


def merge_chunk_transcriptions(results: list[ChunkResult]) -> Transcription:
    """Merge chunk-local transcripts into one global, de-duplicated transcript."""
    if not results:
        return Transcription(segments=[], language=None)

    offset_segments: list[TranscriptSegment] = []
    chunk_spans: list[tuple[float, float]] = []
    languages: Counter[str] = Counter()
    probabilities: list[float] = []

    for result in results:
        chunk = result.chunk
        chunk_spans.append((chunk.start, chunk.end))
        if result.transcription.language:
            languages[result.transcription.language] += 1
        if result.transcription.language_probability is not None:
            probabilities.append(result.transcription.language_probability)
        for segment in result.transcription.segments:
            shifted = _shift_segment(segment, chunk.start)
            if shifted is not None:
                offset_segments.append(shifted)

    ordered = sorted(offset_segments, key=lambda segment: (segment.start, segment.end))
    deduped = _remove_boundary_duplicates(ordered, chunk_spans)
    cleaned = _guard_hallucinations(deduped)
    cleaned = _merge_adjacent_duplicates(cleaned)
    cleaned = _repair_timeline(cleaned)

    language = languages.most_common(1)[0][0] if languages else None
    probability = sum(probabilities) / len(probabilities) if probabilities else None
    return Transcription(
        segments=cleaned,
        language=language,
        language_probability=round(probability, 3) if probability is not None else None,
    )


def _shift_segment(segment: TranscriptSegment, offset: float) -> TranscriptSegment | None:
    start = max(0.0, segment.start + offset)
    end = max(start, segment.end + offset)
    words = [
        WordTiming(
            text=word.text,
            start=max(0.0, word.start + offset),
            end=max(0.0, word.end + offset),
        )
        for word in segment.words
        if word.text.strip()
    ]
    words.sort(key=lambda word: (word.start, word.end))
    text = normalise_whitespace(segment.text)
    if not text and words:
        text = " ".join(word.text for word in words)
    if not text:
        return None
    return TranscriptSegment(
        start=round(start, 3),
        end=round(end, 3),
        text=text,
        words=words,
        no_speech_prob=segment.no_speech_prob,
    )


def _remove_boundary_duplicates(
    segments: list[TranscriptSegment],
    chunk_spans: list[tuple[float, float]],
) -> list[TranscriptSegment]:
    """Drop repeats that the two-second overlap introduced at chunk boundaries."""
    if len(chunk_spans) <= 1:
        return segments
    boundary_zones = [(max(0.0, end - 2.5), end + 0.5) for _start, end in chunk_spans[:-1]]
    kept: list[TranscriptSegment] = []
    for segment in segments:
        duplicate = False
        for previous in reversed(kept[-4:]):
            if previous.start > segment.start + 1.0:
                continue
            near_boundary = any(low <= segment.start <= high for low, high in boundary_zones)
            if not near_boundary:
                continue
            if _similar_text(previous.text, segment.text):
                duplicate = True
                break
        if not duplicate:
            kept.append(segment)
    return kept


def _similar_text(left: str, right: str) -> bool:
    left_tokens = _tokens(left)
    right_tokens = _tokens(right)
    if not left_tokens or not right_tokens:
        return False
    if left_tokens == right_tokens:
        return True
    shorter, longer = sorted((left_tokens, right_tokens), key=len)
    if len(shorter) < 3:
        return False
    if len(shorter) / len(longer) < 0.6:
        return False
    overlap = len(set(shorter) & set(longer))
    return overlap / len(set(shorter) | set(longer)) >= 0.75


def _tokens(text: str) -> list[str]:
    return [match.group(0).lower() for match in _WORD.finditer(text)]


def _guard_hallucinations(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Remove silence artefacts while keeping genuine short speech."""
    text_counts = Counter(_normalise_for_match(segment.text) for segment in segments)
    guarded: list[TranscriptSegment] = []
    for segment in segments:
        text = normalise_whitespace(segment.text)
        normalised = _normalise_for_match(text)
        if not normalised or _MUSIC.match(text):
            continue
        if normalised in _HALLUCINATIONS and _looks_like_hallucination(segment, text_counts):
            continue
        if segment.no_speech_prob is not None and segment.no_speech_prob >= 0.85:
            continue
        if (
            segment.no_speech_prob is not None
            and segment.no_speech_prob >= 0.55
            and len(_tokens(text)) <= 2
            and segment.end - segment.start < 1.5
        ):
            continue
        if text_counts[normalised] >= 3 and segment.end - segment.start < 2.5:
            continue
        guarded.append(segment)
    return guarded


def _looks_like_hallucination(segment: TranscriptSegment, counts: Counter[str]) -> bool:
    if counts[_normalise_for_match(segment.text)] >= 2:
        return True
    if segment.no_speech_prob is not None and segment.no_speech_prob >= 0.25:
        return True
    return segment.end - segment.start < 4.0


def _normalise_for_match(text: str) -> str:
    normalised = normalise_whitespace(text).lower()
    normalised = re.sub(r"[^\w\s]", "", normalised)
    return re.sub(r"\s+", " ", normalised).strip()


def _merge_adjacent_duplicates(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    merged: list[TranscriptSegment] = []
    for segment in segments:
        if merged and _normalise_for_match(merged[-1].text) == _normalise_for_match(segment.text):
            previous = merged[-1]
            if segment.start - previous.end < 2.5:
                keep_longer = len(segment.text) > len(previous.text)
                merged[-1] = TranscriptSegment(
                    start=previous.start,
                    end=max(previous.end, segment.end),
                    text=segment.text if keep_longer else previous.text,
                    words=segment.words if keep_longer else previous.words,
                    no_speech_prob=min(
                        value
                        for value in (previous.no_speech_prob, segment.no_speech_prob)
                        if value is not None
                    )
                    if previous.no_speech_prob is not None or segment.no_speech_prob is not None
                    else None,
                )
                continue
        merged.append(segment)
    return merged


def _repair_timeline(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Ensure segment and word times are ordered and non-negative."""
    repaired: list[TranscriptSegment] = []
    cursor = 0.0
    for segment in segments:
        start = max(cursor, segment.start)
        end = max(start + 0.01, segment.end)
        words: list[WordTiming] = []
        word_cursor = start
        for word in segment.words:
            word_start = max(word_cursor, word.start, start)
            word_end = max(word_start + 0.001, min(word.end, end + 0.5))
            if word_start >= end + 0.5:
                break
            words.append(
                WordTiming(
                    text=word.text,
                    start=round(word_start, 3),
                    end=round(word_end, 3),
                )
            )
            word_cursor = word_end
        repaired.append(
            TranscriptSegment(
                start=round(start, 3),
                end=round(min(end, max(start + 0.01, word_cursor)), 3) if words else round(end, 3),
                text=segment.text,
                words=words,
                no_speech_prob=segment.no_speech_prob,
            )
        )
        cursor = repaired[-1].end
    return repaired
