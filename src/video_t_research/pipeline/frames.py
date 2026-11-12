# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Frame selection, ffmpeg extraction, dHash dedup, and frame budgets.

Each slot snaps to a nearby scene cut, with uniform fallback so static talks
still receive periodic evidence. Frames are JPEGs capped at 1024 px on the long
edge; near-duplicates are removed with a 64-bit difference hash.
"""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image
from pydantic import BaseModel, Field

from video_t_research.errors import MediaError
from video_t_research.hardware import ProfileSpec
from video_t_research.pipeline.probe import MediaMetadata
from video_t_research.pipeline.progress import ProgressCallback, ProgressTracker, emit
from video_t_research.pipeline.scenes import Scene, SceneDetection
from video_t_research.utils.ffmpeg import run_ffmpeg
from video_t_research.utils.paths import ensure_dir, write_json_atomic

MAX_LONG_EDGE = 1024
DHASH_DISTANCE = 5
STATIC_KEEP_SECONDS = 120.0
FRAME_SCALE = (
    "scale=w='min(iw,1024)':h='min(ih,1024)':force_original_aspect_ratio=decrease:flags=lanczos"
)


class FrameInfo(BaseModel):
    """One extracted evidence frame."""

    index: int
    timestamp: float = Field(ge=0.0)
    path: str
    dhash: str
    width: int
    height: int
    size_bytes: int


class FrameExtraction(BaseModel):
    """Result of the frames stage."""

    schema_version: int = 1
    budget: int
    interval_seconds: float
    dedup_distance: int = DHASH_DISTANCE
    frames: list[FrameInfo] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def frame_budget(duration: float, spec: ProfileSpec) -> tuple[int, float]:
    """Return the frame count and spacing for a duration/profile pair."""
    if duration <= 0:
        return 1, 1.0
    raw = math.ceil((duration / 60.0) * spec.frames_per_minute)
    budget = max(3, min(spec.max_frames, raw))
    budget = min(budget, max(1, math.ceil(duration / 1.0)))
    interval = max(1.0, duration / budget)
    return budget, interval


def select_timestamps(
    duration: float,
    scenes: list[Scene],
    budget: int,
) -> list[float]:
    """Choose timeline slots, snapping each to a nearby scene cut."""
    if duration <= 0 or budget <= 0:
        return []
    slot = duration / budget
    scene_starts = [scene.start for scene in scenes[1:]] if len(scenes) > 1 else []
    timestamps: list[float] = []
    for index in range(budget):
        target = min(duration - 0.05, (index + 0.5) * slot)
        nearest = min(scene_starts, key=lambda value: abs(value - target), default=None)
        chosen = target
        if nearest is not None and abs(nearest - target) <= slot * 0.45:
            chosen = nearest + min(0.5, max(0.05, slot * 0.05))
        chosen = max(0.0, min(duration - 0.05, chosen))
        if not timestamps or chosen - timestamps[-1] >= min(1.0, slot * 0.5):
            timestamps.append(round(chosen, 3))
    return timestamps[:budget]


def extract_frames(
    video_path: Path,
    output_dir: Path,
    metadata: MediaMetadata,
    spec: ProfileSpec,
    *,
    detection: SceneDetection | None = None,
    progress: ProgressCallback | None = None,
) -> FrameExtraction:
    """Extract evidence frames into ``output_dir`` and return the manifest."""
    ensure_dir(output_dir)
    if not metadata.has_video:
        emit(progress, "frames", 1.0, "No video stream; skipping frames")
        return FrameExtraction(
            budget=0,
            interval_seconds=0.0,
            warnings=["No video stream: visual evidence is unavailable."],
        )
    budget, interval = frame_budget(metadata.duration, spec)
    scenes = detection.scenes if detection else []
    timestamps = select_timestamps(metadata.duration, scenes, budget)
    emit(
        progress,
        "frames",
        0.1,
        f"Extracting up to {len(timestamps)} frame(s)",
        detail={"budget": budget, "duration": metadata.duration},
    )

    frames: list[FrameInfo] = []
    warnings: list[str] = []
    kept_hashes: list[tuple[int, float]] = []
    tracker = ProgressTracker(
        "frames", len(timestamps), progress, start=0.1, span=0.88, label="Extracting frames"
    )
    for timestamp in timestamps:
        filename = f"frame_{len(frames) + 1:06d}.jpg"
        destination = output_dir / filename
        if _extract_one(video_path, timestamp, destination):
            try:
                digest, width, height = dhash(destination)
            except (OSError, ValueError):
                destination.unlink(missing_ok=True)
                warnings.append(f"Could not read frame at {timestamp:.1f}s; skipped.")
                tracker.advance()
                continue
            duplicate = any(
                hamming(digest, previous) <= DHASH_DISTANCE
                and timestamp - previous_time < STATIC_KEEP_SECONDS
                for previous, previous_time in kept_hashes
            )
            if duplicate:
                destination.unlink(missing_ok=True)
            else:
                kept_hashes.append((digest, timestamp))
                frames.append(
                    FrameInfo(
                        index=len(frames),
                        timestamp=round(timestamp, 3),
                        path=f"frames/{filename}",
                        dhash=f"{digest:016x}",
                        width=width,
                        height=height,
                        size_bytes=destination.stat().st_size,
                    )
                )
        else:
            warnings.append(f"Frame extraction failed at {timestamp:.1f}s; skipped.")
        tracker.advance()
    emit(progress, "frames", 1.0, f"Kept {len(frames)} frame(s)")
    return FrameExtraction(
        budget=budget,
        interval_seconds=round(interval, 3),
        frames=frames,
        warnings=warnings,
    )


def write_frames(output_dir: Path, extraction: FrameExtraction) -> Path:
    """Persist the frames manifest."""
    return write_json_atomic(output_dir / "frames.json", extraction.model_dump(mode="json"))


def _extract_one(video_path: Path, timestamp: float, destination: Path) -> bool:
    result = run_ffmpeg(
        [
            "-hide_banner",
            "-nostdin",
            "-loglevel",
            "error",
            "-ss",
            f"{timestamp:.3f}",
            "-i",
            str(video_path),
            "-frames:v",
            "1",
            "-vf",
            FRAME_SCALE,
            "-q:v",
            "3",
            "-y",
            str(destination),
        ],
        check=False,
    )
    return result.returncode == 0 and destination.is_file() and destination.stat().st_size > 0


def dhash(path: Path) -> tuple[int, int, int]:
    """Return a 64-bit difference hash and the image dimensions."""
    with Image.open(path) as image:
        width, height = image.size
        grayscale = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        pixels = list(grayscale.tobytes())
    value = 0
    for row in range(8):
        for column in range(8):
            left = pixels[row * 9 + column]
            right = pixels[row * 9 + column + 1]
            value = (value << 1) | (1 if left > right else 0)
    return value, width, height


def hamming(left: int, right: int) -> int:
    """Hamming distance between two 64-bit hashes."""
    return (left ^ right).bit_count()


def verify_jpeg_limits(path: Path, max_long_edge: int = MAX_LONG_EDGE) -> bool:
    """Return whether a frame respects the long-edge cap."""
    try:
        with Image.open(path) as image:
            return max(image.size) <= max_long_edge
    except OSError as exc:
        raise MediaError(f"Could not read extracted frame: {exc}") from exc
