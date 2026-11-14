# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""REST and SSE routes for the local web workbench.

The API is deliberately small and local-only: it accepts resumable uploads or a
public URL, drives the same resumable orchestrator as the CLI, streams progress
from the SQLite journal, and serves evidence (report, script, frames, range
video, grounded answers) back to the React app. Long model calls always run in
worker threads so the event stream stays live.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import re
import shutil
import time
from collections.abc import AsyncIterator, Iterator, Mapping
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any, cast

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from PIL import Image
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from video_t_research import __version__
from video_t_research.doctor import run_doctor
from video_t_research.errors import VideoTResearchError
from video_t_research.hardware import (
    ProfileSpec,
    detect_hardware,
    resolve_profile,
)
from video_t_research.keys import KeyStore
from video_t_research.logging import redact_text
from video_t_research.models import HardwareSummary, Message
from video_t_research.netguard import check_ingest_url
from video_t_research.pipeline.orchestrator import create_job_for_url
from video_t_research.pipeline.upload import UploadSession, upload_status
from video_t_research.providers.base import (
    EmbeddingProvider,
    ImageInput,
    LLMProvider,
    complete_text,
)
from video_t_research.providers.presets import PRESETS, normalise_provider
from video_t_research.providers.registry import (
    base_url_for,
    build_embeddings,
    build_llm,
    build_stt,
    build_vision,
    close_provider,
    fake_mode_enabled,
    resolve_slot,
)
from video_t_research.qa import QAService
from video_t_research.server.runner import JobRunner
from video_t_research.settings import (
    AppSettings,
    Profile,
    SlotName,
    SlotSettings,
    save_settings,
)
from video_t_research.store.index import ResearchIndex
from video_t_research.store.jobs import STAGES, JobRecord, JobStore
from video_t_research.utils.paths import ensure_dir, read_json, safe_filename

router = APIRouter()

WORKSPACE_ID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
VIDEO_MEDIA_TYPES = {
    ".mp4": "video/mp4",
    ".m4v": "video/mp4",
    ".mov": "video/quicktime",
    ".mkv": "video/x-matroska",
    ".webm": "video/webm",
    ".avi": "video/x-msvideo",
    ".mpg": "video/mpeg",
    ".mpeg": "video/mpeg",
    ".ts": "video/mp2t",
    ".mp3": "audio/mpeg",
    ".m4a": "audio/mp4",
    ".wav": "audio/wav",
    ".flac": "audio/flac",
    ".aac": "audio/aac",
    ".ogg": "audio/ogg",
    ".opus": "audio/opus",
}
STREAM_CHUNK = 1024 * 1024
SSE_POLL_SECONDS = 0.35
SSE_HEARTBEAT_SECONDS = 15.0
VISION_TEST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"description": {"type": "string"}},
    "required": ["description"],
}


# ---------------------------------------------------------------------------
# Dependencies
# ---------------------------------------------------------------------------


def get_settings(request: Request) -> AppSettings:
    """Return the settings resolved for this application instance."""
    return cast(AppSettings, request.app.state.settings)


def get_store(settings: Annotated[AppSettings, Depends(get_settings)]) -> JobStore:
    """Return a short-lived job store for the request."""
    return JobStore(settings.catalog_path)


def get_runner(request: Request) -> JobRunner:
    """Return the process-wide background runner."""
    runner = getattr(request.app.state, "runner", None)
    if isinstance(runner, JobRunner):
        return runner
    settings = cast(AppSettings, request.app.state.settings)
    replacement = JobRunner(settings)
    request.app.state.runner = replacement
    return replacement


SettingsDep = Annotated[AppSettings, Depends(get_settings)]
StoreDep = Annotated[JobStore, Depends(get_store)]
RunnerDep = Annotated[JobRunner, Depends(get_runner)]


# ---------------------------------------------------------------------------
# Request models
# ---------------------------------------------------------------------------


class UploadCreate(BaseModel):
    """Start a resumable upload."""

    filename: str = Field(min_length=1, max_length=255)
    size: int | None = Field(default=None, ge=1)


class UrlSubmit(BaseModel):
    """Queue a public URL for yt-dlp/direct download."""

    url: str = Field(min_length=4, max_length=4096)
    profile: Profile = Profile.AUTO


class SlotPayload(BaseModel):
    """One slot override in a settings update."""

    provider: str | None = None
    model: str | None = None


class SettingsUpdate(BaseModel):
    """Fields a user may change from the Settings screen."""

    profile: Profile | None = None
    offline: bool | None = None
    allow_private_hosts: list[str] | None = None
    provider_base_urls: dict[str, str] | None = None
    yt_dlp_cookies_from_browser: str | None = None
    yt_dlp_js_runtime: str | None = None
    slots: dict[SlotName, SlotPayload] | None = None


