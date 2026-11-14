# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Hypothesis properties for evidence invariants.

The deterministic generators in ``test_properties.py`` cover numeric edge cases.
These tests search the input space for invariants that must hold for *every*
report: citations never survive without an existing Moment, quotes stay
verbatim, and Moment windows stay inside the video.
"""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from video_t_research.models import (
    Chapter,
    Claim,
    Moment,
    Quote,
    ResearchDoc,
    Transcription,
    TranscriptSegment,
    VideoScript,
)
from video_t_research.pipeline.moments import build_moments
from video_t_research.synthesis import validate_report

WORDS = st.text(
    alphabet=st.characters(whitelist_categories=("Ll", "Lu", "Nd"), whitelist_characters=" "),
    min_size=0,
    max_size=60,
)


def _script(duration: float, transcripts: list[str]) -> VideoScript:
    moments = []
    for index, text in enumerate(transcripts):
        start = min(duration, index * (duration / max(1, len(transcripts))))
        end = min(duration, start + duration / max(1, len(transcripts)))
        moments.append(
            Moment(moment_id=f"m_{index + 1:06d}", t_start=start, t_end=end, transcript=text)
        )
    return VideoScript(duration=duration, moments=moments)


@settings(max_examples=60, deadline=None)
@given(
    duration=st.floats(min_value=1.0, max_value=500.0, allow_nan=False, allow_infinity=False),
    transcripts=st.lists(WORDS, min_size=1, max_size=6),
    quote_texts=st.lists(WORDS, min_size=0, max_size=8),
)
def test_validated_quotes_are_always_verbatim(
    duration: float, transcripts: list[str], quote_texts: list[str]
) -> None:
    script = _script(duration, transcripts)
    valid_ids = [moment.moment_id for moment in script.moments]
    quotes = [
        Quote(text=text, moment_id=valid_ids[index % len(valid_ids)])
        for index, text in enumerate(quote_texts)
    ]
    report = ResearchDoc(
        title="Property",
        tldr="Property report.",
        executive_summary="Property summary.",
        chapters=[
            Chapter(
                title="Chapter",
                t_start=0.0,
                t_end=duration,
                summary="Summary.",
                quotes=quotes,
            )
        ],
    )

    cleaned = validate_report(report, script)

    moment_map = script.moment_map()
    for quote in cleaned.chapters[0].quotes:
        assert quote.moment_id in moment_map
        transcript = " ".join(moment_map[quote.moment_id].transcript.casefold().split())
        assert " ".join(quote.text.casefold().split()) in transcript


@settings(max_examples=60, deadline=None)
@given(
    duration=st.floats(min_value=0.1, max_value=1000.0, allow_nan=False, allow_infinity=False),
    start=st.floats(min_value=0.0, max_value=2000.0, allow_nan=False, allow_infinity=False),
    end=st.floats(min_value=0.0, max_value=2000.0, allow_nan=False, allow_infinity=False),
)
def test_validated_chapters_stay_inside_the_video(
    duration: float, start: float, end: float
) -> None:
    script = _script(duration, ["Evidence."])
    report = ResearchDoc(
        title="Property",
        tldr="Property report.",
        executive_summary="Property summary.",
        chapters=[Chapter(title="Chapter", t_start=start, t_end=end, summary="Summary.")],
    )

    cleaned = validate_report(report, script)

    chapter = cleaned.chapters[0]
    assert 0.0 <= chapter.t_start <= chapter.t_end <= duration


@settings(max_examples=40, deadline=None)
@given(
    duration=st.floats(min_value=0.5, max_value=600.0, allow_nan=False, allow_infinity=False),
    texts=st.lists(WORDS, min_size=1, max_size=8),
)
def test_moments_never_exceed_the_source_duration(duration: float, texts: list[str]) -> None:
    segments = []
    step = duration / len(texts)
    for index, text in enumerate(texts):
        start = index * step
        end = min(duration, start + step)
        segments.append(TranscriptSegment(start=start, end=end, text=text or "word"))
    transcription = Transcription(segments=segments, language="en")

    moments = build_moments(transcription, duration)

    for moment in moments:
        assert 0.0 <= moment.t_start <= moment.t_end <= duration
        assert moment.moment_id.startswith("m_")
    ids = [moment.moment_id for moment in moments]
    assert len(ids) == len(set(ids))


@settings(max_examples=60, deadline=None)
@given(
    transcript=WORDS,
    claim_texts=st.lists(WORDS, min_size=0, max_size=5),
)
def test_claims_without_surviving_evidence_are_dropped(
    transcript: str, claim_texts: list[str]
) -> None:
    script = _script(30.0, [transcript or "evidence"])
    claims = [
        Claim(text=text or "claim", moment_ids=["m_000001" if index % 2 == 0 else "missing"])
        for index, text in enumerate(claim_texts)
    ]
    report = ResearchDoc(
        title="Property",
        tldr="Property report.",
        executive_summary="Property summary.",
        claims=claims,
    )

    cleaned = validate_report(report, script)

    for claim in cleaned.claims:
        assert claim.moment_ids
        assert all(moment_id in script.moment_map() for moment_id in claim.moment_ids)
