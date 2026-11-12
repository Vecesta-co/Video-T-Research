# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Grounded question answering with hybrid retrieval and workspace memory.

Answers are built only from retrieved Moments. Every factual sentence is cited
with `[mm:ss]`, citations are validated back to indexed Moments, and their frame
paths travel with the answer so the UI can show visual evidence. With no LLM the
same service returns a deterministic extractive answer rather than failing.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from importlib.resources import files
from typing import Any

from video_t_research.errors import VideoTResearchError
from video_t_research.models import (
    Answer,
    Citation,
    ConversationTurn,
    Message,
)
from video_t_research.providers.base import (
    EmbeddingProvider,
    LLMProvider,
    complete_text,
    stream_text,
)
from video_t_research.settings import AppSettings
from video_t_research.store.db import connect, now_iso
from video_t_research.store.index import ResearchIndex, SearchHit
from video_t_research.utils.text import normalise_whitespace, quote_for_citation, untrusted_block
from video_t_research.utils.timecode import format_timestamp

_TIMESTAMP = re.compile(r"\[(?:(\d{1,2}):)?(\d{1,3}):(\d{2})\]")
_MOMENT_ID = re.compile(r"\bm_\d{6}\b")
_HISTORY_TURNS = 6
MAX_EVIDENCE_HITS = 8
MAX_CONTEXT_CHARS = 14_000


@dataclass
class RetrievalBundle:
    """Evidence selected for one question."""

    hits: list[SearchHit]
    history: list[ConversationTurn]


