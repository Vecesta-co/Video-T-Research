# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Grounded answering, citation validation, and workspace memory tests."""

from __future__ import annotations

from video_t_research.models import (
    Moment,
    MomentVision,
    VideoScript,
)
from video_t_research.providers.fake import FakeEmbeddingProvider, FakeLLMProvider
from video_t_research.qa import (
    QAService,
    _sanitize_citations,
    resolve_citations,
)
from video_t_research.settings import AppSettings
from video_t_research.store.index import ResearchIndex, SearchHit


def _script(job_id: str = "jobqa") -> VideoScript:
    return VideoScript(
        job_id=job_id,
        source_name="briefing.mp4",
        duration=120.0,
        language="en",
        moments=[
            Moment(
                moment_id="m_000001",
                t_start=0.0,
                t_end=30.0,
                transcript="Revenue grew 42 percent across the Northwind project.",
                frames=["frames/frame_000001.jpg"],
                vision=MomentVision(
                    description="Slides with quarterly results.",
                    on_screen_text="QUARTERLY RESULTS 42% GROWTH",
                    content_type="presentation",
                    entities=["Northwind", "Revenue"],
                    numbers=["42%"],
                ),
            ),
            Moment(
                moment_id="m_000002",
                t_start=30.0,
                t_end=60.0,
                transcript="Supply-chain risk is the main concern for the next quarter.",
                frames=["frames/frame_000002.jpg"],
                vision=MomentVision(
                    description="A supply-chain diagram.",
                    on_screen_text="RISK REGISTER",
                    content_type="presentation",
                    entities=["Northwind", "Supply chain"],
                    numbers=["three"],
                ),
            ),
            Moment(
                moment_id="m_000003",
                t_start=60.0,
                t_end=90.0,
                transcript="The team recommends diversifying suppliers next week.",
                frames=["frames/frame_000003.jpg"],
            ),
        ],
    )


def _hit(
    moment_id: str,
    start: float,
    end: float,
    text: str,
    *,
    frames: list[str] | None = None,
) -> SearchHit:
    return SearchHit(
        job_id="jobqa",
        moment_id=moment_id,
        t_start=start,
        t_end=end,
        text=text,
        frames=frames or [],
        content_type="presentation",
    )


def test_sanitize_citations_drops_unknown_references() -> None:
    hits = [_hit("m_000001", 120.0, 160.0, "Revenue grew 42 percent.")]

    sanitized = _sanitize_citations(
        "Revenue grew 42 percent [02:10] m_000001. Invented evidence [09:59] m_999999.",
        hits,
    )

    assert "[02:10]" in sanitized
    assert "m_000001" in sanitized
    assert "[09:59]" not in sanitized
    assert "m_999999" not in sanitized

    citations = resolve_citations(sanitized, hits)
    assert [citation.moment_id for citation in citations] == ["m_000001"]


def test_answers_are_indexed_grounded_and_cited(app_settings: AppSettings) -> None:
    script = _script()
    ResearchIndex(app_settings).index_script(script, embeddings=FakeEmbeddingProvider())
    service = QAService(app_settings)

    answer = service.answer(
        "What grew by 42 percent?",
        job_id=script.job_id,
        embeddings=FakeEmbeddingProvider(),
    )

    assert "42" in answer.answer
    assert answer.citations
    assert answer.citations[0].moment_id in script.moment_map()
    assert answer.citations[0].t_start >= 0.0
    assert any("frames/frame_000001.jpg" in citation.frames for citation in answer.citations)


def test_llm_answer_keeps_only_evidence_backed_citations(app_settings: AppSettings) -> None:
    script = _script()
    ResearchIndex(app_settings).index_script(script, embeddings=FakeEmbeddingProvider())
    service = QAService(app_settings)

    answer = service.answer(
        "What are the supply-chain risks?",
        job_id=script.job_id,
        llm=FakeLLMProvider(),
        embeddings=FakeEmbeddingProvider(),
    )

    assert answer.answer
    valid = set(script.moment_map())
    for citation in answer.citations:
        assert citation.moment_id in valid
        assert 0.0 <= citation.t_start <= 120.0


def test_no_evidence_returns_an_honest_answer(app_settings: AppSettings) -> None:
    service = QAService(app_settings)

    answer = service.answer("What happened?", job_id="missing")

    assert "does not contain enough evidence" in answer.answer
    assert answer.citations == []


def test_blank_question_returns_a_prompt(app_settings: AppSettings) -> None:
    answer = QAService(app_settings).answer("   ")

    assert answer.answer == "Ask a question about the video."
    assert answer.citations == []


def test_stream_answer_emits_tokens_then_citations(app_settings: AppSettings) -> None:
    script = _script()
    ResearchIndex(app_settings).index_script(script, embeddings=FakeEmbeddingProvider())
    service = QAService(app_settings)

    events = list(
        service.stream_answer(
            "What grew by 42 percent?",
            job_id=script.job_id,
            embeddings=FakeEmbeddingProvider(),
        )
    )

    types = [event["type"] for event in events]
    assert types[0] == "status"
    assert "token" in types
    assert "citations" in types
    assert types[-1] == "done"
    done = events[-1]
    assert done["answer"]["citations"]


def test_workspace_turns_are_persisted(app_settings: AppSettings) -> None:
    script = _script()
    ResearchIndex(app_settings).index_script(script, embeddings=FakeEmbeddingProvider())
    service = QAService(app_settings)
    workspace_id = service.ensure_workspace("", "Quarterly research")

    answer = service.answer(
        "What grew by 42 percent?",
        job_id=script.job_id,
        workspace_id=workspace_id,
        embeddings=FakeEmbeddingProvider(),
    )

    assert answer.workspace_id == workspace_id
    turns = service.history(workspace_id, job_id=script.job_id)
    assert [turn.role for turn in turns] == ["user", "assistant"]
    assert turns[1].content
    assert turns[1].citations
    listed = {entry["workspace_id"]: entry for entry in service.workspaces()}
    assert listed[workspace_id]["turns"] == 2


def test_ensure_workspace_reuses_existing_identifier(app_settings: AppSettings) -> None:
    service = QAService(app_settings)

    first = service.ensure_workspace("alpha", "Alpha")
    second = service.ensure_workspace(first, "Renamed")

    assert first == second == "alpha"
