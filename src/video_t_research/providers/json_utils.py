# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Tolerant JSON parsing for model output.

Models sometimes wrap JSON in prose or code fences, use trailing commas, or
emit single quotes. This module repairs only syntax; it never executes model
output and never trusts its contents.
"""

from __future__ import annotations

import json
import re
from typing import Any

from video_t_research.errors import ProviderError

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def _balanced_object(text: str) -> str | None:
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None


def _repair_syntax(text: str) -> str:
    repaired = re.sub(r",\s*([}\]])", r"\1", text)
    repaired = repaired.replace("\u201c", '"').replace("\u201d", '"')
    repaired = repaired.replace("\u2018", "'").replace("\u2019", "'")
    # Remove trailing commas again after quote normalisation.
    return re.sub(r",\s*([}\]])", r"\1", repaired)


def parse_json_object(text: str) -> dict[str, Any]:
    """Parse a JSON object from possibly noisy model output."""
    candidates: list[str] = []
    stripped = text.strip()
    if stripped:
        candidates.append(stripped)
    candidates.extend(match.group(1).strip() for match in _FENCE.finditer(text))
    balanced = _balanced_object(text)
    if balanced:
        candidates.append(balanced)

    seen: set[str] = set()
    for candidate in candidates:
        if not candidate or candidate in seen:
            continue
        seen.add(candidate)
        for attempt in (candidate, _repair_syntax(candidate)):
            try:
                value = json.loads(attempt)
            except json.JSONDecodeError:
                continue
            if isinstance(value, dict):
                return value
    raise ProviderError(
        "The model did not return a JSON object.",
        hint="Retry the request, or choose a model with structured-output support.",
    )
