# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Tests for the scaffold CLI and its version contract."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from video_t_research import __version__
from video_t_research.cli.main import main


def test_version_flag_prints_name_and_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc_info:
        main(["--version"])

    assert exc_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"Video-T-Research {__version__}"


def test_no_arguments_prints_help(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    assert "Video-T-Research" in capsys.readouterr().out


def test_module_entry_point_prints_version() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "video_t_research", "--version"],
        capture_output=True,
        check=False,
        text=True,
    )

    assert result.returncode == 0
    assert result.stdout.strip() == f"Video-T-Research {__version__}"


def test_uploads_prune_removes_stale_sessions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import json
    import os
    import time

    from video_t_research.pipeline.upload import UploadSession

    sessions = tmp_path / "uploads" / "sessions"
    stale = UploadSession.create(sessions, "old.mp4")
    fresh = UploadSession.create(sessions, "new.mp4")
    old = time.time() - 48 * 3600
    os.utime(stale.staging_dir, (old, old))
    for path in stale.staging_dir.iterdir():
        os.utime(path, (old, old))

    code = main(
        [
            "--data-dir",
            str(tmp_path),
            "uploads",
            "prune",
            "--older-than-hours",
            "24",
            "--json",
        ]
    )

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["removed"] == [stale.upload_id]
    assert payload["freed_bytes"] > 0
    assert not stale.staging_dir.exists()
    assert fresh.staging_dir.exists()


def test_uploads_without_prune_explains_the_command(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--data-dir", str(tmp_path), "uploads"]) == 0
    assert "uploads prune" in capsys.readouterr().out
