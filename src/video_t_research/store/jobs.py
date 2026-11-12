# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Persistent job state machine, progress journal, and content-hash cache.

Stages run in a fixed order. Every transition is committed before work starts so
a crash leaves a resumable record, never a half-written status. Stage artifacts
on disk are the source of truth for resumption; this module stores the state and
the cache entries that let compatible work be reused across jobs.
"""

from __future__ import annotations

import json
import sqlite3
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from video_t_research.errors import JobError, StorageError
from video_t_research.store.db import connect, now_iso, transaction

STAGES: tuple[str, ...] = (
    "ingest",
    "probe",
    "audio",
    "frames",
    "stt",
    "moments",
    "vision",
    "synthesize",
    "index",
    "done",
)

STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_PAUSED = "paused"
STATUS_CANCELLING = "cancelling"
STATUS_CANCELLED = "cancelled"
STATUS_FAILED = "failed"
STATUS_DONE = "done"

_UPDATE_FIELDS = {
    "source_name",
    "source_path",
    "source_url",
    "sha256",
    "size_bytes",
    "duration",
    "profile",
    "stage",
    "status",
    "progress",
    "message",
    "error",
    "error_hint",
    "warnings",
    "cancel_requested",
    "started_at",
    "finished_at",
}


@dataclass
class JobRecord:
    """One persisted research job."""

    job_id: str
    created_at: str
    updated_at: str
    source_name: str
    source_path: str | None = None
    source_url: str | None = None
    sha256: str | None = None
    size_bytes: int = 0
    duration: float | None = None
    profile: str = "auto"
    stage: str = "ingest"
    status: str = "queued"
    progress: float = 0.0
    message: str = ""
    error: str | None = None
    error_hint: str | None = None
    warnings: list[str] = field(default_factory=list)
    cancel_requested: bool = False
    started_at: str | None = None
    finished_at: str | None = None

    @property
    def is_terminal(self) -> bool:
        """Whether no worker will change this job again."""
        return self.status in {STATUS_DONE, STATUS_CANCELLED, STATUS_FAILED}

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the API and CLI."""
        return {
            "job_id": self.job_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "source_name": self.source_name,
            "source_path": self.source_path,
            "source_url": self.source_url,
            "sha256": self.sha256,
            "size_bytes": self.size_bytes,
            "duration": self.duration,
            "profile": self.profile,
            "stage": self.stage,
            "status": self.status,
            "progress": round(self.progress, 4),
            "message": self.message,
            "error": self.error,
            "error_hint": self.error_hint,
            "warnings": list(self.warnings),
            "cancel_requested": self.cancel_requested,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


def _row_to_job(row: sqlite3.Row) -> JobRecord:
    try:
        warnings = json.loads(row["warnings"] or "[]")
    except json.JSONDecodeError:
        warnings = []
    return JobRecord(
        job_id=str(row["job_id"]),
        created_at=str(row["created_at"]),
        updated_at=str(row["updated_at"]),
        source_name=str(row["source_name"]),
        source_path=row["source_path"],
        source_url=row["source_url"],
        sha256=row["sha256"],
        size_bytes=int(row["size_bytes"] or 0),
        duration=float(row["duration"]) if row["duration"] is not None else None,
        profile=str(row["profile"] or "auto"),
        stage=str(row["stage"] or "ingest"),
        status=str(row["status"] or STATUS_QUEUED),
        progress=float(row["progress"] or 0.0),
        message=str(row["message"] or ""),
        error=row["error"],
        error_hint=row["error_hint"],
        warnings=[str(item) for item in warnings] if isinstance(warnings, list) else [],
        cancel_requested=bool(row["cancel_requested"]),
        started_at=row["started_at"],
        finished_at=row["finished_at"],
    )


class JobStore:
    """Thread-safe facade over the jobs, events, and cache tables."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _connect(self) -> sqlite3.Connection:
        return connect(self.path)

    def create_job(
        self,
        source_name: str,
        *,
        source_path: str | None = None,
        source_url: str | None = None,
        sha256: str | None = None,
        size_bytes: int = 0,
        profile: str = "auto",
        job_id: str | None = None,
    ) -> JobRecord:
        """Insert a queued job and return it."""
        identifier = job_id or uuid.uuid4().hex[:16]
        timestamp = now_iso()
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT INTO jobs (
                    job_id, created_at, updated_at, source_name, source_path, source_url,
                    sha256, size_bytes, profile, stage, status, message
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'ingest', 'queued', ?)
                """,
                (
                    identifier,
                    timestamp,
                    timestamp,
                    source_name,
                    source_path,
                    source_url,
                    sha256,
                    int(size_bytes),
                    profile,
                    "Waiting to start",
                ),
            )
        except sqlite3.Error as exc:
            raise StorageError(f"Could not create job: {exc}") from exc
        finally:
            connection.close()
        return self.require_job(identifier)

    def get_job(self, job_id: str) -> JobRecord | None:
        """Return a job or ``None``."""
        connection = self._connect()
        try:
            row = connection.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
        finally:
            connection.close()
        return _row_to_job(row) if row is not None else None

    def require_job(self, job_id: str) -> JobRecord:
        """Return a job or raise a helpful error."""
        job = self.get_job(job_id)
        if job is None:
            raise JobError(
                f"Job {job_id!r} was not found.",
                hint="Run `Video-T-Research list` to see available jobs.",
            )
        return job

    def list_jobs(self, *, limit: int = 50, status: str | None = None) -> list[JobRecord]:
        """Newest-first job list, optionally filtered by status."""
        clauses = ""
        params: list[Any] = []
        if status:
            clauses = " WHERE status = ?"
            params.append(status)
        params.append(max(1, min(500, limit)))
        connection = self._connect()
        try:
            rows = connection.execute(
                "SELECT * FROM jobs"  # noqa: S608 - fixed clauses, values bound
                f"{clauses} ORDER BY created_at DESC, job_id DESC LIMIT ?",
                params,
            ).fetchall()
        finally:
            connection.close()
        return [_row_to_job(row) for row in rows]

    def update(self, job_id: str, **fields: Any) -> None:
        """Update whitelisted job columns."""
        unknown = set(fields) - _UPDATE_FIELDS
        if unknown:
            raise JobError(f"Unknown job fields: {', '.join(sorted(unknown))}")
        if not fields:
            return
        values: list[Any] = []
        assignments: list[str] = []
        for key, value in fields.items():
            if key == "warnings" and isinstance(value, list):
                value = json.dumps([str(item) for item in value], ensure_ascii=False)
            elif key == "cancel_requested":
                value = 1 if value else 0
            assignments.append(f"{key} = ?")
            values.append(value)
        values.append(now_iso())
        values.append(job_id)
        connection = self._connect()
        try:
            cursor = connection.execute(
                f"UPDATE jobs SET {', '.join(assignments)}, "  # noqa: S608
                "updated_at = ? WHERE job_id = ?",
                values,
            )
            if cursor.rowcount == 0:
                raise JobError(f"Job {job_id!r} was not found.")
        except sqlite3.Error as exc:
            raise StorageError(f"Could not update job {job_id!r}: {exc}") from exc
        finally:
            connection.close()

    def mark_running(self, job_id: str, stage: str) -> None:
        """Transition a job into running state for a stage."""
        self.update(
            job_id,
            stage=stage,
            status=STATUS_RUNNING,
            message=f"Running {stage}",
            started_at=self.require_job(job_id).started_at or now_iso(),
            finished_at=None,
            error=None,
            error_hint=None,
        )

    def set_progress(
        self,
        job_id: str,
        stage: str,
        fraction: float,
        message: str = "",
        *,
        eta_seconds: float | None = None,
        detail: dict[str, Any] | None = None,
    ) -> None:
        """Persist progress and append an SSE/journal event atomically."""
        clamped = max(0.0, min(1.0, float(fraction)))
        timestamp = now_iso()
        connection = self._connect()
        try:
            with transaction(connection):
                connection.execute(
                    """
                    UPDATE jobs SET updated_at = ?, stage = ?, progress = ?, message = ?
                    WHERE job_id = ?
                    """,
                    (timestamp, stage, clamped, message, job_id),
                )
                connection.execute(
                    """
                    INSERT INTO job_events (
                        job_id, created_at, stage, fraction, message, eta_seconds, detail
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        job_id,
                        timestamp,
                        stage,
                        clamped,
                        message,
                        eta_seconds,
                        json.dumps(detail or {}, ensure_ascii=False),
                    ),
                )
        except sqlite3.Error as exc:
            raise StorageError(f"Could not record progress: {exc}") from exc
        finally:
            connection.close()

    def add_event(
        self,
        job_id: str,
        *,
        kind: str,
        message: str = "",
        detail: dict[str, Any] | None = None,
    ) -> None:
        """Append a non-progress event (used for warnings and lifecycle notes)."""
        payload = {"kind": kind, **(detail or {})}
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT INTO job_events (job_id, created_at, stage, fraction, message, detail)
                SELECT ?, ?, stage, progress, ?, ? FROM jobs WHERE job_id = ?
                """,
                (
                    job_id,
                    now_iso(),
                    message,
                    json.dumps(payload, ensure_ascii=False),
                    job_id,
                ),
            )
        finally:
            connection.close()

    def add_warning(self, job_id: str, warning: str) -> None:
        """Append a de-duplicated warning to the job record."""
        job = self.require_job(job_id)
        warnings = list(dict.fromkeys([*job.warnings, warning]))
        self.update(job_id, warnings=warnings)

    def events_after(
        self, job_id: str, after_id: int = 0, *, limit: int = 500
    ) -> list[dict[str, Any]]:
        """Return the progress journal after an event ID, oldest first."""
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT * FROM job_events
                WHERE job_id = ? AND id > ?
                ORDER BY id ASC LIMIT ?
                """,
                (job_id, max(0, after_id), max(1, min(2000, limit))),
            ).fetchall()
        finally:
            connection.close()
        events: list[dict[str, Any]] = []
        for row in rows:
            try:
                detail = json.loads(row["detail"] or "{}")
            except json.JSONDecodeError:
                detail = {}
            events.append(
                {
                    "id": int(row["id"]),
                    "created_at": row["created_at"],
                    "stage": row["stage"],
                    "fraction": float(row["fraction"]),
                    "message": row["message"],
                    "eta_seconds": row["eta_seconds"],
                    "detail": detail,
                }
            )
        return events

    def latest_event_id(self, job_id: str) -> int:
        """Return the newest event ID, or zero."""
        connection = self._connect()
        try:
            row = connection.execute(
                "SELECT COALESCE(MAX(id), 0) AS latest FROM job_events WHERE job_id = ?",
                (job_id,),
            ).fetchone()
        finally:
            connection.close()
        return int(row["latest"] or 0) if row is not None else 0

    def request_cancel(self, job_id: str) -> bool:
        """Ask a running job to stop; returns whether it was active."""
        job = self.require_job(job_id)
        if job.is_terminal:
            return False
        if job.status == STATUS_QUEUED:
            self.update(
                job_id,
                status=STATUS_CANCELLED,
                cancel_requested=True,
                message="Cancelled before starting",
                finished_at=now_iso(),
            )
            self.add_event(job_id, kind="cancelled", message="Cancelled before starting")
            return True
        self.update(
            job_id,
            status=STATUS_CANCELLING,
            cancel_requested=True,
            message="Cancelling after the current step",
        )
        self.add_event(job_id, kind="cancel_requested", message="Cancellation requested")
        return True

    def is_cancel_requested(self, job_id: str) -> bool:
        """Read the cancellation flag from the database."""
        connection = self._connect()
        try:
            row = connection.execute(
                "SELECT cancel_requested FROM jobs WHERE job_id = ?", (job_id,)
            ).fetchone()
        finally:
            connection.close()
        return bool(row["cancel_requested"]) if row is not None else False

    def mark_done(self, job_id: str) -> None:
        """Mark a job complete."""
        self.update(
            job_id,
            stage="done",
            status=STATUS_DONE,
            progress=1.0,
            message="Research complete",
            finished_at=now_iso(),
        )
        self.add_event(job_id, kind="done", message="Research complete")

    def mark_paused(self, job_id: str, stage: str, message: str = "") -> None:
        """Mark a deliberate early stop that can be resumed."""
        self.update(
            job_id,
            stage=stage,
            status=STATUS_PAUSED,
            message=message or f"Paused after {stage}",
        )
        self.add_event(job_id, kind="paused", message=message or f"Paused after {stage}")

    def mark_failed(self, job_id: str, error: str, hint: str | None = None) -> None:
        """Mark a job failed and keep the actionable hint."""
        self.update(
            job_id,
            status=STATUS_FAILED,
            error=error,
            error_hint=hint,
            message=error,
            finished_at=now_iso(),
        )
        self.add_event(job_id, kind="failed", message=error, detail={"hint": hint or ""})

    def mark_cancelled(self, job_id: str) -> None:
        """Mark a job cancelled."""
        self.update(
            job_id,
            status=STATUS_CANCELLED,
            cancel_requested=True,
            message="Cancelled",
            finished_at=now_iso(),
        )
        self.add_event(job_id, kind="cancelled", message="Cancelled")

    def cache_get(self, content_hash: str, stage: str, variant: str = "") -> dict[str, Any] | None:
        """Read a cached stage payload."""
        connection = self._connect()
        try:
            row = connection.execute(
                """
                SELECT payload FROM stage_cache
                WHERE content_hash = ? AND stage = ? AND variant = ?
                """,
                (content_hash, stage, variant),
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        try:
            payload = json.loads(row["payload"])
        except json.JSONDecodeError:
            return None
        return payload if isinstance(payload, dict) else None

    def cache_put(
        self,
        content_hash: str,
        stage: str,
        payload: dict[str, Any],
        variant: str = "",
    ) -> None:
        """Store a JSON stage payload under a content hash."""
        connection = self._connect()
        try:
            connection.execute(
                """
                INSERT OR REPLACE INTO stage_cache
                (content_hash, stage, variant, payload, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    content_hash,
                    stage,
                    variant,
                    json.dumps(payload, ensure_ascii=False, default=str),
                    now_iso(),
                ),
            )
        except sqlite3.Error as exc:
            raise StorageError(f"Could not cache stage output: {exc}") from exc
        finally:
            connection.close()

    def recover_interrupted(self) -> int:
        """Queue jobs left running by a crash and cancel half-cancelled ones."""
        timestamp = now_iso()
        connection = self._connect()
        try:
            with transaction(connection):
                cancelled = connection.execute(
                    """
                    UPDATE jobs SET status = 'cancelled', message = 'Cancelled during shutdown',
                        finished_at = ?, updated_at = ?
                    WHERE status = 'cancelling'
                    """,
                    (timestamp, timestamp),
                ).rowcount
                queued = connection.execute(
                    """
                    UPDATE jobs SET status = 'queued', message = 'Resuming after interruption',
                        updated_at = ?
                    WHERE status = 'running'
                    """,
                    (timestamp,),
                ).rowcount
        finally:
            connection.close()
        return int(cancelled + queued)

    def delete_job(self, job_id: str) -> None:
        """Delete a job and all catalog rows that reference it."""
        connection = self._connect()
        try:
            with transaction(connection):
                for table in (
                    "entity_mentions",
                    "entities",
                    "embeddings",
                    "moments",
                    "reports",
                    "chat_turns",
                    "job_events",
                    "jobs",
                ):
                    connection.execute(
                        f"DELETE FROM {table} WHERE job_id = ?",  # noqa: S608 - fixed table list
                        (job_id,),
                    )
                if _fts_exists(connection):
                    connection.execute("DELETE FROM moments_fts WHERE job_id = ?", (job_id,))
        except sqlite3.Error as exc:
            raise StorageError(f"Could not delete job {job_id!r}: {exc}") from exc
        finally:
            connection.close()


def _fts_exists(connection: sqlite3.Connection) -> bool:
    row = connection.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='moments_fts'"
    ).fetchone()
    return row is not None