class KeyPayload(BaseModel):
    """Store or replace one provider API key."""

    provider: str = Field(min_length=1, max_length=64)
    key: str = Field(min_length=1, max_length=8192)


class ProviderTestRequest(BaseModel):
    """Test one configured capability slot."""

    slot: SlotName


class AskRequest(BaseModel):
    """A grounded question for one job."""

    question: str = Field(min_length=1, max_length=4000)
    workspace_id: str = ""


class WorkspaceCreate(BaseModel):
    """Create or reuse a conversation workspace."""

    name: str = Field(default="", max_length=120)
    workspace_id: str | None = None


# ---------------------------------------------------------------------------
# System and settings
# ---------------------------------------------------------------------------


@router.get("/health")
def health(settings: SettingsDep) -> dict[str, Any]:
    """Small unauthenticated health payload used by the UI shell."""
    return {
        "status": "ok",
        "name": "Video-T-Research",
        "version": __version__,
        "offline": settings.offline,
        "profile": settings.profile.value,
        "data_dir": str(settings.data_dir),
        "fake_providers": fake_mode_enabled(),
    }


@router.get("/hardware")
def hardware(settings: SettingsDep) -> dict[str, Any]:
    """Detected hardware, the recommended profile, and the effective profile."""
    return _hardware_payload(settings)


@router.get("/doctor")
def doctor(settings: SettingsDep, profile: Profile | None = None) -> dict[str, Any]:
    """Run the same local diagnostics as ``Video-T-Research doctor``."""
    return run_doctor(settings, profile=profile).to_dict()


@router.get("/settings")
def get_settings_payload(settings: SettingsDep) -> dict[str, Any]:
    """Return non-secret settings plus resolved slot information."""
    return _settings_payload(settings)


