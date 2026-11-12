# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Hybrid local retrieval over Moments: FTS5, vectors, and entities.

SQLite FTS5 indexes transcript plus trusted-as-data visual text. Embeddings are
stored as float32 blobs and ranked by sqlite-vec when the extension is present,
otherwise with a bounded NumPy cosine pass. Entity mentions add a third ranking
signal and a co-occurrence query supplies related concepts. Results are fused
with reciprocal-rank fusion so no single retriever dominates.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

from video_t_research.errors import ProviderError, StorageError
from video_t_research.models import ResearchDoc, VideoScript
from video_t_research.providers.base import EmbeddingProvider
from video_t_research.settings import AppSettings
from video_t_research.store.db import connect, has_fts5, now_iso, transaction
from video_t_research.store.jobs import JobStore
from video_t_research.utils.paths import read_json, write_json_atomic

FALLBACK_DIMENSIONS = 96
RRF_K = 60
_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "did",
    "do",
    "does",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "this",
    "to",
    "was",
    "were",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "with",
}


@dataclass
class SearchHit:
    """One retrieved Moment with provenance."""

    job_id: str
    moment_id: str
    t_start: float
    t_end: float
    text: str
    frames: list[str]
    content_type: str
    score: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        """Serialise for the API and QA prompt."""
        return {
            "job_id": self.job_id,
            "moment_id": self.moment_id,
            "t_start": self.t_start,
            "t_end": self.t_end,
            "text": self.text,
            "frames": list(self.frames),
            "content_type": self.content_type,
            "score": round(self.score, 6),
        }


@dataclass
class IndexStats:
    """Counts produced by one indexing run."""

    moments: int = 0
    embeddings: int = 0
    entities: int = 0
    fts_enabled: bool = False
    warnings: list[str] | None = None


