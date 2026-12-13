#!/usr/bin/env python
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""A two-minute, real-model smoke test with a pass/fail checklist.

This is the check a user runs after installing Ollama and the profile models. It
uses the real provider stack, not fakes, and answers one question:

    Can this machine finish a report from a speech video?

Usage:
    uv run python scripts/smoke_real.py
    uv run python scripts/smoke_real.py --profile lite --skip-pipeline

Exit code 0 means every required check passed. Any ``FAIL`` returns 1. The
pipeline is not skipped by default; ``--skip-pipeline`` only checks tools and
models. Nothing here contacts a non-loopback host unless the user already
configured a cloud provider and disabled offline mode.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from video_t_research import __version__
from video_t_research.doctor import run_doctor
from video_t_research.errors import VideoTResearchError
from video_t_research.models import ResearchDoc, VideoScript
from video_t_research.pipeline.orchestrator import create_job_for_file, run_job
from video_t_research.settings import Profile, load_settings
from video_t_research.store.jobs import JobStore
from video_t_research.utils.paths import read_json

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MEDIA = ROOT / "samples" / "sample.mp4"
SPEECH_MEDIA = ROOT / "eval" / "videos" / "synthetic-talk.mp4"
OK_STATUS = "PASS"
FAIL = "FAIL"
WARN = "WARN"


class Checklist:
    """Collect pass/fail lines and exit status."""

    def __init__(self) -> None:
        self.failed = False

    def record(self, status: str, label: str, detail: str = "") -> None:
        if status == FAIL:
            self.failed = True
        suffix = f"  {detail}" if detail else ""
        print(f"[{status}] {label}{suffix}", flush=True)

    def ok(self, label: str, detail: str = "") -> None:
        self.record(OK_STATUS, label, detail)

    def fail(self, label: str, detail: str = "") -> None:
        self.record(FAIL, label, detail)

    def warn(self, label: str, detail: str = "") -> None:
        self.record(WARN, label, detail)


def _check_doctor(checklist: Checklist, profile: Profile) -> None:
    settings = load_settings()
    report = run_doctor(settings, profile=profile)
    print(
        f"\nVideo-T-Research {__version__} | offline={report.offline} | "
        f"profile={report.active_profile}",
        flush=True,
    )
    for check in report.checks:
        if check.status == "fail":
            checklist.fail(check.name, check.detail)
        elif check.status == "warn":
            checklist.warn(check.name, check.detail)
        else:
            checklist.ok(check.name, check.detail)
    if report.pull_commands:
        print("\nMissing local models. Run these, then re-run this script:", flush=True)
        for command in report.pull_commands:
            print(f"  {command}", flush=True)


def _check_pipeline(checklist: Checklist, profile: Profile, media: Path) -> None:
    if not media.is_file():
        checklist.fail("sample media", f"missing {media}")
        return
    settings = load_settings()
    settings.ensure_directories()
    store = JobStore(settings.catalog_path)
    started = time.monotonic()
    try:
        job = create_job_for_file(settings, media, profile=profile.value, store=store)
        result = run_job(job.job_id, settings, store=store)
    except VideoTResearchError as exc:
        checklist.fail("pipeline completed", f"{exc.message} {exc.hint}".strip())
        return
    except Exception as exc:  # pragma: no cover - real-model failure path
        checklist.fail("pipeline completed", f"{type(exc).__name__}: {exc}")
        return
    elapsed = time.monotonic() - started

    if result.status != "done":
        checklist.fail("job status", f"{result.status}: {result.error_hint or 'no hint'}")
        return
    checklist.ok("pipeline completed", f"{elapsed:.1f}s, job {result.job_id}")

    job_dir = settings.jobs_dir / result.job_id
    report_path = job_dir / "report.json"
    script_path = job_dir / "script.json"
    if not report_path.is_file() or not script_path.is_file():
        checklist.fail("report artifacts", "report.json or script.json missing")
        return
    try:
        report = ResearchDoc.model_validate(read_json(report_path))
        script = VideoScript.model_validate(read_json(script_path))
    except (OSError, ValueError) as exc:
        checklist.fail("report parses", str(exc))
        return
    checklist.ok("report parses", f"{len(report.chapters)} chapters")
    checklist.ok("script parses", f"{len(script.moments)} moments")

    transcript_path = job_dir / "transcript.json"
    if transcript_path.is_file():
        transcript = read_json(transcript_path)
        segments = transcript.get("segments") or []
        if segments:
            checklist.ok("speech transcript", f"{len(segments)} segment(s)")
        else:
            checklist.warn(
                "speech transcript",
                "no speech detected; pass --media with spoken audio",
            )

    moments = script.moment_map()
    references: list[str] = []
    for claim in report.claims:
        references.extend(claim.moment_ids)
    for chapter in report.chapters:
        references.extend(quote.moment_id for quote in chapter.quotes)
    for stat in report.numbers_and_stats:
        if stat.moment_id:
            references.append(stat.moment_id)
    for item in (*report.action_items, *report.open_questions, *report.faq):
        references.extend(item.moment_ids)
    for entity in report.entities:
        references.extend(entity.moment_ids)
    dangling = [reference for reference in references if reference not in moments]
    if dangling:
        checklist.fail("citations resolve", f"{len(dangling)} dangling reference(s)")
    else:
        checklist.ok("citations resolve", f"{len(references)} checked")

    if not report.tldr.strip():
        checklist.fail("report has content", "empty TL;DR")
    elif not script.moments:
        checklist.fail("script has content", "no moments")
    else:
        checklist.ok("report has content", report.title[:80])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile",
        choices=[profile.value for profile in Profile],
        default="auto",
        help="profile to check (default: auto)",
    )
    default_media = SPEECH_MEDIA if SPEECH_MEDIA.is_file() else DEFAULT_MEDIA
    parser.add_argument(
        "--media",
        type=Path,
        default=default_media,
        help=f"media file for the real pipeline run (default: {default_media.relative_to(ROOT)})",
    )
    parser.add_argument(
        "--skip-pipeline",
        action="store_true",
        help="only check tools and installed models",
    )
    args = parser.parse_args(argv)

    profile = Profile(args.profile)
    checklist = Checklist()
    started = time.monotonic()
    print("Real-model smoke checklist. This uses your configured providers.", flush=True)
    _check_doctor(checklist, profile)
    if not args.skip_pipeline and not checklist.failed:
        _check_pipeline(checklist, profile, Path(args.media).expanduser())

    elapsed = time.monotonic() - started
    print(f"\nResult: {'FAIL' if checklist.failed else 'PASS'} ({elapsed:.1f}s)", flush=True)
    if checklist.failed:
        print(
            "Fix the [FAIL] lines above, then re-run. See docs/MODELS.md for "
            "profile/model guidance.",
            file=sys.stderr,
        )
        return 1
    print("Real providers produced a cited report. You are ready to use the app.", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
