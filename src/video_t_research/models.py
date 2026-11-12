# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Typed domain models shared by providers, pipeline, store, and API.

The models are deliberately independent of any vendor SDK. Timestamps are
seconds from the start of the source video, and every claim in a research
document points back to an existing ``moment_id``.
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Message(TypedDict):
    """One chat message in the provider-neutral format."""

    role: Literal["system", "user", "assistant"]
    content: str


class WordTiming(BaseModel):
    """A single word with start/end timestamps in seconds."""

    model_config = ConfigDict(extra="ignore")

    text: str
    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)


class TranscriptSegment(BaseModel):
    """A speech segment with optional word-level timestamps."""

    model_config = ConfigDict(extra="ignore")

    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)
    text: str
    words: list[WordTiming] = Field(default_factory=list)
    no_speech_prob: float | None = None


class Transcription(BaseModel):
    """Speech-to-text output for one audio file."""

    segments: list[TranscriptSegment] = Field(default_factory=list)
    language: str | None = None
    language_probability: float | None = None

    @property
    def text(self) -> str:
        """Return the transcript as one readable string."""
        return " ".join(segment.text.strip() for segment in self.segments if segment.text.strip())


class MomentVision(BaseModel):
    """Visual description of a Moment's frames."""

    model_config = ConfigDict(extra="ignore")

    description: str = ""
    on_screen_text: str = ""
    content_type: str = "unknown"
    entities: list[str] = Field(default_factory=list)
    numbers: list[str] = Field(default_factory=list)


class Moment(BaseModel):
    """A 20-60 second evidence unit with transcript and frames."""

    model_config = ConfigDict(extra="ignore")

    moment_id: str
    t_start: float = Field(ge=0.0)
    t_end: float = Field(ge=0.0)
    transcript: str = ""
    frames: list[str] = Field(default_factory=list)
    vision: MomentVision | None = None

    @property
    def duration(self) -> float:
        """Length of the moment in seconds."""
        return max(0.0, self.t_end - self.t_start)

    @property
    def searchable_text(self) -> str:
        """Transcript plus trusted-as-data visual text, for indexing."""
        parts = [self.transcript]
        if self.vision is not None:
            parts.extend(
                [
                    self.vision.description,
                    self.vision.on_screen_text,
                    " ".join(self.vision.entities),
                    " ".join(self.vision.numbers),
                ]
            )
        return " ".join(part.strip() for part in parts if part.strip())


class VideoScript(BaseModel):
    """The Video-T-Research Script: validated evidence for one video."""

    model_config = ConfigDict(extra="ignore")

    schema_version: int = 1
    job_id: str = ""
    source_name: str = ""
    duration: float = Field(default=0.0, ge=0.0)
    language: str | None = None
    moments: list[Moment] = Field(default_factory=list)

    def moment_map(self) -> dict[str, Moment]:
        """Index moments by ID for citation validation."""
        return {moment.moment_id: moment for moment in self.moments}

    def find_moment(self, moment_id: str) -> Moment | None:
        """Return a moment by ID, or ``None`` when it does not exist."""
        for moment in self.moments:
            if moment.moment_id == moment_id:
                return moment
        return None


class Quote(BaseModel):
    """A verbatim quote tied to one moment."""

    text: str
    moment_id: str


class Claim(BaseModel):
    """A factual statement backed by one or more moments."""

    text: str
    moment_ids: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.5, ge=0.0, le=1.0)


class Chapter(BaseModel):
    """A topic-defined chapter in the research report."""

    title: str
    t_start: float = Field(ge=0.0)
    t_end: float = Field(ge=0.0)
    summary: str
    key_points: list[str] = Field(default_factory=list)
    quotes: list[Quote] = Field(default_factory=list)
    frames: list[str] = Field(default_factory=list)


class ResearchEntity(BaseModel):
    """A named entity and the moments where it appears."""

    name: str
    type: str = "other"
    description: str = ""
    moment_ids: list[str] = Field(default_factory=list)


class GlossaryTerm(BaseModel):
    """A term and its plain-language definition."""

    term: str
    definition: str


class TimelineEntry(BaseModel):
    """A notable event placed on the video timeline."""

    label: str
    t_start: float = Field(ge=0.0)
    t_end: float = Field(ge=0.0)
    description: str = ""


