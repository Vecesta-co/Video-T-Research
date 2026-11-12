# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Hybrid retrieval, entity indexing, and report persistence tests."""

from __future__ import annotations

from collections.abc import Sequence

from video_t_research.errors import ProviderError
from video_t_research.models import (
    Chapter,
    Claim,
    Moment,
    MomentVision,
    ResearchDoc,
    VideoScript,
)
from video_t_research.providers.fake import FakeEmbeddingProvider
from video_t_research.settings import AppSettings
from video_t_research.store.index import ResearchIndex


class BrokenEmbeddings:
    """Embedding provider that always fails, exercising the local fallback."""

    name = "broken"
    model = "broken-embed"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        raise ProviderError("embedding service unavailable")


def _script(job_id: str = "jobindex") -> VideoScript:
    return VideoScript(
        job_id=job_id,
        source_name="briefing.mp4",
        duration=90.0,
        moments=[
            Moment(
                moment_id="m_000001",
                t_start=0.0,
                t_end=30.0,
                transcript="Revenue grew 42 percent across the Northwind project.",
                frames=["frames/frame_000001.jpg"],
                vision=MomentVision(
                    description="Quarterly results slide.",
                    on_screen_text="QUARTERLY RESULTS 42% GROWTH",
                    content_type="presentation",
                    entities=["Northwind", "Revenue"],
                ),
            ),
            Moment(
                moment_id="m_000002",
                t_start=30.0,
                t_end=60.0,
                transcript="Supply-chain risk is the main concern.",
                frames=["frames/frame_000002.jpg"],
                vision=MomentVision(
                    description="Risk register diagram.",
                    content_type="presentation",
                    entities=["Northwind", "Supply chain"],
                ),
            ),
            Moment(
                moment_id="m_000003",
                t_start=60.0,
                t_end=90.0,
                transcript="Diversify suppliers next week.",
                frames=["frames/frame_000003.jpg"],
            ),
        ],
    )


def _report(job_id: str = "jobindex") -> ResearchDoc:
    return ResearchDoc(
        job_id=job_id,
        title="Quarterly research briefing",
        tldr="Revenue grew while supply-chain risk increased.",
        executive_summary="The briefing covers growth, risks, and next steps.",
        chapters=[
            Chapter(
                title="Growth",
                t_start=0.0,
                t_end=60.0,
                summary="Revenue and risk.",
                quotes=[],
            )
        ],
        claims=[
            Claim(text="Revenue grew 42 percent.", moment_ids=["m_000001"], confidence=0.9),
            Claim(text="Supply chains are at risk.", moment_ids=["m_000002"], confidence=0.7),
        ],
    )


def test_index_script_stores_moments_vectors_and_entities(app_settings: AppSettings) -> None:
    index = ResearchIndex(app_settings)
    script = _script()

    stats = index.index_script(
        script,
        report=_report(),
        embeddings=FakeEmbeddingProvider(),
    )

    assert stats.moments == 3
    assert stats.embeddings == 3
    assert stats.entities == 3
    assert stats.warnings == []


def test_hybrid_search_finds_lexical_and_visual_evidence(app_settings: AppSettings) -> None:
    index = ResearchIndex(app_settings)
    index.index_script(_script(), embeddings=FakeEmbeddingProvider())

    lexical = index.hybrid_search(
        "Northwind revenue",
        embeddings=FakeEmbeddingProvider(),
        job_id="jobindex",
    )
    visual = index.hybrid_search(
        "QUARTERLY RESULTS",
        embeddings=FakeEmbeddingProvider(),
        job_id="jobindex",
    )

    assert lexical
    assert lexical[0].moment_id == "m_000001"
    assert visual
    assert visual[0].moment_id == "m_000001"


def test_keyword_and_vector_search_return_hits(app_settings: AppSettings) -> None:
    index = ResearchIndex(app_settings)
    index.index_script(_script(), embeddings=FakeEmbeddingProvider())

    keyword_hits = index.search_fts("suppliers", job_id="jobindex")
    vector_hits = index.search_vector(
        "supply chain risk",
        embeddings=FakeEmbeddingProvider(),
        job_id="jobindex",
    )

    assert [hit.moment_id for hit in keyword_hits] == ["m_000003"]
    assert vector_hits
    assert all(hit.job_id == "jobindex" for hit in vector_hits)


def test_entities_and_co_occurrence_edges(app_settings: AppSettings) -> None:
    index = ResearchIndex(app_settings)
    index.index_script(_script(), embeddings=FakeEmbeddingProvider())

    entities = {entity["name"]: entity for entity in index.entities_for_job("jobindex")}
    edges = index.co_occurring_entities("jobindex")

    assert set(entities) == {"northwind", "revenue", "supply chain"}
    assert entities["northwind"]["moment_ids"] == ["m_000001", "m_000002"]
    assert any({edge["source"], edge["target"]} == {"northwind", "revenue"} for edge in edges)


def test_reindexing_replaces_rows_without_duplicates(app_settings: AppSettings) -> None:
    index = ResearchIndex(app_settings)
    script = _script()
    index.index_script(script, embeddings=FakeEmbeddingProvider())

    stats = index.index_script(script, embeddings=FakeEmbeddingProvider())

    assert stats.entities == 3
    assert len(index.moments_for_job("jobindex")) == 3
    assert len(index.entities_for_job("jobindex")) == 3


def test_report_round_trips_through_sqlite(app_settings: AppSettings) -> None:
    index = ResearchIndex(app_settings)
    report = _report()

    index.index_script(_script(), report=report, embeddings=FakeEmbeddingProvider())
    loaded = index.load_report("jobindex")

    assert loaded is not None
    assert loaded.title == report.title
    assert loaded.claims[0].moment_ids == ["m_000001"]


def test_embedding_failure_falls_back_to_local_hash(app_settings: AppSettings) -> None:
    index = ResearchIndex(app_settings)

    stats = index.index_script(_script(), embeddings=BrokenEmbeddings())

    assert stats.embeddings == 3
    assert stats.warnings
    assert "local hash" in stats.warnings[0].lower()

    hits = index.search_vector("Northwind growth", job_id="jobindex")
    assert hits


def test_search_is_empty_for_unknown_job(app_settings: AppSettings) -> None:
    index = ResearchIndex(app_settings)
    index.index_script(_script(), embeddings=FakeEmbeddingProvider())

    assert index.hybrid_search("revenue", job_id="other") == []
    assert index.moments_for_job("other") == []
    assert index.load_report("other") is None


def test_fts_query_rejects_punctuation_only(app_settings: AppSettings) -> None:
    index = ResearchIndex(app_settings)
    index.index_script(_script(), embeddings=FakeEmbeddingProvider())

    assert index.search_fts("!!!", job_id="jobindex") == []


def test_indexing_empty_script_is_safe(app_settings: AppSettings) -> None:
    stats = ResearchIndex(app_settings).index_script(VideoScript(job_id="empty"))

    assert stats.moments == 0
    assert stats.embeddings == 0
    assert stats.entities == 0
