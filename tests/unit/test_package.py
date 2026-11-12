# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Tests for package metadata."""

from video_t_research import __version__


def test_version_is_expected_scaffold_version() -> None:
    assert __version__ == "0.1.0"
