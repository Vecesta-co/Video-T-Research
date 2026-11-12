# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""ffprobe metadata, including the edge cases that break naive pipelines."""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from video_t_research.errors import ProbeError
from video_t_research.utils.ffmpeg import probe_json


class StreamInfo(BaseModel):
    """Normalised subset of one ffprobe stream."""

    index: int
    codec_type: str
    codec_name: str | None = None
    width: int | None = None
    height: int | None = None
    frame_rate: float | None = None
    sample_rate: int | None = None
    channels: int | None = None
    duration: float | None = None
    bit_rate: int | None = None
    language: str | None = None
    pixel_format: str | None = None


class MediaMetadata(BaseModel):
    """Everything the pipeline needs to know about a source file."""

    model_config = ConfigDict(extra="ignore")

    schema_version: int = 1
    filename: str
    size_bytes: int
    duration: float = Field(ge=0.0)
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    vfr: bool = False
    rotation: int = 0
    has_video: bool = False
    has_audio: bool = False
    video_codec: str | None = None
    audio_codec: str | None = None
    container: str | None = None
    bit_rate: int | None = None
    sample_rate: int | None = None
    channels: int | None = None
    tags: dict[str, str] = Field(default_factory=dict)
    streams: list[StreamInfo] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)

    @property
    def is_vertical(self) -> bool:
        """Whether the display orientation is portrait."""
        if self.width is None or self.height is None:
            return False
        if self.rotation in {90, 270}:
            return self.width > self.height
        return self.height > self.width

    @property
    def is_4k_or_larger(self) -> bool:
        """Whether the source is at least UHD-sized before rotation."""
        if self.width is None or self.height is None:
            return False
        return max(self.width, self.height) >= 3840 or min(self.width, self.height) >= 2160


def _fraction_to_float(value: str | None) -> float | None:
    if not value or value in {"0/0", "N/A"}:
        return None
    try:
        fraction = Fraction(value)
        if fraction.denominator == 0:
            return None
        result = float(fraction)
    except (ValueError, ZeroDivisionError):
        return None
    return result if result > 0 else None


def _float(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result >= 0 else None


def _int(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rotation(stream: dict[str, Any]) -> int:
    tags = stream.get("tags") or {}
    rotate = tags.get("rotate") if isinstance(tags, dict) else None
    if rotate is not None:
        try:
            return int(float(rotate)) % 360
        except (TypeError, ValueError):
            pass
    for entry in stream.get("side_data_list") or []:
        if not isinstance(entry, dict):
            continue
        rotation = entry.get("rotation")
        if rotation is not None:
            try:
                return int(float(rotation)) % 360
            except (TypeError, ValueError):
                continue
    return 0


def _duration(payload: dict[str, Any], streams: list[StreamInfo]) -> float:
    format_info = _dict(payload.get("format"))
    candidates = [_float(format_info.get("duration"))]
    candidates.extend(stream.duration for stream in streams)
    for candidate in candidates:
        if candidate and candidate > 0:
            return candidate
    return 0.0


def parse_probe(payload: dict[str, Any], *, filename: str, size_bytes: int) -> MediaMetadata:
    """Normalise ffprobe's JSON into :class:`MediaMetadata`."""
    raw_streams = payload.get("streams") or []
    streams: list[StreamInfo] = []
    for raw in raw_streams:
        if not isinstance(raw, dict):
            continue
        codec_type = str(raw.get("codec_type") or "unknown")
        tags = raw.get("tags") if isinstance(raw.get("tags"), dict) else {}
        streams.append(
            StreamInfo(
                index=_int(raw.get("index")) or 0,
                codec_type=codec_type,
                codec_name=raw.get("codec_name"),
                width=_int(raw.get("width")),
                height=_int(raw.get("height")),
                frame_rate=_fraction_to_float(raw.get("avg_frame_rate"))
                or _fraction_to_float(raw.get("r_frame_rate")),
                sample_rate=_int(raw.get("sample_rate")),
                channels=_int(raw.get("channels")),
                duration=_float(raw.get("duration")),
                bit_rate=_int(raw.get("bit_rate")),
                language=tags.get("language") if isinstance(tags, dict) else None,
                pixel_format=raw.get("pix_fmt"),
            )
        )

    video = next((stream for stream in streams if stream.codec_type == "video"), None)
    audio = next((stream for stream in streams if stream.codec_type == "audio"), None)
    if video is None and audio is None:
        raise ProbeError(
            f"{filename!r} has no audio or video streams.",
            hint="The file may be corrupt, encrypted, or not a media file.",
        )

    raw_video = next(
        (raw for raw in raw_streams if isinstance(raw, dict) and raw.get("codec_type") == "video"),
        {},
    )
    rotation = _rotation(raw_video) if isinstance(raw_video, dict) else 0
    duration = _duration(payload, streams)
    format_info = _dict(payload.get("format"))
    raw_tags = format_info.get("tags")
    format_tags: dict[str, Any] = raw_tags if isinstance(raw_tags, dict) else {}
    tags = {
        str(key): str(value)
        for key, value in format_tags.items()
        if str(key).lower() not in {"encoder", "handler_name"}
    }

    warnings: list[str] = []
    fps: float | None = None
    vfr = False
    if video is not None:
        avg = _fraction_to_float(raw_video.get("avg_frame_rate"))
        real = _fraction_to_float(raw_video.get("r_frame_rate"))
        fps = avg or real
        if avg and real and abs(avg - real) / max(avg, real) > 0.02:
            vfr = True
            warnings.append(
                f"Variable frame rate detected (average {avg:.3f} fps, base {real:.3f} fps)."
            )
        if rotation in {90, 270}:
            warnings.append(f"Video is rotated {rotation}°; frames are normalised on extraction.")
        if video.width and video.height and max(video.width, video.height) >= 3840:
            warnings.append("4K source: frames are downscaled to at most 1024 px on the long edge.")
    if audio is None:
        warnings.append(
            "No audio stream: transcription will be empty and vision-only moments will be used."
        )
    if duration <= 0:
        warnings.append("Duration is unknown; the file may be truncated.")
    container_value = format_info.get("format_name")
    container = container_value if isinstance(container_value, str) else None

    return MediaMetadata(
        filename=filename,
        size_bytes=size_bytes,
        duration=round(duration, 3),
        width=video.width if video else None,
        height=video.height if video else None,
        fps=round(fps, 3) if fps else None,
        vfr=vfr,
        rotation=rotation,
        has_video=video is not None,
        has_audio=audio is not None,
        video_codec=video.codec_name if video else None,
        audio_codec=audio.codec_name if audio else None,
        container=container,
        bit_rate=_int(format_info.get("bit_rate")),
        sample_rate=audio.sample_rate if audio else None,
        channels=audio.channels if audio else None,
        tags=tags,
        streams=streams,
        warnings=warnings,
    )


def probe_media(path: Path) -> MediaMetadata:
    """Probe a media file and return normalised metadata."""
    resolved = Path(path)
    if not resolved.is_file():
        raise ProbeError(f"Media file not found: {resolved}")
    payload = probe_json(resolved)
    return parse_probe(
        payload,
        filename=resolved.name,
        size_bytes=resolved.stat().st_size,
    )
