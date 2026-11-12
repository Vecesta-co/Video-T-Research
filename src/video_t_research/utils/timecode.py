# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Timestamp formatting and parsing for citations and UI labels."""

from __future__ import annotations

import re

_TIMESTAMP = re.compile(r"^(?:(\d{1,2}):)?(\d{1,3}):(\d{2})(?:\.(\d{1,3}))?$")


def format_timestamp(seconds: float, *, force_hours: bool = False) -> str:
    """Format seconds as ``mm:ss`` (or ``h:mm:ss`` for long videos)."""
    clamped = max(0.0, float(seconds))
    total = int(clamped)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours or force_hours:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def format_citation(seconds: float) -> str:
    """Format a citation token, always with hour support when needed."""
    return f"[{format_timestamp(seconds)}]"


def parse_timestamp(value: str) -> float:
    """Parse ``mm:ss``, ``h:mm:ss``, or decimal seconds."""
    stripped = value.strip().strip("[]")
    try:
        return float(stripped)
    except ValueError:
        pass
    match = _TIMESTAMP.match(stripped)
    if not match:
        raise ValueError(f"Invalid timestamp: {value!r}")
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    fraction = float(f"0.{match.group(4)}") if match.group(4) else 0.0
    return hours * 3600 + minutes * 60 + seconds + fraction


def citation_time(seconds: float) -> int:
    """Whole-second timestamp used to match ``[mm:ss]`` citations."""
    return int(max(0.0, float(seconds)))


def mmss(seconds: float) -> str:
    """Alias used by compact UI labels."""
    return format_timestamp(seconds)