@router.put("/settings")
def update_settings(
    request: Request,
    payload: SettingsUpdate,
    settings: SettingsDep,
) -> dict[str, Any]:
    """Persist changes to the user config file and apply them in-process."""
    updates: dict[str, Any] = {}
    if payload.profile is not None:
        updates["profile"] = payload.profile
    if payload.offline is not None:
        updates["offline"] = payload.offline
    if payload.allow_private_hosts is not None:
        updates["allow_private_hosts"] = [
            host.strip() for host in payload.allow_private_hosts if host.strip()
        ]
    if payload.provider_base_urls is not None:
        updates["provider_base_urls"] = {
            normalise_provider(name): url.strip()
            for name, url in payload.provider_base_urls.items()
            if url.strip()
        }
    if payload.yt_dlp_cookies_from_browser is not None:
        from video_t_research.utils.ytdlp import validate_cookie_spec

        try:
            updates["yt_dlp_cookies_from_browser"] = validate_cookie_spec(
                payload.yt_dlp_cookies_from_browser
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.yt_dlp_js_runtime is not None:
        updates["yt_dlp_js_runtime"] = payload.yt_dlp_js_runtime
    if payload.slots:
        for slot_name, slot_payload in payload.slots.items():
            current = settings.slot(slot_name)
            provider = (
                slot_payload.provider if slot_payload.provider is not None else current.provider
            )
            model = (
                slot_payload.model if "model" in slot_payload.model_fields_set else current.model
            )
            try:
                updates[slot_name.value] = SlotSettings(provider=provider, model=model)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    updated = settings.model_copy(update=updates)
    try:
        save_settings(updated)
    except OSError as exc:
        raise HTTPException(
            status_code=500,
            detail=f"Could not write the config file: {exc}",
        ) from exc
    request.app.state.settings = updated
    runner = getattr(request.app.state, "runner", None)
    if isinstance(runner, JobRunner):
        runner.settings = updated
    return _settings_payload(updated)


@router.get("/settings/keys")
def list_keys(settings: SettingsDep) -> dict[str, Any]:
    """List which providers have credentials without returning any key."""
    return _keys_payload(settings)


@router.post("/settings/keys")
def set_key(payload: KeyPayload, settings: SettingsDep) -> dict[str, Any]:
    """Store a provider key in the OS keyring or the 0600 fallback file."""
    provider = normalise_provider(payload.provider)
    if provider not in PRESETS or provider in {"fake", "faster-whisper"}:
        raise HTTPException(status_code=400, detail=f"Unknown provider {provider!r}.")
    KeyStore(settings.config_file.parent / "keys.json").set(provider, payload.key)
    return _keys_payload(settings)


@router.delete("/settings/keys/{provider}")
def delete_key(provider: str, settings: SettingsDep) -> dict[str, Any]:
    """Remove a provider key from every local store we control."""
    KeyStore(settings.config_file.parent / "keys.json").delete(normalise_provider(provider))
    return _keys_payload(settings)


@router.post("/providers/test")
def test_provider(payload: ProviderTestRequest, settings: SettingsDep) -> dict[str, Any]:
    """Make one tiny provider call so Settings can verify a slot."""
    spec = _active_spec(settings)
    try:
        choice = resolve_slot(settings, payload.slot, spec)
    except VideoTResearchError as exc:
        return _provider_failure(payload.slot, exc.message, exc.hint)
    base = {
        "slot": payload.slot.value,
        "provider": choice.provider,
        "model": choice.model,
    }
    try:
        detail = _exercise_slot(settings, payload.slot, spec)
    except VideoTResearchError as exc:
        return {**base, "ok": False, "detail": redact_text(exc.message), "hint": exc.hint}
    except Exception as exc:  # pragma: no cover - defensive provider boundary
        return {
            **base,
            "ok": False,
            "detail": redact_text(f"{type(exc).__name__}: {exc}"),
            "hint": "Check the endpoint, model name, and provider logs.",
        }
    return {**base, "ok": True, "detail": detail}


# ---------------------------------------------------------------------------
# Uploads
# ---------------------------------------------------------------------------


@router.post("/uploads", status_code=201)
def create_upload(payload: UploadCreate, settings: SettingsDep) -> dict[str, Any]:
    """Create a resumable upload session."""
    session = UploadSession.create(
        _upload_sessions_dir(settings),
        payload.filename,
        payload.size,
    )
    return {**upload_status(session), "chunk_size": STREAM_CHUNK}


@router.get("/uploads/{upload_id}")
def get_upload(upload_id: str, settings: SettingsDep) -> dict[str, Any]:
    """Return the current offset so a client can resume."""
    session = _load_upload(settings, upload_id)
    return upload_status(session)


@router.patch("/uploads/{upload_id}")
async def append_upload(
    request: Request,
    upload_id: str,
    settings: SettingsDep,
    offset: Annotated[int | None, Header(alias="X-Upload-Offset")] = None,
) -> dict[str, Any]:
    """Stream request bytes into the upload's part file."""
    session = _load_upload(settings, upload_id)
    current = session.offset
    if offset is not None and offset != current:
        raise HTTPException(
            status_code=409,
            detail=f"Upload offset mismatch: expected {current}, got {offset}.",
        )
    if session.expected_size is not None and current >= session.expected_size:
        raise HTTPException(status_code=409, detail="Upload already complete.")
    async for chunk in request.stream():
        if chunk:
            session.append(chunk)
    return upload_status(session)


@router.post("/uploads/{upload_id}/complete", status_code=201)
def complete_upload(
    upload_id: str,
    settings: SettingsDep,
    store: StoreDep,
    runner: RunnerDep,
    profile: Annotated[Profile, Query()] = Profile.AUTO,
) -> dict[str, Any]:
    """Verify, move, and queue a completed upload."""
    session = _load_upload(settings, upload_id)
    staged = session.finalize()
    uploads_root = ensure_dir(settings.data_dir / "uploads")
    filename = safe_filename(staged.filename, fallback="video.mp4")
    destination = uploads_root / f"{staged.upload_id}_{filename}"
    try:
        shutil.move(str(staged.path), str(destination))
    except OSError as exc:
        raise HTTPException(status_code=500, detail=f"Could not store the upload: {exc}") from exc
    session.discard()
    job = store.create_job(
        staged.filename,
        source_path=str(destination),
        sha256=staged.sha256,
        size_bytes=staged.size_bytes,
        profile=profile.value,
    )
    runner.submit(job.job_id)
    return _job_payload(settings, store.require_job(job.job_id))


# ---------------------------------------------------------------------------
# Jobs
# ---------------------------------------------------------------------------


@router.post("/jobs/url", status_code=201)
def submit_url(
    payload: UrlSubmit,
    settings: SettingsDep,
    store: StoreDep,
    runner: RunnerDep,
) -> dict[str, Any]:
    """Validate a public URL and queue an ingest job."""
    url = payload.url.strip()
    check_ingest_url(url, settings)
    job = create_job_for_url(
        settings,
        url,
        profile=payload.profile.value,
        store=store,
    )
    runner.submit(job.job_id)
    return _job_payload(settings, store.require_job(job.job_id))


@router.get("/jobs")
def list_jobs(
    settings: SettingsDep,
    store: StoreDep,
    limit: int = Query(default=50, ge=1, le=500),
    status: str | None = Query(default=None),
) -> dict[str, Any]:
    """List jobs, newest first."""
    jobs = store.list_jobs(limit=limit, status=status)
    return {"jobs": [_job_payload(settings, job) for job in jobs]}


@router.get("/jobs/{job_id}")
def get_job(job_id: str, settings: SettingsDep, store: StoreDep) -> dict[str, Any]:
    """Return one job and which artifacts exist."""
    return _job_payload(settings, store.require_job(job_id))


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: str, settings: SettingsDep, store: StoreDep) -> dict[str, Any]:
    """Request cancellation after the current model step."""
    active = store.request_cancel(job_id)
    return {"cancelled": active, "job": _job_payload(settings, store.require_job(job_id))}


