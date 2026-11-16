# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Tests for package metadata."""

import tomllib
from pathlib import Path

from video_t_research import __version__


def test_version_is_expected_scaffold_version() -> None:
    assert __version__ == "0.1.0"


def test_console_scripts_include_lowercase_package_name() -> None:
    """Linux is case-sensitive, so `video-t-research serve` needs its own alias."""
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    scripts = data["project"]["scripts"]
    assert scripts["video-t-research"] == "video_t_research.cli.main:main"
    assert scripts["vtr"] == "video_t_research.cli.main:main"
