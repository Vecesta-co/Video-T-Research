# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""CLI coverage for export, jobs list, URL detection, and folder runs."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from video_t_research import cli
from video_t_research.cli.main import main
from video_t_research.models import Chapter, Claim, Moment, ResearchDoc, VideoScript
from video_t_research.store.jobs import JobStore


def _write_artifacts(job_dir: Path) -> None:
    job_dir.mkdir(parents=True, exist_ok=True)
    (job_dir / "source.mp4").write_bytes(b"video")
    script = VideoScript(
        source_name="clip.mp4",
        duration=10.0,
        moments=[Moment(moment_id="m_000001", t_start=0.0, t_end=10.0, transcript="Hello.")],
    )
    report = ResearchDoc(
        title="Clip",
        tldr="A short clip.",
        executive_summary="The speaker says hello.",
        chapters=[Chapter(title="Intro", t_start=0.0, t_end=10.0, summary="Hello.")],
        claims=[Claim(text="The speaker says hello.", moment_ids=["m_000001"])],
    )
    (job_dir / "script.json").write_text(script.model_dump_json(indent=2), encoding="utf-8")
    (job_dir / "report.json").write_text(report.model_dump_json(indent=2), encoding="utf-8")


def test_export_command_writes_all_formats(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = tmp_path / "data"
    store = JobStore(data_dir / "catalog.db")
    job = store.create_job("clip.mp4", source_path=str(tmp_path / "clip.mp4"))
    _write_artifacts(data_dir / "jobs" / job.job_id)
    out = tmp_path / "exported"

    code = main(["--data-dir", str(data_dir), "export", job.job_id, "--out", str(out)])

    assert code == 0
    assert (out / "report.md").is_file()
    assert (out / "report.html").is_file()
    assert (out / "report.json").is_file()
    assert (out / "index.md").is_file()
    assert (out / "transcript.srt").is_file()
    assert (out / "transcript.vtt").is_file()
    assert "Exported" in capsys.readouterr().out


def test_export_command_json_output(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data_dir = tmp_path / "data"
    store = JobStore(data_dir / "catalog.db")
    job = store.create_job("clip.mp4")
    _write_artifacts(data_dir / "jobs" / job.job_id)

    code = main(
        [
            "--data-dir",
            str(data_dir),
            "export",
            job.job_id,
            "--format",
            "json",
            "--out",
            str(tmp_path / "out"),
            "--json",
        ]
    )

    assert code == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["job_id"] == job.job_id
    assert payload["files"]


def test_export_requires_finished_artifacts(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    store = JobStore(data_dir / "catalog.db")
    job = store.create_job("missing.mp4")
    code = main(["--data-dir", str(data_dir), "export", job.job_id, "--out", str(tmp_path / "out")])
    assert code != 0


def test_jobs_list_alias(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data_dir = tmp_path / "data"
    store = JobStore(data_dir / "catalog.db")
    store.create_job("clip.mp4")
    code = main(["--data-dir", str(data_dir), "jobs", "list", "--json"])
    assert code == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows
    assert rows[0]["source_name"] == "clip.mp4"


def test_is_url() -> None:
    assert cli.main._is_url("https://example.com/video")
    assert cli.main._is_url("http://127.0.0.1:8000/a.mp4")
    assert not cli.main._is_url("samples/sample.mp4")
    assert not cli.main._is_url("C:\\video.mp4")


def test_folder_run_continues_after_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    data_dir = tmp_path / "data"
    folder = tmp_path / "videos"
    folder.mkdir()
    for name in ("a.mp4", "b.mp4", "c.mp4"):
        (folder / name).write_bytes(b"video")
    store = JobStore(data_dir / "catalog.db")
    settings = cli.main.load_settings()
    settings = settings.model_copy(update={"data_dir": data_dir})
    calls: list[str] = []

    def fake_create(settings_arg, source, *, profile="auto", store=None):  # type: ignore[no-untyped-def]
        calls.append(Path(source).name)
        return store.create_job(Path(source).name, source_path=str(source))

    class FakeResult:
        def __init__(self, status: str, error: str | None = None) -> None:
            self.status = status
            self.error = error
            self.job_id = "fake"

    def fake_run(settings_arg, job_store, job_id, *, until):  # type: ignore[no-untyped-def]
        if calls[-1] == "b.mp4":
            return FakeResult("failed", "boom")
        return FakeResult("done")

    monkeypatch.setattr(cli.main, "create_job_for_file", fake_create)
    monkeypatch.setattr(cli.main, "_run_with_progress", fake_run)
    monkeypatch.setattr(cli.main, "_export_job_to", lambda *args, **kwargs: [])

    args = cli.main.build_parser().parse_args(["run", str(folder)])
    code = cli.main._run_folder(args, settings, store, folder, None)

    assert code == 1
    assert calls == ["a.mp4", "b.mp4", "c.mp4"]
    assert "2 of 3" in capsys.readouterr().out