@router.post("/jobs/{job_id}/resume")
def resume_job(
    job_id: str,
    settings: SettingsDep,
    store: StoreDep,
    runner: RunnerDep,
    until: str | None = Query(default=None),
) -> dict[str, Any]:
    """Resume a paused, failed, or cancelled job from its artifacts."""
    if until is not None and until not in STAGES:
        raise HTTPException(status_code=400, detail=f"Unknown stage {until!r}.")
    job = store.require_job(job_id)
    if job.status == "done" and until is None:
        return {"scheduled": False, "job": _job_payload(settings, job)}
    if not job.is_terminal and runner.is_active(job_id):
        return {"scheduled": False, "job": _job_payload(settings, job)}
    if job.status in {"paused", "failed", "cancelled"}:
        store.update(
            job_id,
            status="queued",
            cancel_requested=False,
            error=None,
            error_hint=None,
            message="Waiting to resume",
            finished_at=None,
        )
    scheduled = runner.submit(job_id, until=until)
    return {
        "scheduled": scheduled,
        "job": _job_payload(settings, store.require_job(job_id)),
    }


@router.delete("/jobs/{job_id}")
def delete_job(job_id: str, settings: SettingsDep, store: StoreDep) -> dict[str, Any]:
    """Cancel an active job, or remove a finished job's artifacts and rows."""
    job = store.require_job(job_id)
    if not job.is_terminal:
        store.request_cancel(job_id)
        return {
            "deleted": False,
            "cancelling": True,
            "job": _job_payload(settings, store.require_job(job_id)),
        }
    job_dir = settings.jobs_dir / job_id
    if job_dir.is_dir():
        shutil.rmtree(job_dir, ignore_errors=True)
    if job.source_path:
        source = Path(job.source_path)
        if _is_within(source, settings.data_dir) and source.is_file():
            source.unlink(missing_ok=True)
    store.delete_job(job_id)
    return {"deleted": True, "job_id": job_id}


@router.get("/jobs/{job_id}/events")
async def job_events(
    request: Request,
    job_id: str,
    settings: SettingsDep,
    store: StoreDep,
    after: int = Query(default=0, ge=0),
) -> StreamingResponse:
    """Stream progress journal entries as Server-Sent Events."""
    store.require_job(job_id)
    header_id = request.headers.get("last-event-id", "")
    cursor = max(after, int(header_id) if header_id.isdigit() else 0)

    async def event_stream() -> AsyncIterator[str]:
        nonlocal cursor
        yield "retry: 1000\n\n"
        yield _sse("snapshot", _job_payload(settings, store.require_job(job_id)))
        heartbeat = time.monotonic()
        while True:
            if await request.is_disconnected():
                break
            events = store.events_after(job_id, cursor)
            for event in events:
                cursor = max(cursor, int(event["id"]))
                yield _sse("progress", event, event_id=int(event["id"]))
            current = store.get_job(job_id)
            if current is None:
                yield _sse("end", {"missing": True, "job": None})
                break
            if current.is_terminal and not events:
                yield _sse("end", {"job": _job_payload(settings, current)})
                break
            if time.monotonic() - heartbeat >= SSE_HEARTBEAT_SECONDS:
                yield ": keep-alive\n\n"
                heartbeat = time.monotonic()
            await asyncio.sleep(SSE_POLL_SECONDS)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=_sse_headers(),
    )


# ---------------------------------------------------------------------------
# Evidence and results
# ---------------------------------------------------------------------------


@router.get("/jobs/{job_id}/script")
def get_script(job_id: str, settings: SettingsDep, store: StoreDep) -> JSONResponse:
    """Return the validated Video Script, including Moments and vision."""
    store.require_job(job_id)
    payload = _read_artifact(settings, job_id, "script.json")
    if payload is None:
        raise HTTPException(status_code=404, detail="This job has no Script yet.")
    return JSONResponse(payload)


@router.get("/jobs/{job_id}/report")
def get_report(job_id: str, settings: SettingsDep, store: StoreDep) -> JSONResponse:
    """Return the research report, preferring the SQLite copy."""
    store.require_job(job_id)
    report = ResearchIndex(settings).load_report(job_id)
    if report is not None:
        return JSONResponse(report.model_dump(mode="json"))
    payload = _read_artifact(settings, job_id, "report.json")
    if payload is None:
        raise HTTPException(status_code=404, detail="This job has no report yet.")
    return JSONResponse(payload)