class ResearchIndex:
    """Local catalog queries used by the API and the QA pipeline."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.db_path = settings.catalog_path

    def _connect(self) -> sqlite3.Connection:
        return connect(self.db_path)

    def index_script(
        self,
        script: VideoScript,
        *,
        report: ResearchDoc | None = None,
        embeddings: EmbeddingProvider | None = None,
    ) -> IndexStats:
        """Replace this job's index rows with the current Script and report."""
        stats = IndexStats(warnings=[])
        connection = self._connect()
        try:
            stats.fts_enabled = has_fts5(connection)
            with transaction(connection):
                connection.execute("DELETE FROM moments WHERE job_id = ?", (script.job_id,))
                connection.execute("DELETE FROM embeddings WHERE job_id = ?", (script.job_id,))
                connection.execute("DELETE FROM entities WHERE job_id = ?", (script.job_id,))
                connection.execute("DELETE FROM entity_mentions WHERE job_id = ?", (script.job_id,))
                if stats.fts_enabled:
                    connection.execute("DELETE FROM moments_fts WHERE job_id = ?", (script.job_id,))
                for moment in script.moments:
                    vision_text = ""
                    content_type = "unknown"
                    if moment.vision is not None:
                        vision_text = " ".join(
                            [
                                moment.vision.description,
                                moment.vision.on_screen_text,
                                " ".join(moment.vision.entities),
                                " ".join(moment.vision.numbers),
                            ]
                        ).strip()
                        content_type = moment.vision.content_type
                    connection.execute(
                        """
                        INSERT OR REPLACE INTO moments (
                            job_id, moment_id, t_start, t_end, transcript,
                            vision_text, content_type, frames
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            script.job_id,
                            moment.moment_id,
                            moment.t_start,
                            moment.t_end,
                            moment.transcript,
                            vision_text,
                            content_type,
                            json.dumps(moment.frames, ensure_ascii=False),
                        ),
                    )
                    if stats.fts_enabled:
                        connection.execute(
                            "INSERT INTO moments_fts (moment_id, job_id, text) VALUES (?, ?, ?)",
                            (
                                moment.moment_id,
                                script.job_id,
                                moment.searchable_text or moment.transcript,
                            ),
                        )
                    stats.moments += 1
                if report is not None:
                    connection.execute(
                        """
                        INSERT OR REPLACE INTO reports (job_id, document, updated_at)
                        VALUES (?, ?, ?)
                        """,
                        (
                            script.job_id,
                            report.model_dump_json(),
                            now_iso(),
                        ),
                    )
                    self._insert_entities(connection, script, report)
                else:
                    self._insert_entities(connection, script, None)
            stats.entities = self._count_entities(connection, script.job_id)
        except sqlite3.Error as exc:
            raise StorageError(f"Could not index job {script.job_id!r}: {exc}") from exc
        finally:
            connection.close()

        stats.embeddings, warning = self._store_embeddings(script, embeddings)
        if warning:
            assert stats.warnings is not None
            stats.warnings.append(warning)
        return stats

    def _insert_entities(
        self,
        connection: sqlite3.Connection,
        script: VideoScript,
        report: ResearchDoc | None,
    ) -> None:
        entities: dict[str, tuple[str, str, set[str]]] = {}
        if report is not None:
            for entity in report.entities:
                key = entity.name.strip().lower()
                if not key:
                    continue
                entity_type, description, ids = entities.get(key, ("other", "", set()))
                entities[key] = (
                    entity.type or entity_type,
                    entity.description or description,
                    ids | set(entity.moment_ids),
                )
        valid_ids = set(script.moment_map())
        for moment in script.moments:
            if moment.vision is None:
                continue
            for name in moment.vision.entities:
                key = name.strip().lower()
                if not key:
                    continue
                entity_type, description, ids = entities.get(key, ("other", "", set()))
                entities[key] = (entity_type, description, ids | {moment.moment_id})
        for key, (entity_type, description, moment_ids) in entities.items():
            connection.execute(
                """
                INSERT INTO entities (job_id, name, type, description)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(job_id, name) DO UPDATE SET
                    type = excluded.type,
                    description = excluded.description
                """,
                (script.job_id, key, entity_type, description),
            )
            row = connection.execute(
                "SELECT id FROM entities WHERE job_id = ? AND name = ?",
                (script.job_id, key),
            ).fetchone()
            entity_id = int(row["id"]) if row is not None else 0
            for moment_id in sorted(moment_ids & valid_ids):
                if entity_id:
                    connection.execute(
                        """
                        INSERT OR REPLACE INTO entity_mentions
                        (entity_id, job_id, moment_id, mention_count)
                        VALUES (?, ?, ?, 1)
                        """,
                        (entity_id, script.job_id, moment_id),
                    )

    def _count_entities(self, connection: sqlite3.Connection, job_id: str) -> int:
        row = connection.execute(
            "SELECT COUNT(*) AS count FROM entities WHERE job_id = ?", (job_id,)
        ).fetchone()
        return int(row["count"] or 0) if row is not None else 0

    def _store_embeddings(
        self, script: VideoScript, embeddings: EmbeddingProvider | None
    ) -> tuple[int, str | None]:
        if not script.moments:
            return 0, None
        texts = [moment.searchable_text or moment.transcript or " " for moment in script.moments]
        warning: str | None = None
        vectors: list[list[float]] | None = None
        model = "local-hash"
        if embeddings is not None:
            try:
                vectors = embeddings.embed(texts)
                provider_name = getattr(embeddings, "name", "provider")
                model = f"{provider_name}:{getattr(embeddings, 'model', 'model')}"
            except (ProviderError, ValueError, RuntimeError) as exc:
                warning = f"Embedding provider failed; local hash vectors are used instead ({exc})."
        if vectors is None or len(vectors) != len(texts):
            vectors = [local_hash_embed(text) for text in texts]
            model = f"local-hash:{FALLBACK_DIMENSIONS}"
        stored = 0
        connection = self._connect()
        try:
            with transaction(connection):
                connection.execute("DELETE FROM embeddings WHERE job_id = ?", (script.job_id,))
                dimension: int | None = None
                prepared: list[np.ndarray] = []
                for text, vector in zip(texts, vectors, strict=True):
                    array = np.asarray(vector, dtype=np.float32)
                    if dimension is None:
                        dimension = int(array.size)
                    if (
                        array.size == 0
                        or array.size != dimension
                        or not bool(np.all(np.isfinite(array)))
                    ):
                        array = np.asarray(local_hash_embed(text), dtype=np.float32)
                        dimension = int(array.size)
                    prepared.append(array)
                for moment, array in zip(script.moments, prepared, strict=True):
                    connection.execute(
                        """
                        INSERT OR REPLACE INTO embeddings
                        (job_id, moment_id, model, dim, vector)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            script.job_id,
                            moment.moment_id,
                            model,
                            int(array.size),
                            array.tobytes(),
                        ),
                    )
                    stored += 1
        except sqlite3.Error as exc:
            raise StorageError(f"Could not store embeddings: {exc}") from exc
        finally:
            connection.close()
        return stored, warning

    def search_fts(
        self, query: str, *, job_id: str | None = None, limit: int = 12
    ) -> list[SearchHit]:
        """Keyword search over transcript and visual text."""
        terms = _query_terms(query)
        if not terms:
            return []
        connection = self._connect()
        try:
            if has_fts5(connection):
                expression = " OR ".join(f'"{term}"' for term in terms)
                sql = """
                    SELECT m.*, bm25(moments_fts) AS rank
                    FROM moments_fts
                    JOIN moments m ON m.job_id = moments_fts.job_id
                        AND m.moment_id = moments_fts.moment_id
                    WHERE moments_fts MATCH ?
                """
                params: list[Any] = [expression]
                if job_id:
                    sql += " AND m.job_id = ?"
                    params.append(job_id)
                sql += " ORDER BY rank LIMIT ?"
                params.append(max(1, limit))
                rows = connection.execute(sql, params).fetchall()
                return [
                    _hit_from_row(row, score=1.0 / (1.0 + abs(float(row["rank"] or 0.0))))
                    for row in rows
                ]
            like = f"%{terms[0]}%"
            sql = "SELECT * FROM moments WHERE (transcript LIKE ? OR vision_text LIKE ?)"
            params = [like, like]
            if job_id:
                sql += " AND job_id = ?"
                params.append(job_id)
            sql += " LIMIT ?"
            params.append(max(1, limit))
            rows = connection.execute(sql, params).fetchall()
            return [_hit_from_row(row, score=0.5) for row in rows]
        except sqlite3.Error as exc:
            raise StorageError(f"Keyword search failed: {exc}") from exc
        finally:
            connection.close()

    def search_vector(
        self,
        query: str,
        *,
        embeddings: EmbeddingProvider | None = None,
        job_id: str | None = None,
        limit: int = 12,
    ) -> list[SearchHit]:
        """Vector search with sqlite-vec or a NumPy cosine fallback."""
        query_vector: list[float] | None = None
        if embeddings is not None:
            try:
                vectors = embeddings.embed([query])
                query_vector = vectors[0] if vectors else None
            except (ProviderError, ValueError, RuntimeError):
                query_vector = None
        if query_vector is None:
            query_vector = local_hash_embed(query)
        array = np.asarray(query_vector, dtype=np.float32)
        norm = float(np.linalg.norm(array))
        if norm <= 0:
            return []
        connection = self._connect()
        try:
            sql = "SELECT job_id, moment_id, vector, dim FROM embeddings"
            params: list[Any] = []
            if job_id:
                sql += " WHERE job_id = ?"
                params.append(job_id)
            accelerated = _sqlite_vec_scores(connection, array, job_id, limit)
            if accelerated is not None:
                return self._hits_for_ids(accelerated, connection)
            rows = connection.execute(sql, params).fetchall()
            scored: list[tuple[float, str, str]] = []
            for row in rows:
                if int(row["dim"]) != int(array.size):
                    continue
                stored = np.frombuffer(row["vector"], dtype=np.float32)
                stored_norm = float(np.linalg.norm(stored))
                if stored_norm <= 0:
                    continue
                score = float(np.dot(array, stored) / (norm * stored_norm))
                scored.append((score, str(row["job_id"]), str(row["moment_id"])))
            scored.sort(reverse=True)
            if not scored:
                return []
            top = scored[: max(1, limit)]
            return self._hits_for_ids(top, connection)
        except sqlite3.Error as exc:
            raise StorageError(f"Vector search failed: {exc}") from exc
        finally:
            connection.close()

    def _hits_for_ids(
        self,
        scored: list[tuple[float, str, str]],
        connection: sqlite3.Connection,
    ) -> list[SearchHit]:
        hits: list[SearchHit] = []
        for score, job_id, moment_id in scored:
            row = connection.execute(
                "SELECT * FROM moments WHERE job_id = ? AND moment_id = ?",
                (job_id, moment_id),
            ).fetchone()
            if row is not None:
                hit = _hit_from_row(row, score=max(0.0, min(1.0, (score + 1.0) / 2.0)))
                hit.score = max(0.0, min(1.0, (score + 1.0) / 2.0))
                hits.append(hit)
        return hits

    def search_entities(
        self, query: str, *, job_id: str | None = None, limit: int = 12
    ) -> list[SearchHit]:
        """Find moments whose entities match query terms, including co-occurrence."""
        terms = _query_terms(query)
        if not terms:
            return []
        connection = self._connect()
        try:
            entity_sql = "SELECT id, job_id, name FROM entities"
            if job_id:
                entity_sql += " WHERE job_id = ?"
            entity_rows = connection.execute(
                entity_sql,
                ((job_id,) if job_id else ()),
            ).fetchall()
            matched_ids: set[int] = set()
            matched_names: set[str] = set()
            for row in entity_rows:
                name = str(row["name"]).lower()
                if any(term in name for term in terms):
                    matched_ids.add(int(row["id"]))
                    matched_names.add(name)
            if not matched_ids:
                return []
            placeholders = ",".join("?" for _ in matched_ids)
            sql = (
                "SELECT m.*, COUNT(*) AS mentions "  # noqa: S608 - placeholders generated
                "FROM entity_mentions em "
                "JOIN moments m ON m.job_id = em.job_id AND m.moment_id = em.moment_id "
                f"WHERE em.entity_id IN ({placeholders})"
            )
            params: list[Any] = sorted(matched_ids)
            if job_id:
                sql += " AND m.job_id = ?"
                params.append(job_id)
            sql += " GROUP BY m.job_id, m.moment_id ORDER BY mentions DESC LIMIT ?"
            params.append(max(1, limit))
            rows = connection.execute(sql, params).fetchall()
            return [_hit_from_row(row, score=0.7) for row in rows]
        except sqlite3.Error as exc:
            raise StorageError(f"Entity search failed: {exc}") from exc
        finally:
            connection.close()

    def hybrid_search(
        self,
        query: str,
        *,
        embeddings: EmbeddingProvider | None = None,
        job_id: str | None = None,
        limit: int = 12,
    ) -> list[SearchHit]:
        """Fuse keyword, vector, and entity rankings with reciprocal-rank fusion."""
        rankings = [
            self.search_fts(query, job_id=job_id, limit=limit * 2),
            self.search_vector(query, embeddings=embeddings, job_id=job_id, limit=limit * 2),
            self.search_entities(query, job_id=job_id, limit=limit * 2),
        ]
        scores: dict[tuple[str, str], float] = {}
        hits: dict[tuple[str, str], SearchHit] = {}
        for ranking in rankings:
            for rank, hit in enumerate(ranking):
                key = (hit.job_id, hit.moment_id)
                scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + rank + 1)
                hits.setdefault(key, hit)
        ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)[:limit]
        output: list[SearchHit] = []
        for key, score in ordered:
            hit = hits[key]
            hit.score = score
            output.append(hit)
        return output

    def moments_for_job(self, job_id: str) -> list[SearchHit]:
        """Return all indexed Moments for one job in timeline order."""
        connection = self._connect()
        try:
            rows = connection.execute(
                "SELECT * FROM moments WHERE job_id = ? ORDER BY t_start ASC", (job_id,)
            ).fetchall()
        finally:
            connection.close()
        return [_hit_from_row(row, score=0.0) for row in rows]

    def entities_for_job(self, job_id: str) -> list[dict[str, Any]]:
        """Return indexed entities and the Moments that mention them."""
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT e.id, e.name, e.type, e.description,
                       GROUP_CONCAT(em.moment_id) AS moment_ids
                FROM entities e
                LEFT JOIN entity_mentions em ON em.entity_id = e.id
                WHERE e.job_id = ?
                GROUP BY e.id
                ORDER BY e.name ASC
                """,
                (job_id,),
            ).fetchall()
        finally:
            connection.close()
        return [
            {
                "name": row["name"],
                "type": row["type"],
                "description": row["description"],
                "moment_ids": (
                    sorted(str(row["moment_ids"]).split(",")) if row["moment_ids"] else []
                ),
            }
            for row in rows
        ]

    def co_occurring_entities(self, job_id: str, *, limit: int = 20) -> list[dict[str, Any]]:
        """Entity pairs that appear in the same Moment, strongest first."""
        connection = self._connect()
        try:
            rows = connection.execute(
                """
                SELECT e1.name AS source, e2.name AS target, COUNT(*) AS weight
                FROM entity_mentions m1
                JOIN entity_mentions m2
                    ON m1.job_id = m2.job_id
                    AND m1.moment_id = m2.moment_id
                    AND m1.entity_id < m2.entity_id
                JOIN entities e1 ON e1.id = m1.entity_id
                JOIN entities e2 ON e2.id = m2.entity_id
                WHERE m1.job_id = ?
                GROUP BY e1.name, e2.name
                ORDER BY weight DESC, source ASC
                LIMIT ?
                """,
                (job_id, max(1, limit)),
            ).fetchall()
        finally:
            connection.close()
        return [
            {"source": row["source"], "target": row["target"], "weight": int(row["weight"])}
            for row in rows
        ]

    def load_report(self, job_id: str) -> ResearchDoc | None:
        """Load a stored report from SQLite."""
        connection = self._connect()
        try:
            row = connection.execute(
                "SELECT document FROM reports WHERE job_id = ?", (job_id,)
            ).fetchone()
        finally:
            connection.close()
        if row is None:
            return None
        try:
            return ResearchDoc.model_validate_json(row["document"])
        except ValueError:
            return None

    def load_script(self, job_id: str) -> VideoScript | None:
        """Load a job's Script from its artifact file."""
        path = self.settings.jobs_dir / job_id / "script.json"
        payload = read_json(path)
        if not isinstance(payload, dict):
            return None
        try:
            return VideoScript.model_validate(payload)
        except ValueError:
            return None

    def save_script(self, script: VideoScript) -> Path:
        """Persist a Script into the job artifact folder."""
        path = self.settings.jobs_dir / script.job_id / "script.json"
        write_json_atomic(path, script.model_dump(mode="json"))
        return path

    def jobs_store(self) -> JobStore:
        """Expose the job store backed by the same catalog."""
        return JobStore(self.db_path)


