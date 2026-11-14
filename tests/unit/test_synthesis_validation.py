# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Report validation must not ship structured claims without evidence."""

from __future__ import annotations

from video_t_research.models import (
    ActionItem,
    Chapter,
    Claim,
    FAQItem,
    Moment,
    NumberStat,
    OpenQuestion,
    Quote,
    ResearchDoc,
    ResearchEntity,
    VideoScript,
)
from video_t_research.synthesis import validate_report


def _script() -> VideoScript:
    return VideoScript(
        duration=60.0,
        moments=[
            Moment(
                moment_id="m_000001",
                t_start=0.0,
                t_end=60.0,
                transcript="Valid quote. Evidence about the Northwind project.",
            )
        ],
    )


def _report() -> ResearchDoc:
    return ResearchDoc(
        title="Report",
        tldr="A report.",
        executive_summary="A summary.",
        chapters=[
            Chapter(
                title="Chapter",
                t_start=0.0,
                t_end=60.0,
                summary="Summary.",
                quotes=[
                    Quote(text="Valid quote.", moment_id="m_000001"),
                    Quote(text="Invalid quote.", moment_id="missing"),
                ],
            )
        ],
        claims=[
            Claim(text="Valid claim.", moment_ids=["m_000001"]),
            Claim(text="Invalid claim.", moment_ids=["missing"]),
            Claim(text="Empty claim.", moment_ids=[]),
        ],
        entities=[
            ResearchEntity(name="Valid", moment_ids=["m_000001"]),
            ResearchEntity(name="Invalid", moment_ids=["missing"]),
            ResearchEntity(name="Empty", moment_ids=[]),
        ],
        numbers_and_stats=[
            NumberStat(label="Valid", value="1", moment_id="m_000001"),
            NumberStat(label="Invalid", value="2", moment_id="missing"),
            NumberStat(label="Uncited", value="3", moment_id=None),
        ],
        action_items=[
            ActionItem(text="Valid action.", moment_ids=["m_000001"]),
            ActionItem(text="Invalid action.", moment_ids=["missing"]),
            ActionItem(text="Empty action."),
        ],
        open_questions=[
            OpenQuestion(text="Valid question.", moment_ids=["m_000001"]),
            OpenQuestion(text="Invalid question.", moment_ids=["missing"]),
        ],
        faq=[
            FAQItem(question="Valid?", answer="Yes.", moment_ids=["m_000001"]),
            FAQItem(question="Invalid?", answer="No.", moment_ids=["missing"]),
        ],
    )


def test_validate_report_drops_every_uncited_structured_claim() -> None:
    cleaned = validate_report(_report(), _script())

    assert [quote.text for quote in cleaned.chapters[0].quotes] == ["Valid quote."]
    assert [claim.text for claim in cleaned.claims] == ["Valid claim."]
    assert [entity.name for entity in cleaned.entities] == ["Valid"]
    assert [number.label for number in cleaned.numbers_and_stats] == ["Valid"]
    assert [action.text for action in cleaned.action_items] == ["Valid action."]
    assert [question.text for question in cleaned.open_questions] == ["Valid question."]
    assert [item.question for item in cleaned.faq] == ["Valid?"]


def test_validate_report_clamps_chapters_to_video_duration() -> None:
    report = _report()
    report.chapters[0].t_start = -4.0
    report.chapters[0].t_end = 900.0
    cleaned = validate_report(report, _script())
    assert cleaned.chapters[0].t_start == 0.0
    assert cleaned.chapters[0].t_end == 60.0


def test_validate_report_drops_paraphrased_and_fabricated_quotes() -> None:
    report = _report()
    report.chapters[0].quotes = [
        Quote(text="Valid quote.", moment_id="m_000001"),
        Quote(text="Revenue grew 42 percent.", moment_id="m_000001"),
        Quote(text="The Northwind project succeeded.", moment_id="m_000001"),
    ]

    cleaned = validate_report(report, _script())

    assert [quote.text for quote in cleaned.chapters[0].quotes] == ["Valid quote."]


def test_validate_report_accepts_verbatim_quote_with_different_spacing() -> None:
    report = _report()
    report.chapters[0].quotes = [
        Quote(text="Evidence   about the Northwind project.", moment_id="m_000001"),
    ]

    cleaned = validate_report(report, _script())

    assert [quote.text for quote in cleaned.chapters[0].quotes] == [
        "Evidence   about the Northwind project."
    ]