@router.get("/jobs/{job_id}/transcript")
def get_transcript(job_id: str, settings: SettingsDep, store: StoreDep) -> JSONResponse:
    """Return the merged transcript with word timestamps."""
    store.require_job(job_id)
    payload = _read_artifact(settings, job_id, "transcript.json")
    if payload is None:
        raise HTTPException(status_code=404, detail="This job has no transcript yet.")
    return JSONResponse(payload)


@router.get("/jobs/{job_id}/metadata")
def get_metadata(job_id: str, settings: SettingsDep, store: StoreDep) -> JSONResponse:
    """Return normalised ffprobe metadata."""
    store.require_job(job_id)
    payload = _read_artifact(settings, job_id, "metadata.json")
    if payload is None:
        raise HTTPException(status_code=404, detail="This job has no metadata yet.")
    return JSONResponse(payload)


@router.get("/jobs/{job_id}/frames")
def get_frames(job_id: str, settings: SettingsDep, store: StoreDep) -> JSONResponse:
    """Return the frame manifest."""
    store.require_job(job_id)
    payload = _read_artifact(settings, job_id, "frames.json")
    if payload is None:
        raise HTTPException(status_code=404, detail="This job has no frames manifest.")
    return JSONResponse(payload)


@router.get("/jobs/{job_id}/frames/{frame_path:path}")
def get_frame(
    job_id: str,
    frame_path: str,
    settings: SettingsDep,
    store: StoreDep,
) -> FileResponse:
    """Serve one extracted JPEG, with traversal protections."""
    store.require_job(job_id)
    job_dir = (settings.jobs_dir / job_id).resolve()
    frames_root = (job_dir / "frames").resolve()
    relative = frame_path.replace("\\", "/")
    if relative.startswith("frames/"):
        relative = relative[len("frames/") :]
    candidate = (frames_root / relative).resolve()
    try:
        candidate.relative_to(frames_root)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail="Frame not found.") from exc
    if candidate.suffix.lower() not in {".jpg", ".jpeg", ".png"} or not candidate.is_file():
        raise HTTPException(status_code=404, detail="Frame not found.")
    return FileResponse(candidate, media_type="image/jpeg")


@router.get("/jobs/{job_id}/video")
def stream_video(
    request: Request,
    job_id: str,
    settings: SettingsDep,
    store: StoreDep,
) -> StreamingResponse:
    """Stream the source video with byte-range support for the player."""
    path = _source_path(settings, store.require_job(job_id))
    if path is None:
        raise HTTPException(status_code=404, detail="The source media is not available.")
    size = path.stat().st_size
    media_type = VIDEO_MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")
    start, end, status = _range_for(request.headers.get("range"), size)
    length = end - start + 1
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(length),
        "Content-Type": media_type,
        "Content-Disposition": f'inline; filename="{safe_filename(path.name)}"',
        "Cache-Control": "private, max-age=0, must-revalidate",
    }
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"

    def body() -> Iterator[bytes]:
        with path.open("rb") as handle:
            handle.seek(start)
            remaining = length
            while remaining > 0:
                block = handle.read(min(STREAM_CHUNK, remaining))
                if not block:
                    break
                remaining -= len(block)
                yield block

    return StreamingResponse(
        body(),
        status_code=status,
        media_type=media_type,
        headers=headers,
    )


@router.head("/jobs/{job_id}/video")
def head_video(
    request: Request,
    job_id: str,
    settings: SettingsDep,
    store: StoreDep,
) -> Response:
    """Return video headers (including range metadata) without a body."""
    path = _source_path(settings, store.require_job(job_id))
    if path is None:
        raise HTTPException(status_code=404, detail="The source media is not available.")
    size = path.stat().st_size
    start, end, status = _range_for(request.headers.get("range"), size)
    headers = {
        "Accept-Ranges": "bytes",
        "Content-Length": str(end - start + 1),
        "Content-Type": VIDEO_MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream"),
    }
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"
    return Response(status_code=status, headers=headers)


@router.get("/jobs/{job_id}/entities")
def get_entities(job_id: str, settings: SettingsDep, store: StoreDep) -> dict[str, Any]:
    """Return indexed entities and their co-occurrence edges."""
    store.require_job(job_id)
    index = ResearchIndex(settings)
    return {
        "entities": index.entities_for_job(job_id),
        "edges": index.co_occurring_entities(job_id),
    }


