# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Shot boundary detection with ffmpeg and a PySceneDetect fallback."""

from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, Field

from video_t_research.errors import MediaError
from video_t_research.pipeline.progress import ProgressCallback, emit
from video_t_research.utils.ffmpeg import run_ffmpeg
from video_t_research.utils.paths import write_json_atomic

SCENE_THRESHOLD = 0.30
_PTS_TIME = re.compile(r"pts_time:([0-9]+(?:\.[0-9]+)?)")


class Scene(BaseModel):
    """One shot, bounded by timestamps in seconds."""

    index: int
    start: float = Field(ge=0.0)
    end: float = Field(ge=0.0)

    @property
    def duration(self) -> float:
        """Scene length in seconds."""
        return max(0.0, self.end - self.start)


class SceneDetection(BaseModel):
    """Scene detection result and the method that produced it."""

    schema_version: int = 1
    source: str
    threshold: float = SCENE_THRESHOLD
    scenes: list[Scene] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


def detect_scenes(
    video_path: Path,
    duration: float,
    *,
    threshold: float = SCENE_THRESHOLD,
    progress: ProgressCallback | None = None,
) -> SceneDetection:
    """Detect cuts with ffmpeg, falling back to PySceneDetect when available."""
    emit(progress, "frames", 0.02, "Detecting scene changes")
    cuts: list[float] = []
    warnings: list[str] = []
    source = "ffmpeg"
    try:
        cuts = _ffmpeg_cuts(video_path, threshold)
    except MediaError as exc:
        warnings.append(str(exc))
        cuts = []

    if not cuts:
        fallback = _scenedetect_cuts(video_path, threshold)
        if fallback is not None:
            cuts = fallback
            source = "scenedetect"
        elif warnings:
            source = "interval"
    scenes = _build_scenes(cuts, duration)
    if source == "interval":
        warnings.append(
            "No shot cuts were detected; frames will be sampled on a minimum-interval grid."
        )
    emit(progress, "frames", 0.06, f"Detected {max(0, len(scenes) - 1)} scene change(s)")
    return SceneDetection(
        source=source,
        threshold=threshold,
        scenes=scenes,
        warnings=warnings,
    )


def write_scenes(output_dir: Path, detection: SceneDetection) -> Path:
    """Persist the scene artifact."""
    return write_json_atomic(output_dir / "scenes.json", detection.model_dump(mode="json"))


def _ffmpeg_cuts(video_path: Path, threshold: float) -> list[float]:
    result = run_ffmpeg(
        [
            "-hide_banner",
            "-nostdin",
            "-i",
            str(video_path),
            "-filter:v",
            f"select='gt(scene,{threshold})',showinfo",
            "-an",
            "-f",
            "null",
            "-",
        ],
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout)[-500:].strip()
        raise MediaError(f"ffmpeg scene detection failed: {detail}")
    return sorted(
        {
            round(float(match.group(1)), 3)
            for match in _PTS_TIME.finditer(result.stderr)
            if float(match.group(1)) > 0.1
        }
    )


def _scenedetect_cuts(video_path: Path, threshold: float) -> list[float] | None:
    try:
        from scenedetect import ContentDetector, detect
    except ImportError:
        return None
    try:
        scene_list = detect(str(video_path), ContentDetector(threshold=threshold * 100.0))
    except Exception:
        return None
    return sorted(
        {
            round(float(start.get_seconds()), 3)
            for start, _end in scene_list
            if start.get_seconds() > 0.1
        }
    )


def _build_scenes(cuts: list[float], duration: float) -> list[Scene]:
    boundaries = [0.0]
    for cut in sorted(cuts):
        if cut <= 0.1 or (duration and cut >= duration - 0.05):
            continue
        if cut - boundaries[-1] < 0.4:
            continue
        boundaries.append(float(cut))
    if duration > 0:
        boundaries.append(float(duration))
    if len(boundaries) < 2:
        end = max(duration, 0.0)
        return [Scene(index=0, start=0.0, end=end)] if end else []
    scenes: list[Scene] = []
    for index in range(len(boundaries) - 1):
        start = boundaries[index]
        end = boundaries[index + 1]
        if end - start <= 0.05:
            continue
        scenes.append(Scene(index=len(scenes), start=round(start, 3), end=round(end, 3)))
    return scenes
