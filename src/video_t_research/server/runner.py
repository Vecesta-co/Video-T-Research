# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Bounded background job runner used by the local API.

The API never runs a pipeline stage in a request handler. Jobs are submitted to
one small thread pool, and the database event journal carries progress to any
number of SSE clients. A single job is never scheduled twice concurrently.
"""

from __future__ import annotations

import logging
import threading
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path

from video_t_research.errors import VideoTResearchError
from video_t_research.pipeline.orchestrator import run_job
from video_t_research.settings import AppSettings
from video_t_research.store.jobs import JobStore

LOGGER = logging.getLogger(__name__)


class JobRunner:
    """Submit and track pipeline jobs without blocking HTTP requests."""

    def __init__(self, settings: AppSettings, *, max_workers: int = 2) -> None:
        self.settings = settings
        self.store = JobStore(settings.catalog_path)
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="vtr-job")
        self._lock = threading.Lock()
        self._active: dict[str, Future[None]] = {}

    def submit(self, job_id: str, *, until: str | None = None) -> bool:
        """Queue a job once; return whether it was newly scheduled."""
        with self._lock:
            existing = self._active.get(job_id)
            if existing is not None and not existing.done():
                return False
            self._active[job_id] = self._pool.submit(self._run, job_id, until)
            return True

    def is_active(self, job_id: str) -> bool:
        """Whether this process currently owns an unfinished future for a job."""
        with self._lock:
            future = self._active.get(job_id)
            return future is not None and not future.done()

    def _run(self, job_id: str, until: str | None) -> None:
        try:
            run_job(job_id, self.settings, store=self.store, until=until)
        except VideoTResearchError as exc:
            LOGGER.warning("Job %s stopped: %s", job_id, exc.message)
        except Exception:
            LOGGER.exception("Unexpected worker failure for job %s", job_id)
            self.store.mark_failed(job_id, "Unexpected worker error.")
        finally:
            with self._lock:
                self._active.pop(job_id, None)

    def shutdown(self) -> None:
        """Ask running jobs to stop and wait briefly for them."""
        with self._lock:
            job_ids = list(self._active)
        for job_id in job_ids:
            try:
                self.store.request_cancel(job_id)
            except VideoTResearchError:
                continue
        self._pool.shutdown(wait=True, cancel_futures=True)

    def recover(self) -> int:
        """Queue jobs left running by an earlier process."""
        recovered = self.store.recover_interrupted()
        for job in self.store.list_jobs(limit=200):
            if job.status == "queued" and job.stage not in {"done", "failed", "cancelled"}:
                self.submit(job.job_id)
        return recovered


def job_artifact_dir(settings: AppSettings, job_id: str) -> Path:
    """Return the artifact folder for a job."""
    return settings.jobs_dir / job_id