def _hit_from_row(row: sqlite3.Row, *, score: float) -> SearchHit:
    try:
        frames = json.loads(row["frames"] or "[]")
    except (json.JSONDecodeError, IndexError):
        frames = []
    parts = [str(row["transcript"] or ""), str(row["vision_text"] or "")]
    return SearchHit(
        job_id=str(row["job_id"]),
        moment_id=str(row["moment_id"]),
        t_start=float(row["t_start"]),
        t_end=float(row["t_end"]),
        text=" ".join(part.strip() for part in parts if part.strip()),
        frames=[str(frame) for frame in frames] if isinstance(frames, list) else [],
        content_type=str(row["content_type"] or "unknown"),
        score=score,
    )


def _query_terms(query: str) -> list[str]:
    tokens = [token.lower() for token in re.findall(r"[\w']+", query, flags=re.UNICODE)]
    terms: list[str] = []
    for token in tokens:
        if len(token) < 2 or token in _STOPWORDS:
            continue
        if token not in terms:
            terms.append(token)
    return terms[:12]


def local_hash_embed(text: str, dimensions: int = FALLBACK_DIMENSIONS) -> list[float]:
    """Deterministic offline embeddings for lexical retrieval fallback."""
    vector = [0.0] * dimensions
    for token in re.findall(r"[a-z0-9%']+", text.lower()):
        digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
        index = int.from_bytes(digest[:4], "little") % dimensions
        sign = 1.0 if digest[4] % 2 == 0 else -1.0
        vector[index] += sign * (1.0 + len(token) / 10.0)
    norm = math.sqrt(sum(value * value for value in vector))
    if norm <= 0:
        return vector
    return [value / norm for value in vector]


