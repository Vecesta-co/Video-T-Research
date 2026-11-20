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


def test_dockerfile_serves_the_bundled_ui_as_a_non_root_user() -> None:
    root = Path(__file__).resolve().parents[2]
    dockerfile = (root / "Dockerfile").read_text(encoding="utf-8")

    assert "COPY --from=web /web/dist ./src/video_t_research/webdist" in dockerfile
    assert "USER app" in dockerfile
    assert 'ENTRYPOINT ["vtr"]' in dockerfile
    assert 'CMD ["serve", "--no-open"]' in dockerfile
    # Exec form avoids a shell wrapper in the health probe.
    assert 'CMD ["python", "-c", "import urllib.request;' in dockerfile


def test_docker_context_excludes_local_state() -> None:
    root = Path(__file__).resolve().parents[2]
    entries = {
        line.strip()
        for line in (root / ".dockerignore").read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.lstrip().startswith(("#", "!"))
    }

    for expected in (".venv", "data", "runs", "dist", "samples", "web/node_modules", "web/dist"):
        assert expected in entries
