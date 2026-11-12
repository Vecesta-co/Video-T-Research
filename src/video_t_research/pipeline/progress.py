# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Progress events shared by CLI, pipeline stages, and the SSE API."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ProgressEvent:
    """One progress update for a pipeline stage."""

    stage: str
    fraction: float
    message: str = ""
    eta_seconds: float | None = None
    detail: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Serialise for SSE and SQLite."""
        return {
            "stage": self.stage,
            "fraction": round(max(0.0, min(1.0, self.fraction)), 4),
            "message": self.message,
            "eta_seconds": round(self.eta_seconds, 1) if self.eta_seconds is not None else None,
            "detail": self.detail,
        }


ProgressCallback = Callable[[ProgressEvent], None]


def emit(
    callback: ProgressCallback | None,
    stage: str,
    fraction: float,
    message: str = "",
    *,
    eta_seconds: float | None = None,
    detail: dict[str, Any] | None = None,
) -> None:
    """Send a progress event when a callback is configured."""
    if callback is None:
        return
    callback(
        ProgressEvent(
            stage=stage,
            fraction=fraction,
            message=message,
            eta_seconds=eta_seconds,
            detail=detail or {},
        )
    )


class ProgressTracker:
    """Turn item counts into smoothed progress and a simple ETA."""

    def __init__(
        self,
        stage: str,
        total: int,
        callback: ProgressCallback | None,
        *,
        start: float = 0.0,
        span: float = 1.0,
        label: str = "",
    ) -> None:
        self.stage = stage
        self.total = max(1, total)
        self.callback = callback
        self.start = start
        self.span = span
        self.label = label
        self.completed = 0
        self.started_at = time.monotonic()

    def advance(self, count: int = 1, message: str = "") -> None:
        """Record completed work and emit a fraction plus ETA."""
        self.completed = min(self.total, self.completed + count)
        fraction = self.start + self.span * (self.completed / self.total)
        elapsed = time.monotonic() - self.started_at
        eta = None
        if self.completed > 0 and elapsed > 0.2:
            eta = (elapsed / self.completed) * (self.total - self.completed)
        emit(
            self.callback,
            self.stage,
            fraction,
            message or self.label,
            eta_seconds=eta,
            detail={"completed": self.completed, "total": self.total},
        )
