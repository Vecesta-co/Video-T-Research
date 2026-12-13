# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""The resumable job orchestrator.

Each stage writes one artifact and is skipped when that artifact is already
valid. The job record is updated before and after every stage, progress is
journaled for SSE, and cancellation is checked from the stage callbacks so a
long transcription or vision pass can stop between items. Expensive stages also
consult the content-hash cache, making repeated uploads of the same video cheap.
"""

from __future__ import annotations

import logging
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

from pydantic import BaseModel

from video_t_research.errors import (
    CancelledError,
    ConfigurationError,
    JobError,
    VideoTResearchError,
)
from video_t_research.hardware import ProfileSpec, resolve_profile
from video_t_research.models import (
    ResearchDoc,
    Transcription,
    VideoScript,
)
from video_t_research.pipeline.audio import (
    AudioExtraction,
    extract_audio,
    write_audio_manifest,
)
from video_t_research.pipeline.frames import (
    FrameExtraction,
    extract_frames,
    write_frames,
)
from video_t_research.pipeline.moments import build_script
from video_t_research.pipeline.probe import MediaMetadata, probe_media
from video_t_research.pipeline.progress import ProgressCallback, ProgressEvent
from video_t_research.pipeline.scenes import (
    SceneDetection,
    detect_scenes,
    write_scenes,
)
from video_t_research.pipeline.transcribe import transcribe_chunks
from video_t_research.pipeline.upload import import_local_file
from video_t_research.pipeline.url import download_url
from video_t_research.pipeline.vision import describe_script
from video_t_research.providers.base import EmbeddingProvider, LLMProvider
from video_t_research.providers.registry import (
    build_embeddings,
    build_llm,
    build_stt,
    build_vision,
    close_provider,
    resolve_slot,
)
from video_t_research.settings import AppSettings, SlotName
from video_t_research.store.index import ResearchIndex
from video_t_research.store.jobs import (
    STAGES,
    STATUS_DONE,
    JobRecord,
    JobStore,
)
from video_t_research.synthesis import synthesize_report
from video_t_research.utils.paths import (
    ensure_dir,
    hash_file,
    read_json,
    safe_filename,
    write_json_atomic,
)

LOGGER = logging.getLogger(__name__)

ModelT = TypeVar("ModelT", bound=BaseModel)

METADATA_FILE = "metadata.json"
AUDIO_DIR = "audio"
CHUNKS_FILE = "chunks.json"
FRAMES_DIR = "frames"
FRAMES_FILE = "frames.json"
SCENES_FILE = "scenes.json"
TRANSCRIPT_FILE = "transcript.json"
SCRIPT_FILE = "script.json"
REPORT_FILE = "report.json"

STAGE_WEIGHTS: dict[str, float] = {
    "ingest": 0.02,
    "probe": 0.03,
    "audio": 0.07,
    "frames": 0.14,
    "stt": 0.24,
    "moments": 0.05,
    "vision": 0.22,
    "synthesize": 0.18,
    "index": 0.05,
}
STAGE_START: dict[str, float] = {}
_cursor = 0.0
for _stage in STAGES:
    STAGE_START[_stage] = _cursor
    _cursor += STAGE_WEIGHTS.get(_stage, 0.0)


@dataclass
class StageReporter:
    """Map stage-local progress to global progress and enforce cancellation."""

    store: JobStore
    job_id: str
    stage: str
    base: float = field(init=False)
    weight: float = field(init=False)
    started: float = field(init=False)
    last_fraction: float = field(init=False)
    last_write: float = field(init=False)

    def __post_init__(self) -> None:
        self.base = STAGE_START.get(self.stage, 0.0)
        self.weight = STAGE_WEIGHTS.get(self.stage, 0.0)
        self.started = time.monotonic()
        self.last_fraction = -1.0
        self.last_write = 0.0

    def check_cancel(self) -> None:
        """Raise when the user asked this job to stop."""
        if self.store.is_cancel_requested(self.job_id):
            raise CancelledError(
                "Job cancelled.",
                hint="Artifacts from completed stages are kept and can be resumed.",
            )

    def __call__(self, event: ProgressEvent) -> None:
        """Handle one stage progress event."""
        self.check_cancel()
        fraction = self.base + self.weight * max(0.0, min(1.0, event.fraction))
        now = time.monotonic()
        if fraction < 1.0 and fraction - self.last_fraction < 0.004 and now - self.last_write < 0.3:
            return
        self.last_fraction = fraction
        self.last_write = now
        eta = event.eta_seconds
        if eta is None:
            elapsed = now - self.started
            local = max(0.0, min(1.0, event.fraction))
            if local > 0.01 and elapsed > 0.2:
                eta = (elapsed / local) * (1.0 - local)
        self.store.set_progress(
            self.job_id,
            self.stage,
            fraction,
            event.message,
            eta_seconds=eta,
            detail=event.detail,
        )

    def emit(
        self,
        fraction: float,
        message: str = "",
        *,
        detail: dict[str, Any] | None = None,
    ) -> None:
        """Emit progress without constructing a ProgressEvent at the call site."""
        self(
            ProgressEvent(
                stage=self.stage,
                fraction=fraction,
                message=message,
                detail=detail or {},
            )
        )


def run_job(
    job_id: str,
    settings: AppSettings,
    *,
    store: JobStore | None = None,
    spec: ProfileSpec | None = None,
    until: str | None = None,
) -> JobRecord:
    """Run or resume a job through the fixed stage machine."""
    job_store = store or JobStore(settings.catalog_path)
    job = job_store.require_job(job_id)
    if until is not None and until not in STAGES:
        raise JobError(
            f"Unknown stage {until!r}.",
            hint=f"Choose one of: {', '.join(STAGES)}.",
        )
    if job.status == STATUS_DONE and until is None:
        return job
    settings.ensure_directories()
    job_dir = ensure_dir(settings.jobs_dir / job_id)
    profile = _profile_spec(job, settings, spec)
    job_store.mark_running(job_id, job.stage if job.stage in STAGES else "ingest")

    try:
        _stage_ingest(job_store, job_id, job_dir, settings)
        if _pause_if_done(job_store, job_id, until, "ingest"):
            return job_store.require_job(job_id)

        metadata = _stage_probe(job_store, job_id, job_dir)
        if _pause_if_done(job_store, job_id, until, "probe"):
            return job_store.require_job(job_id)

        audio = _stage_audio(job_store, job_id, job_dir, metadata)
        if _pause_if_done(job_store, job_id, until, "audio"):
            return job_store.require_job(job_id)

        frames = _stage_frames(job_store, job_id, job_dir, metadata, profile)
        if _pause_if_done(job_store, job_id, until, "frames"):
            return job_store.require_job(job_id)

        transcription = _stage_stt(job_store, job_id, job_dir, settings, profile, audio)
        if _pause_if_done(job_store, job_id, until, "stt"):
            return job_store.require_job(job_id)

        script = _stage_moments(job_store, job_id, job_dir, transcription, frames, metadata)
        if _pause_if_done(job_store, job_id, until, "moments"):
            return job_store.require_job(job_id)

        script = _stage_vision(job_store, job_id, job_dir, settings, profile, script)
        if _pause_if_done(job_store, job_id, until, "vision"):
            return job_store.require_job(job_id)

        report = _stage_synthesize(job_store, job_id, job_dir, settings, profile, script)
        if _pause_if_done(job_store, job_id, until, "synthesize"):
            return job_store.require_job(job_id)

        _stage_index(job_store, job_id, job_dir, settings, profile, script, report)
        if _pause_if_done(job_store, job_id, until, "index"):
            return job_store.require_job(job_id)

        job_store.mark_done(job_id)
    except CancelledError:
        job_store.mark_cancelled(job_id)
    except VideoTResearchError as exc:
        job_store.mark_failed(job_id, exc.message, exc.hint)
    except Exception as exc:
        LOGGER.exception("Unexpected failure while processing job %s", job_id)
        job_store.mark_failed(
            job_id,
            "Unexpected error while processing this video.",
            hint=f"{type(exc).__name__}: {exc}",
        )
    return job_store.require_job(job_id)


def create_job_for_file(
    settings: AppSettings,
    source: Path,
    *,
    profile: str = "auto",
    store: JobStore | None = None,
    progress: ProgressCallback | None = None,
) -> JobRecord:
    """Stage a local file with bounded memory and queue a research job."""
    job_store = store or JobStore(settings.catalog_path)
    settings.ensure_directories()
    staged = import_local_file(
        source,
        ensure_dir(settings.data_dir / "uploads"),
        progress=progress,
    )
    return job_store.create_job(
        staged.filename,
        source_path=str(staged.path),
        sha256=staged.sha256,
        size_bytes=staged.size_bytes,
        profile=profile,
    )


def create_job_for_url(
    settings: AppSettings,
    url: str,
    *,
    profile: str = "auto",
    store: JobStore | None = None,
) -> JobRecord:
    """Queue a job for a public URL; the ingest stage performs the download."""
    job_store = store or JobStore(settings.catalog_path)
    settings.ensure_directories()
    name = safe_filename(url.rstrip("/").rsplit("/", 1)[-1] or "url-video", fallback="url-video")
    return job_store.create_job(
        name,
        source_url=url,
        profile=profile,
    )


def _profile_spec(job: JobRecord, settings: AppSettings, spec: ProfileSpec | None) -> ProfileSpec:
    if spec is not None:
        return spec
    requested = job.profile or settings.profile.value
    return resolve_profile(requested).spec


def _pause_if_done(store: JobStore, job_id: str, until: str | None, stage: str) -> bool:
    if until is not None and stage == until:
        store.mark_paused(job_id, stage, f"Paused after {stage}")
        return True
    return False


def _stage_ingest(store: JobStore, job_id: str, job_dir: Path, settings: AppSettings) -> None:
    store.mark_running(job_id, "ingest")
    reporter = StageReporter(store, job_id, "ingest")
    job = store.require_job(job_id)
    reporter.emit(0.02, "Preparing the source media")
    path, source_name = _resolve_source(job, job_dir, settings, reporter)
    size = path.stat().st_size
    reporter.emit(0.2, "Hashing media for cache reuse")

    def _hash_progress(read: int, total: int) -> None:
        fraction = 0.2 + 0.75 * (read / max(1, total))
        reporter.emit(
            fraction,
            "Hashing media for cache reuse",
            detail={"bytes_read": read, "bytes_total": total},
        )

    sha = hash_file(path, progress=_hash_progress)
    store.update(
        job_id,
        source_path=str(path),
        source_name=source_name,
        sha256=sha,
        size_bytes=size,
    )
    reporter.emit(1.0, "Source ready", detail={"sha256": sha[:12], "bytes": size})


def _resolve_source(
    job: JobRecord,
    job_dir: Path,
    settings: AppSettings,
    reporter: StageReporter,
) -> tuple[Path, str]:
    if job.source_url and not job.source_path:
        result = download_url(job.source_url, job_dir, settings, progress=reporter)
        return result.path, result.title
    candidates: list[Path] = []
    if job.source_path:
        candidates.append(Path(job.source_path))
    candidates.extend(sorted(job_dir.glob("source.*")))
    for candidate in candidates:
        if not candidate.is_file():
            continue
        name = job.source_name or candidate.name
        suffix = candidate.suffix.lower()
        if suffix in {"", ".part", ".tmp"}:
            suffix = Path(name).suffix.lower() or ".mp4"
        target = job_dir / f"source{suffix}"
        if candidate.resolve() == target.resolve():
            return candidate, name
        if target.exists():
            return target, name
        try:
            shutil.move(str(candidate), str(target))
        except OSError as exc:
            raise JobError(f"Could not move the staged media into the job folder: {exc}") from exc
        return target, name
    raise JobError(
        "The source media for this job is missing.",
        hint="Submit the file again, or check that the data folder was not moved.",
    )


def _stage_probe(store: JobStore, job_id: str, job_dir: Path) -> MediaMetadata:
    store.mark_running(job_id, "probe")
    reporter = StageReporter(store, job_id, "probe")
    metadata_path = job_dir / METADATA_FILE
    metadata = _load_model(metadata_path, MediaMetadata)
    if metadata is not None:
        reporter.emit(1.0, "Metadata loaded")
        return metadata
    job = store.require_job(job_id)
    source = Path(job.source_path or "")
    reporter.emit(0.1, "Reading media metadata")
    cached = store.cache_get(job.sha256, "probe", "ffprobe-v1") if job.sha256 else None
    if cached is not None:
        try:
            metadata = MediaMetadata.model_validate(cached)
        except ValueError:
            metadata = None
    if metadata is None:
        metadata = probe_media(source)
        if job.sha256:
            store.cache_put(job.sha256, "probe", metadata.model_dump(mode="json"), "ffprobe-v1")
    write_json_atomic(metadata_path, metadata.model_dump(mode="json"))
    store.update(job_id, duration=metadata.duration)
    _append_warnings(store, job_id, metadata.warnings)
    reporter.emit(1.0, f"Probed {metadata.duration:.0f}s of media")
    return metadata


def _stage_audio(
    store: JobStore, job_id: str, job_dir: Path, metadata: MediaMetadata
) -> AudioExtraction:
    store.mark_running(job_id, "audio")
    reporter = StageReporter(store, job_id, "audio")
    audio_dir = job_dir / AUDIO_DIR
    path = job_dir / CHUNKS_FILE
    extraction = _load_model(path, AudioExtraction)
    if extraction is not None and _audio_files_present(extraction, audio_dir):
        reporter.emit(1.0, "Audio chunks loaded")
        return extraction
    job = store.require_job(job_id)
    source = Path(job.source_path or "")
    extraction = extract_audio(source, audio_dir, metadata, progress=reporter)
    write_audio_manifest(audio_dir, extraction)
    store.update(job_id, duration=metadata.duration)
    _append_warnings(store, job_id, extraction.warnings)
    reporter.emit(1.0, f"Audio ready ({len(extraction.chunks)} chunk(s))")
    return extraction


def _stage_frames(
    store: JobStore,
    job_id: str,
    job_dir: Path,
    metadata: MediaMetadata,
    spec: ProfileSpec,
) -> FrameExtraction:
    store.mark_running(job_id, "frames")
    reporter = StageReporter(store, job_id, "frames")
    frames_dir = job_dir / FRAMES_DIR
    frames_path = job_dir / FRAMES_FILE
    frames = _load_model(frames_path, FrameExtraction)
    if frames is not None and _frame_files_present(frames, job_dir):
        reporter.emit(1.0, "Frames loaded")
        return frames
    job = store.require_job(job_id)
    source = Path(job.source_path or "")
    if not metadata.has_video:
        frames = FrameExtraction(
            budget=0,
            interval_seconds=0.0,
            warnings=["No video stream: frames are unavailable."],
        )
        write_frames(job_dir, frames)
        _append_warnings(store, job_id, frames.warnings)
        reporter.emit(1.0, "No video stream")
        return frames

    scenes_path = job_dir / SCENES_FILE
    scenes = _load_model(scenes_path, SceneDetection)
    if scenes is None:
        scenes = detect_scenes(source, metadata.duration, progress=reporter)
        write_scenes(job_dir, scenes)
        _append_warnings(store, job_id, scenes.warnings)
    frames = extract_frames(
        source,
        frames_dir,
        metadata,
        spec,
        detection=scenes,
        progress=reporter,
    )
    write_frames(job_dir, frames)
    _append_warnings(store, job_id, frames.warnings)
    reporter.emit(1.0, f"Frames ready ({len(frames.frames)})")
    return frames


def _stage_stt(
    store: JobStore,
    job_id: str,
    job_dir: Path,
    settings: AppSettings,
    spec: ProfileSpec,
    audio: AudioExtraction,
) -> Transcription:
    store.mark_running(job_id, "stt")
    reporter = StageReporter(store, job_id, "stt")
    path = job_dir / TRANSCRIPT_FILE
    transcription = _load_model(path, Transcription)
    if transcription is not None:
        reporter.emit(1.0, "Transcript loaded")
        return transcription
    if not audio.has_audio or not audio.chunks:
        transcription = Transcription(segments=[], language=None)
        write_json_atomic(path, transcription.model_dump(mode="json"))
        reporter.emit(1.0, "No speech to transcribe")
        return transcription

    job = store.require_job(job_id)
    choice = resolve_slot(settings, SlotName.STT, spec)
    variant = f"{choice.provider}:{choice.model}:{audio.sample_rate}:v1"
    cached = store.cache_get(job.sha256, "stt", variant) if job.sha256 else None
    if cached is not None:
        try:
            transcription = Transcription.model_validate(cached)
        except ValueError:
            transcription = None
    if transcription is None:
        provider = build_stt(settings, spec)
        try:
            transcription = transcribe_chunks(
                audio.chunks,
                provider,
                job_dir / AUDIO_DIR,
                language=None,
                progress=reporter,
            )
        finally:
            close_provider(provider)
        if job.sha256:
            store.cache_put(
                job.sha256,
                "stt",
                transcription.model_dump(mode="json"),
                variant,
            )
    write_json_atomic(path, transcription.model_dump(mode="json"))
    reporter.emit(1.0, f"Transcript ready ({len(transcription.segments)} segments)")
    return transcription


def _stage_moments(
    store: JobStore,
    job_id: str,
    job_dir: Path,
    transcription: Transcription,
    frames: FrameExtraction,
    metadata: MediaMetadata,
) -> VideoScript:
    store.mark_running(job_id, "moments")
    reporter = StageReporter(store, job_id, "moments")
    path = job_dir / SCRIPT_FILE
    script = _load_model(path, VideoScript)
    if script is not None and script.moments:
        reporter.emit(1.0, "Script loaded")
        return script
    job = store.require_job(job_id)
    script = build_script(
        job_id=job_id,
        source_name=job.source_name,
        duration=metadata.duration,
        transcription=transcription,
        frames=frames,
    )
    write_json_atomic(path, script.model_dump(mode="json"))
    reporter.emit(1.0, f"Script ready ({len(script.moments)} moments)")
    return script


def _stage_vision(
    store: JobStore,
    job_id: str,
    job_dir: Path,
    settings: AppSettings,
    spec: ProfileSpec,
    script: VideoScript,
) -> VideoScript:
    store.mark_running(job_id, "vision")
    reporter = StageReporter(store, job_id, "vision")
    if not any(moment.frames for moment in script.moments):
        reporter.emit(1.0, "No frames to describe")
        return script
    try:
        provider = build_vision(settings, spec)
    except VideoTResearchError as exc:
        _append_warnings(store, job_id, [f"Vision skipped: {exc.message}"])
        reporter.emit(1.0, "Vision skipped")
        return script

    def _persist(current: VideoScript) -> None:
        write_json_atomic(job_dir / SCRIPT_FILE, current.model_dump(mode="json"))

    try:
        result = describe_script(
            script,
            job_dir,
            provider,
            progress=reporter,
            batch_images=spec.vision_batch_images,
            on_update=_persist,
        )
    finally:
        close_provider(provider)
    _append_warnings(store, job_id, result.warnings)
    reporter.emit(
        1.0,
        f"Vision ready ({result.described} described, {result.failed} skipped)",
    )
    return script


def _stage_synthesize(
    store: JobStore,
    job_id: str,
    job_dir: Path,
    settings: AppSettings,
    spec: ProfileSpec,
    script: VideoScript,
) -> ResearchDoc:
    store.mark_running(job_id, "synthesize")
    reporter = StageReporter(store, job_id, "synthesize")
    path = job_dir / REPORT_FILE
    report = _load_model(path, ResearchDoc)
    if report is not None:
        reporter.emit(1.0, "Report loaded")
        return report
    reporter.emit(0.05, "Finding chapters and building the report")
    llm = _try_llm(settings, spec, store, job_id)
    embeddings = _try_embeddings(settings, spec)
    try:
        try:
            report = synthesize_report(script, llm=llm, embeddings=embeddings)
        except VideoTResearchError as exc:
            _append_warnings(
                store,
                job_id,
                [f"LLM synthesis fell back to extractive mode: {exc.message}"],
            )
            report = synthesize_report(script, llm=None, embeddings=embeddings)
    finally:
        if llm is not None:
            close_provider(llm)
        if embeddings is not None:
            close_provider(embeddings)
    write_json_atomic(path, report.model_dump(mode="json"))
    reporter.emit(1.0, "Research report ready")
    return report


def _stage_index(
    store: JobStore,
    job_id: str,
    job_dir: Path,
    settings: AppSettings,
    spec: ProfileSpec,
    script: VideoScript,
    report: ResearchDoc,
) -> None:
    store.mark_running(job_id, "index")
    reporter = StageReporter(store, job_id, "index")
    reporter.emit(0.1, "Indexing transcript, visuals, and entities")
    embeddings = _try_embeddings(settings, spec)
    try:
        stats = ResearchIndex(settings).index_script(
            script,
            report=report,
            embeddings=embeddings,
        )
    finally:
        if embeddings is not None:
            close_provider(embeddings)
    if stats.warnings:
        _append_warnings(store, job_id, stats.warnings)
    reporter.emit(
        1.0,
        f"Indexed {stats.moments} moments and {stats.entities} entities",
    )


def _try_llm(
    settings: AppSettings, spec: ProfileSpec, store: JobStore, job_id: str
) -> LLMProvider | None:
    try:
        return build_llm(settings, spec)
    except ConfigurationError as exc:
        _append_warnings(store, job_id, [f"Reasoning model unavailable: {exc.message}"])
        return None
    except VideoTResearchError as exc:
        _append_warnings(store, job_id, [f"Reasoning model unavailable: {exc.message}"])
        return None


def _try_embeddings(settings: AppSettings, spec: ProfileSpec) -> EmbeddingProvider | None:
    try:
        return build_embeddings(settings, spec)
    except VideoTResearchError:
        return None


def _load_model(path: Path, model_type: type[ModelT]) -> ModelT | None:
    payload = read_json(path)
    if not isinstance(payload, dict):
        return None
    try:
        return model_type.model_validate(payload)
    except ValueError:
        return None


def _audio_files_present(extraction: AudioExtraction, audio_dir: Path) -> bool:
    if (
        extraction.has_audio
        and extraction.wav_path
        and not (audio_dir / extraction.wav_path).is_file()
    ):
        return False
    return all((audio_dir / chunk.path).is_file() for chunk in extraction.chunks)


def _frame_files_present(extraction: FrameExtraction, job_dir: Path) -> bool:
    return all((job_dir / frame.path).is_file() for frame in extraction.frames)


def _append_warnings(store: JobStore, job_id: str, warnings: list[str]) -> None:
    if not warnings:
        return
    job = store.require_job(job_id)
    merged = list(dict.fromkeys([*job.warnings, *warnings]))
    if merged != job.warnings:
        store.update(job_id, warnings=merged)
