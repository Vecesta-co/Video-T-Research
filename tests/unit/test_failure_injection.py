# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Failure-injection tests for the resumable job machine.

These tests deliberately break providers, the filesystem, and a stage to prove
that a user sees an actionable failure, completed artifacts are preserved, and a
retry resumes instead of starting over.
"""

from __future__ import annotations

import errno
from pathlib import Path

import httpx
import pytest

from video_t_research.errors import ProviderError, ProviderUnavailable
from video_t_research.pipeline import orchestrator
from video_t_research.pipeline.orchestrator import create_job_for_file, run_job
from video_t_research.providers.json_utils import parse_json_object
from video_t_research.providers.openai_compat import OpenAICompatProvider
from video_t_research.settings import AppSettings
from video_t_research.store.jobs import STATUS_DONE, STATUS_FAILED, STATUS_RUNNING, JobStore


def _job(settings: AppSettings, sample: Path, store: JobStore) -> str:
    return create_job_for_file(settings, sample, profile="lite", store=store).job_id


def test_provider_timeout_is_a_readable_unavailable_error() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow provider")

    provider = OpenAICompatProvider(
        AppSettings(offline=False),
        "test-model",
        base_url="https://api.test/v1",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(ProviderUnavailable, match="Could not reach"):
        provider.complete([{"role": "user", "content": "hello"}])


def test_malformed_json_is_a_domain_error() -> None:
    with pytest.raises(ProviderError, match="JSON object"):
        parse_json_object("not json at all")
    with pytest.raises(ProviderError, match="JSON object"):
        parse_json_object("[1, 2, 3]")


@pytest.mark.integration
@pytest.mark.slow
def test_stt_timeout_fails_the_job_with_the_provider_message(
    app_settings: AppSettings,
    sample_video: Path,
    store: JobStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = _job(app_settings, sample_video, store)

    def timeout(*_args: object, **_kwargs: object) -> None:
        raise ProviderUnavailable(
            "Speech provider timed out after 300s.",
            hint="Check the provider and try again.",
        )

    monkeypatch.setattr(orchestrator, "build_stt", timeout)
    result = run_job(job_id, app_settings, store=store)

    assert result.status == STATUS_FAILED
    assert "timed out" in (result.error or "")
    assert result.error_hint


@pytest.mark.integration
@pytest.mark.slow
def test_disk_full_fails_the_job_without_losing_the_source(
    app_settings: AppSettings,
    sample_video: Path,
    store: JobStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = _job(app_settings, sample_video, store)

    def disk_full(*_args: object, **_kwargs: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(orchestrator, "write_json_atomic", disk_full)
    result = run_job(job_id, app_settings, store=store)

    assert result.status == STATUS_FAILED
    assert result.error == "Unexpected error while processing this video."
    assert "No space left on device" in (result.error_hint or "")
    assert result.source_path
    assert Path(result.source_path).is_file()


@pytest.mark.integration
@pytest.mark.slow
def test_ollama_unavailable_degrades_to_vision_skip_and_extractive_report(
    app_settings: AppSettings,
    sample_video: Path,
    store: JobStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = _job(app_settings, sample_video, store)

    def unavailable(*_args: object, **_kwargs: object) -> None:
        raise ProviderUnavailable("Ollama is not running.")

    monkeypatch.setattr(orchestrator, "build_vision", unavailable)
    monkeypatch.setattr(orchestrator, "build_llm", unavailable)
    monkeypatch.setattr(orchestrator, "build_embeddings", unavailable)
    result = run_job(job_id, app_settings, store=store)

    assert result.status == STATUS_DONE
    assert (app_settings.jobs_dir / job_id / "report.json").is_file()
    assert any("Vision skipped" in warning for warning in result.warnings)
    assert any("Reasoning model unavailable" in warning for warning in result.warnings)


@pytest.mark.integration
@pytest.mark.slow
def test_killed_stage_keeps_artifacts_and_resumes(
    app_settings: AppSettings,
    sample_video: Path,
    store: JobStore,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job_id = _job(app_settings, sample_video, store)
    original = orchestrator._stage_vision

    def killed(*_args: object, **_kwargs: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(orchestrator, "_stage_vision", killed)
    with pytest.raises(KeyboardInterrupt):
        run_job(job_id, app_settings, store=store)

    job_dir = app_settings.jobs_dir / job_id
    assert (job_dir / "script.json").is_file()
    assert not (job_dir / "report.json").exists()
    interrupted = store.require_job(job_id)
    assert interrupted.status == STATUS_RUNNING

    monkeypatch.setattr(orchestrator, "_stage_vision", original)
    resumed = run_job(job_id, app_settings, store=store)

    assert resumed.status == STATUS_DONE
    assert (job_dir / "report.json").is_file()
