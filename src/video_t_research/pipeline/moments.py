# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Sentence-safe Moment construction.

A Moment is the evidence unit used by vision, synthesis, and citations. Moments
target 45 seconds, always stay within 20-60 seconds when speech allows, and never
split a sentence. Silent stretches become visual-only Moments so long videos are
still covered end to end.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from video_t_research.models import (
    Moment,
    Transcription,
    VideoScript,
    WordTiming,
)
from video_t_research.pipeline.frames import FrameExtraction, FrameInfo
from video_t_research.utils.text import split_sentences

TARGET_SECONDS = 45.0
MIN_SECONDS = 20.0
MAX_SECONDS = 60.0
GAP_BREAK_SECONDS = 12.0
MAX_FRAMES_PER_MOMENT = 3


@dataclass(frozen=True)
class _Sentence:
    text: str
    start: float
    end: float


@dataclass
class _Span:
    start: float
    end: float
    text: str


def build_script(
    *,
    job_id: str,
    source_name: str,
    duration: float,
    transcription: Transcription,
    frames: FrameExtraction | None = None,
) -> VideoScript:
    """Build a validated Script from a merged transcript and frame manifest."""
    moments = build_moments(transcription, duration, frames)
    return VideoScript(
        job_id=job_id,
        source_name=source_name,
        duration=round(max(0.0, duration), 3),
        language=transcription.language,
        moments=moments,
    )


def build_moments(
    transcription: Transcription,
    duration: float,
    frames: FrameExtraction | None = None,
) -> list[Moment]:
    """Create sentence-safe, frame-backed Moments for one video."""
    if duration <= 0:
        return []
    sentences = sentence_units(transcription)
    spans = _text_spans(sentences)
    if duration:
        spans = _fill_gaps(spans, duration)
    spans = sorted(spans, key=lambda span: (span.start, span.end))

    frame_items = frames.frames if frames is not None else []
    moments: list[Moment] = []
    for span in spans:
        start = max(0.0, min(span.start, duration))
        end = max(start, min(span.end, duration))
        if end - start <= 0.01:
            continue
        selected = frames_for_window(frame_items, start, end)
        moments.append(
            Moment(
                moment_id=f"m_{len(moments) + 1:06d}",
                t_start=min(round(start, 3), duration),
                t_end=min(round(end, 3), duration),
                transcript=span.text,
                frames=[frame.path for frame in selected],
            )
        )
    return moments


def sentence_units(transcription: Transcription) -> list[_Sentence]:
    """Split transcript segments into sentences with aligned timestamps."""
    units: list[_Sentence] = []
    for segment in transcription.segments:
        text = segment.text.strip()
        if not text:
            continue
        sentences = split_sentences(text) or [text]
        if len(sentences) == 1:
            units.append(_Sentence(text=text, start=segment.start, end=segment.end))
            continue
        if segment.words:
            units.extend(
                _align_sentences_to_words(sentences, segment.words, segment.start, segment.end)
            )
        else:
            units.extend(_interpolate_sentences(sentences, segment.start, segment.end))
    units.sort(key=lambda unit: (unit.start, unit.end))
    return [unit for unit in units if unit.end > unit.start and unit.text.strip()]


def _align_sentences_to_words(
    sentences: list[str],
    words: list[WordTiming],
    segment_start: float,
    segment_end: float,
) -> list[_Sentence]:
    units: list[_Sentence] = []
    cursor = 0
    total_words = len(words)
    for index, sentence in enumerate(sentences):
        expected = max(1, len(sentence.split()))
        remaining_sentences = len(sentences) - index - 1
        remaining_words = total_words - cursor
        take = (
            expected
            if remaining_sentences == 0
            else min(expected, max(0, remaining_words - remaining_sentences))
        )
        chunk = words[cursor : cursor + take]
        cursor += take
        if chunk:
            units.append(
                _Sentence(
                    text=sentence,
                    start=max(segment_start, float(chunk[0].start)),
                    end=max(segment_start, float(chunk[-1].end)),
                )
            )
        else:
            fraction = index / max(1, len(sentences))
            fallback_start = segment_start + (segment_end - segment_start) * fraction
            units.append(_Sentence(text=sentence, start=fallback_start, end=fallback_start + 0.5))
    return units


