# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""End-to-end pipeline tests on the deterministic sample video."""

from __future__ import annotations

from pathlib import Path

import pytest

from video_t_research.models import ResearchDoc, VideoScript
from video_t_research.pipeline.orchestrator import create_job_for_file, run_job
from video_t_research.providers.fake import FakeEmbeddingProvider, FakeLLMProvider
from video_t_research.qa import QAService
from video_t_research.settings import AppSettings
from video_t_research.store.index import ResearchIndex
from video_t_research.store.jobs import JobStore
from video_t_research.utils.paths import read_json


def _referenced_moment_ids(report: ResearchDoc) -> set[str]:
    referenced: set[str] = set()
    for claim in report.claims:
        referenced.update(claim.moment_ids)
    for chapter in report.chapters:
        referenced.update(quote.moment_id for quote in chapter.quotes)
    for number in report.numbers_and_stats:
        if number.moment_id:
            referenced.add(number.moment_id)
    for item in [*report.action_items, *report.open_questions, *report.faq]:
        referenced.update(item.moment_ids)
    return referenced


@pytest.mark.integration
@pytest.mark.slow
def test_pipeline_pauses_at_moments_then_completes(
    app_settings: AppSettings, sample_video: Path
) -> None:
    store = JobStore(app_settings.catalog_path)
    job = create_job_for_file(
        app_settings,
        sample_video,
        profile="lite",
        store=store,
    )
    assert job.source_path is not None

    paused = run_job(job.job_id, app_settings, store=store, until="moments")

    assert paused.status == "paused"
    assert paused.stage == "moments"
    assert paused.source_path is not None
    assert Path(paused.source_path).suffix == ".mp4"
    assert Path(paused.source_path).is_file()
    job_dir = app_settings.jobs_dir / job.job_id
    metadata = read_json(job_dir / "metadata.json")
    frames = read_json(job_dir / "frames.json")
    assert metadata["duration"] > 40
    assert frames["frames"]
    assert (job_dir / "audio").is_dir()
    assert (job_dir / "transcript.json").is_file()
    assert (job_dir / "script.json").is_file()
    script = VideoScript.model_validate(read_json(job_dir / "script.json"))
    assert script.moments
    assert all(moment.moment_id.startswith("m_") for moment in script.moments)
    assert all(moment.t_end > moment.t_start for moment in script.moments)
    assert not (job_dir / "report.json").exists()

    done = run_job(job.job_id, app_settings, store=store)

    assert done.status == "done"
    assert done.stage == "done"
    assert done.progress == 1.0
    assert (job_dir / "report.json").is_file()
    report = ResearchDoc.model_validate(read_json(job_dir / "report.json"))
    assert report.title.strip()
    assert report.tldr.strip()
    assert report.executive_summary.strip()
    assert report.chapters
    final_script = VideoScript.model_validate(read_json(job_dir / "script.json"))
    valid_ids = set(final_script.moment_map())
    assert _referenced_moment_ids(report) <= valid_ids

    indexed = ResearchIndex(app_settings)
    assert len(indexed.moments_for_job(job.job_id)) == len(final_script.moments)
    assert indexed.load_report(job.job_id) is not None

    answer = QAService(app_settings).answer(
        "What grew by 42 percent?",
        job_id=job.job_id,
        llm=FakeLLMProvider(),
        embeddings=FakeEmbeddingProvider(),
    )
    assert answer.answer
    assert answer.citations
    assert {citation.moment_id for citation in answer.citations} <= valid_ids
    assert all(citation.t_start >= 0.0 for citation in answer.citations)


@pytest.mark.integration
@pytest.mark.slow
def test_completed_job_is_a_no_op_on_rerun(app_settings: AppSettings, sample_video: Path) -> None:
    store = JobStore(app_settings.catalog_path)
    job = create_job_for_file(app_settings, sample_video, profile="lite", store=store)
    first = run_job(job.job_id, app_settings, store=store)
    assert first.status == "done"

    second = run_job(job.job_id, app_settings, store=store)

    assert second.status == "done"
    assert second.updated_at == first.updated_at
    assert (app_settings.jobs_dir / job.job_id / "report.json").is_file()
