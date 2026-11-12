# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Audio extraction and silence-aware chunking with 2 s overlap.

Audio is converted once to 16 kHz mono PCM, scanned in bounded blocks to find
quiet cut points near ten-minute targets, then written as overlapping WAV chunks.
Peak memory is independent of video duration.
"""

from __future__ import annotations

import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from pydantic import BaseModel, Field

from video_t_research.errors import MediaError
from video_t_research.pipeline.probe import MediaMetadata
from video_t_research.pipeline.progress import ProgressCallback, emit
from video_t_research.utils.ffmpeg import run_ffmpeg
from video_t_research.utils.paths import ensure_dir, write_json_atomic

SAMPLE_RATE = 16_000
CHUNK_TARGET_SECONDS = 600.0
CHUNK_OVERLAP_SECONDS = 2.0
MIN_CHUNK_SECONDS = 20.0
SCAN_WINDOW_SECONDS = 0.1
SCAN_BLOCK_SECONDS = 10.0
COPY_FRAMES = 1_048_576


class AudioChunk(BaseModel):
    """One overlapping audio chunk."""

    index: int
    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)
    path: str
    sample_rate: int = SAMPLE_RATE

    @property
    def duration(self) -> float:
        """Chunk length in seconds."""
        return max(0.0, self.end - self.start)


class AudioExtraction(BaseModel):
    """Result of the audio stage."""

    schema_version: int = 1
    has_audio: bool
    sample_rate: int = SAMPLE_RATE
    wav_path: str | None = None
    chunks: list[AudioChunk] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


@dataclass
class _ChunkPlan:
    start: float
    end: float


def extract_audio(
    video_path: Path,
    output_dir: Path,
    metadata: MediaMetadata,
    *,
    progress: ProgressCallback | None = None,
) -> AudioExtraction:
    """Extract 16 kHz mono audio and split it into chunks."""
    ensure_dir(output_dir)
    emit(progress, "audio", 0.01, "Preparing audio")
    if not metadata.has_audio:
        emit(progress, "audio", 1.0, "No audio stream; skipping transcription")
        return AudioExtraction(
            has_audio=False,
            warnings=["No audio stream: transcription is empty."],
        )

    wav_path = output_dir / "audio.wav"
    emit(progress, "audio", 0.05, "Extracting 16 kHz mono audio")
    result = run_ffmpeg(
        [
            "-hide_banner",
            "-nostdin",
            "-y",
            "-i",
            str(video_path),
            "-map",
            "0:a:0",
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-c:a",
            "pcm_s16le",
            str(wav_path),
        ],
        check=False,
    )
    if result.returncode != 0 or not wav_path.is_file():
        detail = (result.stderr or result.stdout)[-600:].strip()
        raise MediaError(
            f"Could not extract audio: {detail or 'ffmpeg produced no audio file'}",
            hint="The audio stream may be corrupt. Try remuxing the file with ffmpeg.",
        )

    emit(progress, "audio", 0.2, "Finding quiet cut points")
    chunks = chunk_wav(wav_path, output_dir, progress=progress)
    emit(progress, "audio", 1.0, f"Created {len(chunks)} audio chunk(s)")
    return AudioExtraction(
        has_audio=True,
        wav_path=wav_path.name,
        chunks=[
            AudioChunk(
                index=index,
                start=round(chunk.start, 3),
                end=round(chunk.end, 3),
                path=chunk.path,
            )
            for index, chunk in enumerate(chunks)
        ],
    )


def chunk_wav(
    wav_path: Path,
    output_dir: Path,
    *,
    progress: ProgressCallback | None = None,
) -> list[AudioChunk]:
    """Split an existing 16 kHz mono WAV at quiet points with 2 s overlap."""
    ensure_dir(output_dir)
    with wave.open(str(wav_path), "rb") as handle:
        rate = handle.getframerate()
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        total_frames = handle.getnframes()
        duration = total_frames / float(rate or SAMPLE_RATE)

    if total_frames <= 0 or duration <= 0:
        return []
    if channels != 1 or width != 2:
        raise MediaError("Audio chunking expects 16-bit mono WAV input.")

    emit(progress, "audio", 0.22, "Scanning audio for silences")
    rms = _window_rms(wav_path, rate)
    plans = _plan_chunks(duration, rms)
    emit(progress, "audio", 0.7, f"Writing {len(plans)} audio chunk(s)")

    chunks: list[AudioChunk] = []
    for index, plan in enumerate(plans):
        filename = f"chunk_{index + 1:04d}.wav"
        destination = output_dir / filename
        _write_wav_range(wav_path, destination, plan.start, plan.end, rate)
        chunks.append(
            AudioChunk(
                index=index,
                start=round(plan.start, 3),
                end=round(plan.end, 3),
                path=filename,
                sample_rate=rate,
            )
        )
        emit(
            progress,
            "audio",
            0.7 + 0.3 * ((index + 1) / len(plans)),
            f"Wrote audio chunk {index + 1}/{len(plans)}",
            detail={"chunk": filename, "start": plan.start, "end": plan.end},
        )
    return chunks


def write_audio_manifest(output_dir: Path, extraction: AudioExtraction) -> Path:
    """Persist the audio stage artifact."""
    return write_json_atomic(output_dir / "chunks.json", extraction.model_dump(mode="json"))


def _window_rms(wav_path: Path, rate: int) -> np.ndarray:
    window_frames = max(1, int(rate * SCAN_WINDOW_SECONDS))
    block_frames = max(window_frames, int(rate * SCAN_BLOCK_SECONDS))
    values: list[float] = []
    with wave.open(str(wav_path), "rb") as handle:
        remaining = handle.getnframes()
        while remaining > 0:
            frames = min(block_frames, remaining)
            raw = handle.readframes(frames)
            remaining -= frames
            if not raw:
                break
            samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
            usable = (len(samples) // window_frames) * window_frames
            if usable:
                windows = samples[:usable].reshape(-1, window_frames)
                rms = np.sqrt(np.mean(windows * windows, axis=1))
                values.extend(float(value) for value in rms)
            tail = samples[usable:]
            if len(tail):
                values.append(float(np.sqrt(np.mean(tail * tail))))
    return np.asarray(values, dtype=np.float32)


def _plan_chunks(duration: float, rms: np.ndarray) -> list[_ChunkPlan]:
    plans: list[_ChunkPlan] = []
    if duration <= CHUNK_TARGET_SECONDS + 30.0:
        return [_ChunkPlan(0.0, duration)]

    start = 0.0
    guard = 0
    while start < duration:
        guard += 1
        if guard > 10_000:
            raise MediaError("Audio chunk planner did not converge.")
        remaining = duration - start
        if remaining <= CHUNK_TARGET_SECONDS + 30.0:
            plans.append(_ChunkPlan(start, duration))
            break
        target = start + CHUNK_TARGET_SECONDS
        cut = _choose_cut(target, duration, rms)
        cut = min(duration, max(start + MIN_CHUNK_SECONDS, cut))
        plans.append(_ChunkPlan(start, cut))
        next_start = max(0.0, cut - CHUNK_OVERLAP_SECONDS)
        if next_start <= start + 0.5:
            next_start = cut
        start = next_start
    return plans


def _choose_cut(target: float, duration: float, rms: np.ndarray) -> float:
    if len(rms) == 0:
        return min(target, duration)
    low = max(0.0, target - 90.0)
    high = min(duration, target + 90.0)
    start_index = int(low / SCAN_WINDOW_SECONDS)
    end_index = min(len(rms), int(np.ceil(high / SCAN_WINDOW_SECONDS)))
    if end_index <= start_index:
        return min(target, duration)
    window = rms[start_index:end_index]
    finite = np.where(np.isfinite(window), window, np.inf)
    threshold = max(0.0015, float(np.percentile(finite, 20)) * 2.0)
    quiet = np.where(finite <= threshold)[0]
    if len(quiet):
        times = (start_index + quiet + 0.5) * SCAN_WINDOW_SECONDS
        best = times[np.argmin(np.abs(times - target))]
        return float(min(max(best, low), high))
    best_index = int(np.argmin(finite))
    return float(min(max((start_index + best_index + 0.5) * SCAN_WINDOW_SECONDS, low), high))


def _write_wav_range(source: Path, destination: Path, start: float, end: float, rate: int) -> None:
    start_frame = max(0, int(start * rate))
    end_frame = max(start_frame, int(end * rate))
    with wave.open(str(source), "rb") as reader:
        reader.setpos(min(start_frame, reader.getnframes()))
        remaining = max(0, end_frame - start_frame)
        with wave.open(str(destination), "wb") as writer:
            writer.setnchannels(reader.getnchannels())
            writer.setsampwidth(reader.getsampwidth())
            writer.setframerate(reader.getframerate())
            while remaining > 0:
                frames = min(COPY_FRAMES, remaining)
                block = reader.readframes(frames)
                if not block:
                    break
                writer.writeframes(block)
                remaining -= frames
