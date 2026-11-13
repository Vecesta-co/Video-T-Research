# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Smoke test for the 2-hour synthetic soak harness.

The full run is opt-in because it takes two hours:

    uv run python scripts/soak.py

This test exercises the same workload for a fraction of a second to prove the
harness runs and the flat-memory assertion is wired correctly.
"""

from __future__ import annotations

import pytest
from scripts.soak import run_soak


def test_soak_harness_runs_and_reports_flat_memory() -> None:
    result = run_soak(0.3, max_growth_mb=32.0, warmup_iterations=3, progress_every=0)

    assert result.iterations > 0
    assert result.seconds > 0
    assert result.passed is True
    assert result.growth_mb <= result.max_growth_mb


def test_soak_rejects_non_positive_duration() -> None:
    with pytest.raises(ValueError, match="positive"):
        run_soak(0)