class QAService:
    """Hybrid retrieval, grounded answering, and per-workspace memory."""

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.index = ResearchIndex(settings)

    def retrieve(
        self,
        question: str,
        *,
        job_id: str | None = None,
        workspace_id: str = "",
        embeddings: EmbeddingProvider | None = None,
    ) -> RetrievalBundle:
        """Retrieve evidence plus recent conversation turns."""
        hits = self.index.hybrid_search(
            question,
            embeddings=embeddings,
            job_id=job_id,
            limit=MAX_EVIDENCE_HITS,
        )
        history = (
            self.history(workspace_id, job_id=job_id, limit=_HISTORY_TURNS) if workspace_id else []
        )
        return RetrievalBundle(hits=hits, history=history)

    def answer(
        self,
        question: str,
        *,
        job_id: str | None = None,
        workspace_id: str = "",
        llm: LLMProvider | None = None,
        embeddings: EmbeddingProvider | None = None,
    ) -> Answer:
        """Answer a question and persist the workspace turn."""
        cleaned_question = normalise_whitespace(question)
        if not cleaned_question:
            return Answer(answer="Ask a question about the video.", citations=[])
        bundle = self.retrieve(
            cleaned_question,
            job_id=job_id,
            workspace_id=workspace_id,
            embeddings=embeddings,
        )
        text: str
        if llm is not None and bundle.hits:
            text = self._llm_answer(cleaned_question, bundle, llm)
        else:
            text = self._extractive_answer(cleaned_question, bundle.hits)
        answer = self._finalise(text, bundle.hits, workspace_id)
        if workspace_id:
            self.add_turn(workspace_id, job_id, "user", cleaned_question)
            self.add_turn(workspace_id, job_id, "assistant", answer.answer, answer.citations)
        return answer

    def stream_answer(
        self,
        question: str,
        *,
        job_id: str | None = None,
        workspace_id: str = "",
        llm: LLMProvider | None = None,
        embeddings: EmbeddingProvider | None = None,
    ) -> Iterator[dict[str, Any]]:
        """Yield SSE-ready events for a streamed answer."""
        cleaned_question = normalise_whitespace(question)
        if not cleaned_question:
            yield {"type": "token", "text": "Ask a question about the video."}
            yield {"type": "done", "citations": []}
            return
        yield {"type": "status", "message": "Searching the local index"}
        bundle = self.retrieve(
            cleaned_question,
            job_id=job_id,
            workspace_id=workspace_id,
            embeddings=embeddings,
        )
        if not bundle.hits:
            text = "The video does not contain enough evidence to answer that question."
            yield {"type": "token", "text": text}
            answer = self._finalise(text, [], workspace_id)
        elif llm is None:
            text = self._extractive_answer(cleaned_question, bundle.hits)
            for chunk in _chunks(text, 48):
                yield {"type": "token", "text": chunk}
            answer = self._finalise(text, bundle.hits, workspace_id)
        else:
            yield {"type": "status", "message": "Generating a grounded answer"}
            collected: list[str] = []
            try:
                for token in stream_text(llm, self._messages(cleaned_question, bundle)):
                    collected.append(token)
                    yield {"type": "token", "text": token}
                text = "".join(collected).strip()
            except VideoTResearchError:
                text = self._extractive_answer(cleaned_question, bundle.hits)
                yield {"type": "token", "text": text}
            answer = self._finalise(text, bundle.hits, workspace_id)
        yield {
            "type": "citations",
            "citations": [citation.model_dump(mode="json") for citation in answer.citations],
        }
        if workspace_id:
            self.add_turn(workspace_id, job_id, "user", cleaned_question)
            self.add_turn(workspace_id, job_id, "assistant", answer.answer, answer.citations)
        yield {"type": "done", "answer": answer.model_dump(mode="json")}

    def _llm_answer(self, question: str, bundle: RetrievalBundle, llm: LLMProvider) -> str:
        try:
            return complete_text(llm, self._messages(question, bundle)).strip()
        except VideoTResearchError:
            return self._extractive_answer(question, bundle.hits)

    def _messages(self, question: str, bundle: RetrievalBundle) -> list[Message]:
        system = files("video_t_research.prompts").joinpath("qa.md").read_text(encoding="utf-8")
        context_parts: list[str] = []
        size = 0
        for hit in bundle.hits:
            block = (
                f"### Moment {hit.moment_id} at [{format_timestamp(hit.t_start)}]\n"
                f"{untrusted_block('evidence', hit.text[:1600])}\n"
                f"Content type: {hit.content_type}. Frames: {len(hit.frames)}."
            )
            if context_parts and size + len(block) > MAX_CONTEXT_CHARS:
                break
            context_parts.append(block)
            size += len(block)
        context = "\n\n".join(context_parts) or "No evidence was retrieved."
        messages: list[Message] = [{"role": "system", "content": system}]
        for turn in bundle.history[-_HISTORY_TURNS:]:
            messages.append({"role": turn.role, "content": turn.content[:2000]})
        messages.append(
            {
                "role": "user",
                "content": (
                    f"Question: {question}\n\nEvidence Moments:\n{context}\n\n"
                    "Answer using only this evidence and cite each factual sentence "
                    "with [mm:ss]."
                ),
            }
        )
        return messages

    def _extractive_answer(self, question: str, hits: Sequence[SearchHit]) -> str:
        if not hits:
            return "The video does not contain enough evidence to answer that question."
        sentences: list[str] = []
        for hit in hits[:4]:
            excerpt = _best_excerpt(hit.text)
            if not excerpt:
                continue
            citation = f"[{format_timestamp(hit.t_start)}]"
            if citation not in excerpt:
                excerpt = f"{excerpt} {citation}"
            if excerpt not in sentences:
                sentences.append(excerpt)
        if not sentences:
            return (
                "The video contains evidence related to this question, "
                "but no readable passage was indexed."
            )
        lead = "Based on the video evidence:"
        return f"{lead} " + " ".join(sentences[:4])

    def _finalise(self, text: str, hits: Sequence[SearchHit], workspace_id: str) -> Answer:
        sanitized = _sanitize_citations(text, hits)
        cleaned = (
            _clean_answer(sanitized)
            or "The video does not contain enough evidence to answer that question."
        )
        citations = resolve_citations(cleaned, hits)
        if not citations and hits:
            citations = [_citation_for_hit(hit) for hit in hits[: min(3, len(hits))]]
            cleaned = f"{cleaned}\n\nSources: " + " ".join(
                f"[{format_timestamp(citation.t_start)}]" for citation in citations
            )
        return Answer(answer=cleaned, citations=citations, workspace_id=workspace_id)

    # --- workspace memory -------------------------------------------------

    def ensure_workspace(self, workspace_id: str, name: str = "") -> str:
        """Create a workspace row if it does not exist."""
        identifier = workspace_id or uuid.uuid4().hex[:12]
        timestamp = now_iso()
        connection = connect(self.settings.catalog_path)
        try:
            connection.execute(
                """
                INSERT INTO workspaces (workspace_id, name, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(workspace_id) DO UPDATE SET updated_at = excluded.updated_at
                """,
                (identifier, name or identifier, timestamp, timestamp),
            )
        finally:
            connection.close()
        return identifier

    def add_turn(
        self,
        workspace_id: str,
        job_id: str | None,
        role: str,
        content: str,
        citations: Sequence[Citation] | None = None,
    ) -> None:
        """Append one conversation turn."""
        self.ensure_workspace(workspace_id)
        payload = [citation.model_dump(mode="json") for citation in (citations or [])]
        connection = connect(self.settings.catalog_path)
        try:
            connection.execute(
                """
                INSERT INTO chat_turns
                (workspace_id, job_id, role, content, citations, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    workspace_id,
                    job_id,
                    role,
                    content,
                    json.dumps(payload, ensure_ascii=False),
                    now_iso(),
                ),
            )
        finally:
            connection.close()

    def history(
        self, workspace_id: str, *, job_id: str | None = None, limit: int = 20
    ) -> list[ConversationTurn]:
        """Return recent turns, oldest first."""
        connection = connect(self.settings.catalog_path)
        try:
            sql = "SELECT * FROM chat_turns WHERE workspace_id = ?"
            params: list[Any] = [workspace_id]
            if job_id:
                sql += " AND (job_id = ? OR job_id IS NULL)"
                params.append(job_id)
            sql += " ORDER BY id DESC LIMIT ?"
            params.append(max(1, min(100, limit)))
            rows = connection.execute(sql, params).fetchall()
        finally:
            connection.close()
        turns: list[ConversationTurn] = []
        for row in reversed(rows):
            try:
                citations = [
                    Citation.model_validate(item) for item in json.loads(row["citations"] or "[]")
                ]
            except (json.JSONDecodeError, ValueError):
                citations = []
            turns.append(
                ConversationTurn(
                    role=row["role"],
                    content=row["content"],
                    citations=citations,
                    created_at=str(row["created_at"]),
                )
            )
        return turns

    def workspaces(self) -> list[dict[str, Any]]:
        """List local workspaces with turn counts."""
        connection = connect(self.settings.catalog_path)
        try:
            rows = connection.execute(
                """
                SELECT w.*, COUNT(t.id) AS turns
                FROM workspaces w LEFT JOIN chat_turns t ON t.workspace_id = w.workspace_id
                GROUP BY w.workspace_id ORDER BY w.updated_at DESC
                """
            ).fetchall()
        finally:
            connection.close()
        return [
            {
                "workspace_id": row["workspace_id"],
                "name": row["name"],
                "turns": int(row["turns"] or 0),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }
            for row in rows
        ]


def resolve_citations(text: str, hits: Sequence[SearchHit]) -> list[Citation]:
    """Match `[mm:ss]` and Moment IDs in an answer to retrieved evidence."""
    by_id = {hit.moment_id: hit for hit in hits}
    selected: list[SearchHit] = []
    for match in _TIMESTAMP.finditer(text):
        timestamp = _timestamp_seconds(match)
        hit = _hit_for_timestamp(timestamp, hits)
        if hit is not None and hit not in selected:
            selected.append(hit)
    for moment_id in _MOMENT_ID.findall(text):
        hit = by_id.get(moment_id)
        if hit is not None and hit not in selected:
            selected.append(hit)
    return [_citation_for_hit(hit) for hit in selected[:8]]


def _sanitize_citations(text: str, hits: Sequence[SearchHit]) -> str:
    """Drop timestamp or Moment-ID tokens that do not map to retrieved evidence."""
    identifiers = {hit.moment_id for hit in hits}

    def _timestamp(match: re.Match[str]) -> str:
        hit = _hit_for_timestamp(_timestamp_seconds(match), hits)
        return match.group(0) if hit is not None else ""

    cleaned = _TIMESTAMP.sub(_timestamp, text)
    return _MOMENT_ID.sub(
        lambda match: match.group(0) if match.group(0) in identifiers else "",
        cleaned,
    )


def _timestamp_seconds(match: re.Match[str]) -> int:
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    return hours * 3600 + minutes * 60 + seconds


def _hit_for_timestamp(timestamp: int, hits: Sequence[SearchHit]) -> SearchHit | None:
    for hit in hits:
        if hit.t_start - 1.0 <= timestamp <= hit.t_end + 1.0:
            return hit
    return None


def _citation_for_hit(hit: SearchHit) -> Citation:
    return Citation(
        moment_id=hit.moment_id,
        t_start=hit.t_start,
        t_end=hit.t_end,
        text=quote_for_citation(hit.text, 280),
        frames=list(hit.frames),
    )


def _clean_answer(text: str) -> str:
    """Trim an answer without collapsing intentional paragraph breaks."""
    normalised = text.replace("\r\n", "\n")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in normalised.split("\n")]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _best_excerpt(text: str, *, limit: int = 280) -> str:
    cleaned = normalise_whitespace(text)
    if not cleaned:
        return ""
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    for sentence in sentences:
        if len(sentence) >= 20:
            return quote_for_citation(sentence, limit)
    return quote_for_citation(cleaned, limit)


def _chunks(text: str, size: int) -> Iterator[str]:
    for start in range(0, len(text), size):
        yield text[start : start + size]


def ensure_workspace(settings: AppSettings, workspace_id: str, name: str = "") -> str:
    """Create a workspace without constructing a full QA service."""
    return QAService(settings).ensure_workspace(workspace_id, name)