class NumberStat(BaseModel):
    """A number or statistic with its supporting moment."""

    label: str
    value: str
    unit: str = ""
    moment_id: str | None = None


class ActionItem(BaseModel):
    """Something the viewer could do next."""

    text: str
    moment_ids: list[str] = Field(default_factory=list)


class OpenQuestion(BaseModel):
    """A question the video leaves unresolved."""

    text: str
    moment_ids: list[str] = Field(default_factory=list)


class FAQItem(BaseModel):
    """A frequently asked question and its answer."""

    question: str
    answer: str
    moment_ids: list[str] = Field(default_factory=list)


class SaliencePoint(BaseModel):
    """Importance score for one moment over time."""

    t: float = Field(ge=0.0)
    moment_id: str
    score: float = Field(ge=0.0, le=1.0)


class ChapterDuration(BaseModel):
    """Duration of a chapter, for charting."""

    chapter: str
    seconds: float = Field(ge=0.0)


class EntityFrequency(BaseModel):
    """How often an entity occurs."""

    name: str
    count: int = Field(ge=0)


class ContentTypeShare(BaseModel):
    """How many moments have a given visual content type."""

    content_type: str
    count: int = Field(ge=0)


class ChartData(BaseModel):
    """Chart-ready data derived deterministically from the script."""

    salience_by_time: list[SaliencePoint] = Field(default_factory=list)
    chapter_durations: list[ChapterDuration] = Field(default_factory=list)
    entity_frequency: list[EntityFrequency] = Field(default_factory=list)
    content_type_mix: list[ContentTypeShare] = Field(default_factory=list)


class ResearchDoc(BaseModel):
    """The complete evidence-first research report for one video."""

    model_config = ConfigDict(extra="ignore")

    schema_version: int = 1
    job_id: str = ""
    title: str
    tldr: str
    executive_summary: str
    chapters: list[Chapter] = Field(default_factory=list)
    key_takeaways: list[str] = Field(default_factory=list)
    claims: list[Claim] = Field(default_factory=list)
    entities: list[ResearchEntity] = Field(default_factory=list)
    glossary: list[GlossaryTerm] = Field(default_factory=list)
    timeline: list[TimelineEntry] = Field(default_factory=list)
    numbers_and_stats: list[NumberStat] = Field(default_factory=list)
    action_items: list[ActionItem] = Field(default_factory=list)
    open_questions: list[OpenQuestion] = Field(default_factory=list)
    faq: list[FAQItem] = Field(default_factory=list)
    mind_map: str = ""
    chart_data: ChartData = Field(default_factory=ChartData)

    @field_validator("title", "tldr", "executive_summary")
    @classmethod
    def _non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("report text fields must not be empty")
        return cleaned


class Citation(BaseModel):
    """A timestamped source for one answer."""

    moment_id: str
    t_start: float = Field(ge=0.0)
    t_end: float = Field(ge=0.0)
    text: str
    frames: list[str] = Field(default_factory=list)


class Answer(BaseModel):
    """A grounded answer with validated citations."""

    answer: str
    citations: list[Citation] = Field(default_factory=list)
    workspace_id: str = ""


class ConversationTurn(BaseModel):
    """One persisted conversation turn."""

    role: Literal["user", "assistant"]
    content: str
    citations: list[Citation] = Field(default_factory=list)
    created_at: str = ""


class HardwareSummary(BaseModel):
    """Public hardware summary for the API."""

    system: str
    machine: str
    cpu_cores: int
    ram_gb: float
    gpu_names: list[str]
    vram_gb: float | None
    unified_memory_gb: float | None
    apple_silicon: bool
    recommended_profile: str
    effective_profile: str
    reason: str
    warnings: list[str] = Field(default_factory=list)


class ProviderTestResult(BaseModel):
    """Result of testing one provider slot."""

    ok: bool
    provider: str
    model: str
    latency_ms: int | None = None
    detail: str = ""
    error: str | None = None


class ScriptSummary(BaseModel):
    """Lightweight script projection for API lists."""

    job_id: str
    source_name: str
    duration: float
    language: str | None
    moment_count: int
    description: str = ""


def dump_model(model: BaseModel) -> dict[str, Any]:
    """Serialise a pydantic model to a JSON-compatible dict."""
    return model.model_dump(mode="json")