@router.get("/search")
def search(
    settings: SettingsDep,
    q: str = Query(min_length=1, max_length=500),
    job_id: str | None = Query(default=None),
    limit: int = Query(default=12, ge=1, le=50),
) -> dict[str, Any]:
    """Hybrid keyword/vector/entity search across one job or the library."""
    hits = ResearchIndex(settings).hybrid_search(
        q,
        embeddings=None,
        job_id=job_id,
        limit=limit,
    )
    return {"query": q, "results": [hit.to_dict() for hit in hits]}


@router.post("/jobs/{job_id}/ask")
def ask(job_id: str, payload: AskRequest, settings: SettingsDep, store: StoreDep) -> dict[str, Any]:
    """Answer a question with validated timestamp citations."""
    job = store.require_job(job_id)
    llm, embeddings = _qa_providers(settings, job)
    try:
        answer = QAService(settings).answer(
            payload.question,
            job_id=job_id,
            workspace_id=_clean_workspace_id(payload.workspace_id),
            llm=llm,
            embeddings=embeddings,
        )
    finally:
        if llm is not None:
            close_provider(llm)
        if embeddings is not None:
            close_provider(embeddings)
    return answer.model_dump(mode="json")


@router.post("/jobs/{job_id}/chat")
def chat(
    job_id: str, payload: AskRequest, settings: SettingsDep, store: StoreDep
) -> StreamingResponse:
    """Stream a grounded answer as Server-Sent Events."""
    job = store.require_job(job_id)
    llm, embeddings = _qa_providers(settings, job)
    workspace_id = _clean_workspace_id(payload.workspace_id)
    service = QAService(settings)
    iterator = service.stream_answer(
        payload.question,
        job_id=job_id,
        workspace_id=workspace_id,
        llm=llm,
        embeddings=embeddings,
    )

    async def event_stream() -> AsyncIterator[str]:
        try:
            while True:
                event = await run_in_threadpool(_next_event, iterator)
                if event is None:
                    break
                yield _sse(str(event.get("type", "message")), event)
        except VideoTResearchError as exc:
            yield _sse("error", {"message": exc.message, "hint": exc.hint})
        finally:
            if llm is not None:
                close_provider(llm)
            if embeddings is not None:
                close_provider(embeddings)

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers=_sse_headers(),
    )


