# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Job state machine, journal, cache, and recovery tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from video_t_research.errors import JobError
from video_t_research.store.jobs import JobStore


def test_create_and_list_jobs(store: JobStore) -> None:
    first = store.create_job("one.mp4", size_bytes=10)
    second = store.create_job("two.mp4", profile="lite")

    assert first.status == "queued"
    assert first.stage == "ingest"
    assert store.get_job(first.job_id) is not None
    assert {job.job_id for job in store.list_jobs()} == {first.job_id, second.job_id}
    assert {job.job_id for job in store.list_jobs(status="queued")} == {
        first.job_id,
        second.job_id,
    }


def test_require_missing_job_has_actionable_hint(store: JobStore) -> None:
    with pytest.raises(JobError, match="was not found") as exc_info:
        store.require_job("missing")

    assert exc_info.value.hint is not None
    assert "list" in exc_info.value.hint.lower()


def test_update_rejects_unknown_columns(store: JobStore) -> None:
    job = store.create_job("clip.mp4")

    with pytest.raises(JobError, match="Unknown job fields"):
        store.update(job.job_id, danger="yes")


def test_progress_journal_is_monotonic_and_resumable(store: JobStore) -> None:
    job = store.create_job("clip.mp4")

    store.set_progress(job.job_id, "probe", 0.2, "Probing", eta_seconds=5)
    store.set_progress(job.job_id, "probe", 0.5, "Probed", detail={"width": 640})
    store.add_warning(job.job_id, "low audio")
    store.add_warning(job.job_id, "low audio")

    events = store.events_after(job.job_id)
    latest = store.latest_event_id(job.job_id)

    assert len(events) == 2
    assert [event["fraction"] for event in events] == [0.2, 0.5]
    assert events[-1]["detail"] == {"width": 640}
    assert latest == events[-1]["id"]
    assert store.require_job(job.job_id).warnings == ["low audio"]
    assert store.events_after(job.job_id, after_id=events[0]["id"]) == [events[-1]]


def test_queued_cancel_is_immediate(store: JobStore) -> None:
    job = store.create_job("clip.mp4")

    assert store.request_cancel(job.job_id) is True

    cancelled = store.require_job(job.job_id)
    assert cancelled.status == "cancelled"
    assert cancelled.is_terminal is True
    assert store.request_cancel(job.job_id) is False


def test_running_cancel_waits_for_worker(store: JobStore) -> None:
    job = store.create_job("clip.mp4")
    store.mark_running(job.job_id, "stt")

    assert store.request_cancel(job.job_id) is True

    cancelling = store.require_job(job.job_id)
    assert cancelling.status == "cancelling"
    assert cancelling.cancel_requested is True
    assert cancelling.is_terminal is False

    store.mark_cancelled(job.job_id)

    assert store.require_job(job.job_id).status == "cancelled"


def test_recover_interrupted_jobs(store: JobStore) -> None:
    running = store.create_job("running.mp4")
    cancelling = store.create_job("cancelling.mp4")
    paused = store.create_job("paused.mp4")
    store.update(running.job_id, status="running")
    store.update(cancelling.job_id, status="cancelling")
    store.update(paused.job_id, status="paused")

    recovered = store.recover_interrupted()

    assert recovered == 2
    assert store.require_job(running.job_id).status == "queued"
    assert store.require_job(cancelling.job_id).status == "cancelled"
    assert store.require_job(paused.job_id).status == "paused"


def test_stage_cache_round_trip(store: JobStore) -> None:
    store.cache_put("abc123", "probe", {"duration": 42.0})
    store.cache_put("abc123", "probe", {"duration": 43.0})
    store.cache_put("abc123", "stt", {"language": "en"}, variant="small")

    assert store.cache_get("abc123", "probe") == {"duration": 43.0}
    assert store.cache_get("abc123", "stt", "small") == {"language": "en"}
    assert store.cache_get("abc123", "stt") is None
    assert store.cache_get("missing", "probe") is None


def test_delete_job_removes_rows_and_events(store: JobStore) -> None:
    job = store.create_job("clip.mp4")
    store.set_progress(job.job_id, "probe", 0.5, "half")
    store.cache_put("hash", "probe", {"duration": 1.0})

    store.delete_job(job.job_id)

    assert store.get_job(job.job_id) is None
    assert store.events_after(job.job_id) == []


def test_mark_done_is_terminal_and_idempotent(store: JobStore) -> None:
    job = store.create_job("clip.mp4")

    store.mark_done(job.job_id)

    done = store.require_job(job.job_id)
    assert done.status == "done"
    assert done.stage == "done"
    assert done.progress == 1.0
    assert done.is_terminal is True
    assert done.finished_at is not None

    store.mark_done(job.job_id)
    assert store.require_job(job.job_id).status == "done"


def test_database_is_reopened_cleanly(tmp_path: Path) -> None:
    path = tmp_path / "catalog.db"
    first = JobStore(path)
    job = first.create_job("clip.mp4", source_path=str(tmp_path / "source.mp4"))

    second = JobStore(path)

    assert second.require_job(job.job_id).source_path == str(tmp_path / "source.mp4")
    assert path.is_file()