def _interpolate_sentences(sentences: list[str], start: float, end: float) -> list[_Sentence]:
    lengths = [max(1, len(sentence)) for sentence in sentences]
    total = sum(lengths)
    units: list[_Sentence] = []
    cursor = start
    for sentence, length in zip(sentences, lengths, strict=True):
        duration = max(0.01, (end - start) * (length / total))
        units.append(_Sentence(text=sentence, start=cursor, end=min(end, cursor + duration)))
        cursor += duration
    return units


def _text_spans(sentences: list[_Sentence]) -> list[_Span]:
    spans: list[_Span] = []
    current: list[_Sentence] = []
    start = 0.0
    end = 0.0

    def flush() -> None:
        nonlocal current, start, end
        if not current:
            return
        spans.append(_Span(start=start, end=end, text=" ".join(item.text for item in current)))
        current = []

    for sentence in sentences:
        if sentence.end <= sentence.start:
            continue
        if current:
            current_duration = end - start
            gap = sentence.start - end
            projected = sentence.end - start
            if current_duration >= MIN_SECONDS and (
                gap >= GAP_BREAK_SECONDS or projected > MAX_SECONDS
            ):
                flush()
        if not current:
            start = sentence.start
            end = sentence.end
        else:
            end = max(end, sentence.end)
        current.append(sentence)
        if end - start >= TARGET_SECONDS:
            flush()
    flush()
    return spans


def _fill_gaps(spans: list[_Span], duration: float) -> list[_Span]:
    """Cover silent regions with visual-only Moments and absorb tiny gaps."""
    if not spans:
        return _split_window(0.0, duration, "")
    ordered = sorted(spans, key=lambda span: (span.start, span.end))
    filled: list[_Span] = []
    cursor = 0.0
    for span in ordered:
        if span.start > cursor:
            gap = span.start - cursor
            if gap < MIN_SECONDS and filled:
                filled[-1].end = span.start
            elif gap < MIN_SECONDS:
                span.start = cursor
            elif gap >= MIN_SECONDS:
                filled.extend(_split_window(cursor, span.start, ""))
        filled.append(span)
        cursor = max(cursor, span.end)
    if cursor < duration:
        trailing = duration - cursor
        if trailing < MIN_SECONDS and filled:
            filled[-1].end = duration
        elif trailing >= MIN_SECONDS:
            filled.extend(_split_window(cursor, duration, ""))
        elif not filled:
            filled.append(_Span(0.0, duration, ""))
    return filled


def _split_window(start: float, end: float, text: str) -> list[_Span]:
    length = end - start
    if length <= 0:
        return []
    if length <= MAX_SECONDS + 0.5:
        return [_Span(start=start, end=end, text=text)]
    count = max(1, math.ceil(length / MAX_SECONDS))
    while count > 1 and length / count < MIN_SECONDS:
        count -= 1
    step = length / count
    return [
        _Span(start=start + index * step, end=start + (index + 1) * step, text=text)
        for index in range(count)
    ]


def frames_for_window(
    frames: list[FrameInfo],
    start: float,
    end: float,
    *,
    limit: int = MAX_FRAMES_PER_MOMENT,
) -> list[FrameInfo]:
    """Select at most ``limit`` frames inside a window, evenly spaced."""
    inside = [frame for frame in frames if start - 0.05 <= frame.timestamp <= end + 0.05]
    if not inside:
        return []
    if len(inside) <= limit:
        return inside
    indexes = sorted({round(index * (len(inside) - 1) / (limit - 1)) for index in range(limit)})
    return [inside[index] for index in indexes]
