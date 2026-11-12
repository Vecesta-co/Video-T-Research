# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""SQLite connection, schema, and shared persistence helpers.

The catalog is one local SQLite file. WAL mode keeps the API responsive while a
worker writes progress; every connection is short-lived and thread-confined,
which is the safest pattern for uvicorn's thread pool.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path

from video_t_research.errors import StorageError
from video_t_research.utils.paths import ensure_dir

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    job_id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    source_name TEXT NOT NULL,
    source_path TEXT,
    source_url TEXT,
    sha256 TEXT,
    size_bytes INTEGER NOT NULL DEFAULT 0,
    duration REAL,
    profile TEXT NOT NULL DEFAULT 'auto',
    stage TEXT NOT NULL DEFAULT 'ingest',
    status TEXT NOT NULL DEFAULT 'queued',
    progress REAL NOT NULL DEFAULT 0,
    message TEXT NOT NULL DEFAULT '',
    error TEXT,
    error_hint TEXT,
    warnings TEXT NOT NULL DEFAULT '[]',
    cancel_requested INTEGER NOT NULL DEFAULT 0,
    started_at TEXT,
    finished_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_jobs_created ON jobs(created_at DESC);

CREATE TABLE IF NOT EXISTS job_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    created_at TEXT NOT NULL,
    stage TEXT NOT NULL,
    fraction REAL NOT NULL,
    message TEXT NOT NULL DEFAULT '',
    eta_seconds REAL,
    detail TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS idx_job_events_job ON job_events(job_id, id);

CREATE TABLE IF NOT EXISTS stage_cache (
    content_hash TEXT NOT NULL,
    stage TEXT NOT NULL,
    variant TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (content_hash, stage, variant)
);

CREATE TABLE IF NOT EXISTS workspaces (
    workspace_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chat_turns (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workspace_id TEXT NOT NULL,
    job_id TEXT,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    citations TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chat_workspace ON chat_turns(workspace_id, id);

CREATE TABLE IF NOT EXISTS reports (
    job_id TEXT PRIMARY KEY,
    document TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS moments (
    job_id TEXT NOT NULL,
    moment_id TEXT NOT NULL,
    t_start REAL NOT NULL,
    t_end REAL NOT NULL,
    transcript TEXT NOT NULL DEFAULT '',
    vision_text TEXT NOT NULL DEFAULT '',
    content_type TEXT NOT NULL DEFAULT 'unknown',
    frames TEXT NOT NULL DEFAULT '[]',
    PRIMARY KEY (job_id, moment_id)
);

CREATE TABLE IF NOT EXISTS embeddings (
    job_id TEXT NOT NULL,
    moment_id TEXT NOT NULL,
    model TEXT NOT NULL,
    dim INTEGER NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (job_id, moment_id)
);

CREATE TABLE IF NOT EXISTS entities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT NOT NULL,
    name TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'other',
    description TEXT NOT NULL DEFAULT '',
    UNIQUE (job_id, name)
);

CREATE TABLE IF NOT EXISTS entity_mentions (
    entity_id INTEGER NOT NULL,
    job_id TEXT NOT NULL,
    moment_id TEXT NOT NULL,
    mention_count INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY (entity_id, moment_id)
);
CREATE INDEX IF NOT EXISTS idx_entity_mentions_job ON entity_mentions(job_id, moment_id);
"""

FTS_SCHEMA = """
CREATE VIRTUAL TABLE IF NOT EXISTS moments_fts USING fts5(
    moment_id UNINDEXED,
    job_id UNINDEXED,
    text,
    tokenize = 'unicode61 remove_diacritics 2'
);
"""


def now_iso() -> str:
    """Current UTC timestamp with second precision."""
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def connect(path: Path) -> sqlite3.Connection:
    """Open a configured SQLite connection and ensure the schema exists."""
    ensure_dir(Path(path).parent)
    try:
        connection = sqlite3.connect(str(path), timeout=30.0, isolation_level=None)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA synchronous=NORMAL")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=30000")
    except sqlite3.Error as exc:
        raise StorageError(f"Could not open the local catalog {path}: {exc}") from exc
    ensure_schema(connection)
    return connection


def ensure_schema(connection: sqlite3.Connection) -> None:
    """Create tables and the FTS5 index (when the SQLite build supports it)."""
    try:
        connection.executescript(SCHEMA)
    except sqlite3.Error as exc:
        raise StorageError(f"Could not create the local catalog schema: {exc}") from exc
    with suppress(sqlite3.Error):
        # A SQLite build without FTS5 still works through LIKE-based search.
        connection.executescript(FTS_SCHEMA)
    current = int(connection.execute("PRAGMA user_version").fetchone()[0])
    if current < SCHEMA_VERSION:
        connection.execute(f"PRAGMA user_version={SCHEMA_VERSION}")


def has_fts5(connection: sqlite3.Connection) -> bool:
    """Whether FTS5 and the moments index are available."""
    try:
        row = connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='moments_fts'"
        ).fetchone()
    except sqlite3.Error:
        return False
    return row is not None


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a group of writes atomically."""
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield connection
    except Exception:
        connection.execute("ROLLBACK")
        raise
    else:
        connection.execute("COMMIT")


def initialise(settings_data_dir: Path) -> Path:
    """Create the data directories and catalog, returning the catalog path."""
    ensure_dir(settings_data_dir)
    path = settings_data_dir / "catalog.db"
    connection = connect(path)
    connection.close()
    return path
