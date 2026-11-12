# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Smoke test: every scaffold module must be importable."""

from __future__ import annotations

import importlib
import pkgutil

import pytest

import video_t_research


@pytest.mark.integration
def test_every_module_imports() -> None:
    modules = list(pkgutil.walk_packages(video_t_research.__path__, "video_t_research."))

    assert modules, "expected the package to contain modules"

    for module in modules:
        importlib.import_module(module.name)