def _sqlite_vec_scores(
    connection: sqlite3.Connection,
    query: np.ndarray[Any, np.dtype[np.float32]],
    job_id: str | None,
    limit: int,
) -> list[tuple[float, str, str]] | None:
    """Use sqlite-vec's cosine function when the optional extension is present."""
    try:
        import sqlite_vec
    except ImportError:
        return None
    try:
        connection.enable_load_extension(True)
        sqlite_vec.load(connection)
        sql = "SELECT job_id, moment_id, vec_distance_cosine(vector, ?) AS distance FROM embeddings"
        params: list[Any] = [query.tobytes()]
        if job_id:
            sql += " WHERE job_id = ?"
            params.append(job_id)
        sql += " ORDER BY distance ASC LIMIT ?"
        params.append(max(1, limit))
        rows = connection.execute(sql, params).fetchall()
    except (sqlite3.Error, OSError, AttributeError):
        return None
    finally:
        with suppress(sqlite3.Error):
            connection.enable_load_extension(False)
    return [
        (
            max(0.0, min(1.0, 1.0 - float(row["distance"]))),
            str(row["job_id"]),
            str(row["moment_id"]),
        )
        for row in rows
    ]


def index_job(
    settings: AppSettings,
    script: VideoScript,
    report: ResearchDoc | None = None,
    *,
    embeddings: EmbeddingProvider | None = None,
) -> IndexStats:
    """Convenience wrapper used by the orchestrator."""
    return ResearchIndex(settings).index_script(script, report=report, embeddings=embeddings)