@router.get("/jobs/{job_id}/history")
def job_history(
    job_id: str,
    settings: SettingsDep,
    store: StoreDep,
    workspace_id: str = Query(default=""),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    """Return recent workspace conversation turns for this job."""
    store.require_job(job_id)
    identifier = _clean_workspace_id(workspace_id)
    if not identifier:
        return {"turns": []}
    turns = QAService(settings).history(identifier, job_id=job_id, limit=limit)
    return {"turns": [turn.model_dump(mode="json") for turn in turns]}


@router.get("/workspaces")
def list_workspaces(settings: SettingsDep) -> dict[str, Any]:
    """List local workspaces with turn counts."""
    return {"workspaces": QAService(settings).workspaces()}


@router.post("/workspaces", status_code=201)
def create_workspace(payload: WorkspaceCreate, settings: SettingsDep) -> dict[str, Any]:
    """Create a conversation workspace and return its identifier."""
    requested = _clean_workspace_id(payload.workspace_id or "")
    identifier = QAService(settings).ensure_workspace(requested, payload.name.strip())
    return {"workspace_id": identifier, "name": payload.name.strip() or identifier}


@router.get("/workspaces/{workspace_id}/history")
def workspace_history(
    workspace_id: str,
    settings: SettingsDep,
    job_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
) -> dict[str, Any]:
    """Return conversation memory for one workspace."""
    identifier = _clean_workspace_id(workspace_id)
    if not identifier:
        raise HTTPException(status_code=400, detail="Invalid workspace identifier.")
    turns = QAService(settings).history(identifier, job_id=job_id, limit=limit)
    return {"turns": [turn.model_dump(mode="json") for turn in turns]}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _hardware_payload(settings: AppSettings) -> dict[str, Any]:
    info = detect_hardware()
    resolved = resolve_profile(settings.profile, info)
    summary = HardwareSummary(
        system=info.system,
        machine=info.machine,
        cpu_cores=info.cpu_cores,
        ram_gb=round(info.ram_gb, 1),
        gpu_names=list(info.gpu_names),
        vram_gb=info.vram_gb,
        unified_memory_gb=info.unified_memory_gb,
        apple_silicon=info.apple_silicon,
        recommended_profile=resolved.recommended.value,
        effective_profile=resolved.profile.value,
        reason=resolved.reason,
        warnings=[*resolved.warnings, *info.notes],
    )
    return {
        **summary.model_dump(mode="json"),
        "profiles": [profile.value for profile in Profile],
    }


def _active_spec(settings: AppSettings) -> ProfileSpec:
    return resolve_profile(settings.profile).spec


def _settings_payload(settings: AppSettings) -> dict[str, Any]:
    resolved = resolve_profile(settings.profile)
    slots: dict[str, Any] = {}
    for slot_name in SlotName:
        selected = settings.slot(slot_name)
        entry: dict[str, Any] = {
            "provider": selected.provider,
            "model": selected.model,
        }
        try:
            choice = resolve_slot(settings, slot_name, resolved.spec)
        except VideoTResearchError as exc:
            entry["error"] = exc.message
        else:
            entry["resolved_provider"] = choice.provider
            entry["resolved_model"] = choice.model
        slots[slot_name.value] = entry
    return {
        "profile": settings.profile.value,
        "offline": settings.offline,
        "data_dir": str(settings.data_dir),
        "config_file": str(settings.config_file),
        "host": settings.host,
        "port": settings.port,
        "allow_private_hosts": list(settings.allow_private_hosts),
        "provider_base_urls": dict(settings.provider_base_urls),
        "yt_dlp_cookies_from_browser": settings.yt_dlp_cookies_from_browser,
        "yt_dlp_js_runtime": settings.yt_dlp_js_runtime,
        "profile_info": {
            "requested": resolved.requested.value,
            "recommended": resolved.recommended.value,
            "active": resolved.profile.value,
            "reason": resolved.reason,
            "warnings": list(resolved.warnings),
        },
        "slots": slots,
        "providers": _providers_payload(settings),
        "fake_providers": fake_mode_enabled(),
    }


def _providers_payload(settings: AppSettings) -> list[dict[str, Any]]:
    store = KeyStore(settings.config_file.parent / "keys.json")
    providers: list[dict[str, Any]] = []
    for preset in sorted(PRESETS.values(), key=lambda item: item.name):
        providers.append(
            {
                "name": preset.name,
                "label": preset.label,
                "kind": preset.kind,
                "base_url": base_url_for(settings, preset.name),
                "docs_url": preset.docs_url,
                "requires_key": preset.requires_key,
                "key_configured": bool(store.get(preset.name)) if preset.requires_key else None,
                "supports_multi_image": preset.supports_multi_image,
                "supports_json_schema": preset.supports_json_schema,
                "supports_embeddings": preset.supports_embeddings,
                "supports_vision": preset.supports_vision,
                "default_models": {
                    "stt": preset.default_stt_model,
                    "vision": preset.default_vision_model,
                    "reasoning": preset.default_llm_model,
                    "embedding": preset.default_embedding_model,
                },
            }
        )
    return providers


def _keys_payload(settings: AppSettings) -> dict[str, Any]:
    store = KeyStore(settings.config_file.parent / "keys.json")
    return {
        "keys": [
            {
                "provider": preset.name,
                "label": preset.label,
                "configured": bool(store.get(preset.name)),
                "requires_key": preset.requires_key,
            }
            for preset in sorted(PRESETS.values(), key=lambda item: item.name)
            if preset.requires_key
        ]
    }


def _provider_failure(slot: SlotName, message: str, hint: str | None) -> dict[str, Any]:
    return {
        "slot": slot.value,
        "provider": "",
        "model": "",
        "ok": False,
        "detail": redact_text(message),
        "hint": hint,
    }


def _exercise_slot(settings: AppSettings, slot: SlotName, spec: ProfileSpec) -> str:
    if slot is SlotName.STT:
        choice = resolve_slot(settings, slot, spec)
        if choice.provider == "faster-whisper":
            if importlib.util.find_spec("faster_whisper") is None:
                raise VideoTResearchError(
                    "faster-whisper is not installed.",
                    hint="Install with `uv sync --extra stt`.",
                )
            return "faster-whisper is installed; the model loads on first transcription."
        provider = build_stt(settings, spec)
        close_provider(provider)
        return "Speech provider is ready."

    if slot is SlotName.REASONING:
        llm_provider = build_llm(settings, spec)
        try:
            messages: list[Message] = [
                {"role": "user", "content": "Reply with the single word OK."}
            ]
            complete_text(llm_provider, messages)
        finally:
            close_provider(llm_provider)
        return "Model returned a completion."

    if slot is SlotName.VISION:
        vision_provider = build_vision(settings, spec)
        try:
            result = vision_provider.describe(
                [_probe_image()],
                "Return a JSON object with a one-line description of this image.",
                VISION_TEST_SCHEMA,
            )
        finally:
            close_provider(vision_provider)
        if not result:
            raise VideoTResearchError("The vision model returned an empty object.")
        return "Model returned a structured description."

    embedding_provider = build_embeddings(settings, spec)
    try:
        vectors = embedding_provider.embed(["Video-T-Research provider test"])
    finally:
        close_provider(embedding_provider)
    if not vectors or not vectors[0]:
        raise VideoTResearchError("The embedding model returned an empty vector.")
    return f"Model returned a {len(vectors[0])}-dimension vector."


def _probe_image() -> ImageInput:
    buffer = BytesIO()
    Image.new("RGB", (32, 32), (30, 41, 59)).save(buffer, format="JPEG")
    return ImageInput(data=buffer.getvalue(), mime_type="image/jpeg", name="provider-test.jpg")


def _qa_providers(
    settings: AppSettings, job: JobRecord
) -> tuple[LLMProvider | None, EmbeddingProvider | None]:
    spec = resolve_profile(job.profile or settings.profile.value).spec
    try:
        llm = build_llm(settings, spec)
    except VideoTResearchError:
        llm = None
    try:
        embeddings = build_embeddings(settings, spec)
    except VideoTResearchError:
        embeddings = None
    return llm, embeddings


def _next_event(iterator: Iterator[dict[str, Any]]) -> dict[str, Any] | None:
    try:
        return next(iterator)
    except StopIteration:
        return None


def _job_payload(settings: AppSettings, job: JobRecord) -> dict[str, Any]:
    job_dir = settings.jobs_dir / job.job_id
    source = _source_path(settings, job)
    payload = job.to_dict()
    payload["artifacts"] = {
        "video": source is not None,
        "script": (job_dir / "script.json").is_file(),
        "report": (job_dir / "report.json").is_file(),
        "transcript": (job_dir / "transcript.json").is_file(),
        "metadata": (job_dir / "metadata.json").is_file(),
        "frames": (job_dir / "frames").is_dir(),
    }
    return payload


def _source_path(settings: AppSettings, job: JobRecord) -> Path | None:
    if job.source_path:
        candidate = Path(job.source_path)
        if candidate.is_file():
            return candidate
    job_dir = settings.jobs_dir / job.job_id
    for candidate in sorted(job_dir.glob("source.*")):
        if candidate.is_file():
            return candidate
    return None


def _read_artifact(settings: AppSettings, job_id: str, filename: str) -> dict[str, Any] | None:
    payload = read_json(settings.jobs_dir / job_id / filename)
    return payload if isinstance(payload, dict) else None


def _range_for(value: str | None, size: int) -> tuple[int, int, int]:
    if not value:
        return 0, size - 1, 200
    if not value.startswith("bytes="):
        raise HTTPException(
            status_code=416,
            detail="Only byte ranges are supported.",
            headers={"Content-Range": f"bytes */{size}"},
        )
    spec = value[6:].split(",", 1)[0].strip()
    try:
        start_text, end_text = spec.split("-", 1)
        if start_text:
            start = int(start_text)
            end = int(end_text) if end_text else size - 1
        elif end_text:
            suffix = int(end_text)
            start = max(0, size - suffix)
            end = size - 1
        else:
            raise ValueError("empty range")
    except ValueError as exc:
        raise HTTPException(
            status_code=416,
            detail="Invalid byte range.",
            headers={"Content-Range": f"bytes */{size}"},
        ) from exc
    if start < 0 or start >= size or end < start:
        raise HTTPException(
            status_code=416,
            detail="Requested range is outside the file.",
            headers={"Content-Range": f"bytes */{size}"},
        )
    return start, min(end, size - 1), 206


def _upload_sessions_dir(settings: AppSettings) -> Path:
    return ensure_dir(settings.data_dir / "uploads" / "sessions")


def _load_upload(settings: AppSettings, upload_id: str) -> UploadSession:
    try:
        return UploadSession.load(_upload_sessions_dir(settings), upload_id)
    except VideoTResearchError as exc:
        raise HTTPException(status_code=404, detail=exc.message) from exc
    except (OSError, ValueError, KeyError) as exc:
        raise HTTPException(status_code=404, detail="Upload not found.") from exc


def _clean_workspace_id(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        return ""
    if WORKSPACE_ID.fullmatch(cleaned) is None:
        raise HTTPException(status_code=400, detail="Invalid workspace identifier.")
    return cleaned


def _is_within(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except (OSError, ValueError):
        return False
    return True


def _sse_headers() -> dict[str, str]:
    return {
        "Cache-Control": "no-cache, no-transform",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }


def _sse(event: str, data: Mapping[str, Any], *, event_id: int | None = None) -> str:
    lines: list[str] = []
    if event_id is not None:
        lines.append(f"id: {event_id}")
    lines.append(f"event: {event}")
    lines.append(f"data: {json.dumps(data, ensure_ascii=False, default=str)}")
    return "\n".join(lines) + "\n\n"
