# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Command-line interface for Video-T-Research.

The CLI is the headless surface of the same pipeline the web app uses: it can
ingest a file, run or resume every stage, print a research report, and answer a
grounded question with validated timestamp citations. Progress is read from the
same event journal that feeds the SSE endpoint.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import webbrowser
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from video_t_research import __version__
from video_t_research.doctor import pull_profile_models, report_json, run_doctor
from video_t_research.errors import JobError, VideoTResearchError
from video_t_research.export import (
    CORE_FORMATS,
    FORMATS,
    export_research,
    slugify,
)
from video_t_research.hardware import resolve_profile
from video_t_research.logging import configure_logging
from video_t_research.models import ResearchDoc, VideoScript
from video_t_research.pipeline.orchestrator import (
    create_job_for_file,
    create_job_for_url,
    run_job,
)
from video_t_research.pipeline.upload import prune_uploads
from video_t_research.pipeline.url import MEDIA_SUFFIXES
from video_t_research.providers.registry import (
    build_embeddings,
    build_llm,
    close_provider,
)
from video_t_research.qa import QAService
from video_t_research.settings import (
    AppSettings,
    Profile,
    load_settings,
)
from video_t_research.store.jobs import STAGES, JobRecord, JobStore
from video_t_research.utils.paths import read_json
from video_t_research.utils.timecode import format_timestamp

PROGRAM_NAME = "Video-T-Research"


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser."""
    parser = argparse.ArgumentParser(
        prog=PROGRAM_NAME,
        description="Local-first, evidence-first research workspace for video.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
        help="show the version and exit",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="override the data directory (default: ./data or VTR_DATA_DIR)",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="override the user config file path",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        help="logging level for local diagnostics (default: INFO)",
    )
    subparsers = parser.add_subparsers(dest="command", metavar="command")

    doctor = subparsers.add_parser("doctor", help="check media tools, hardware, and local models")
    doctor.add_argument("--json", action="store_true", help="print machine-readable JSON")
    doctor.add_argument(
        "--profile",
        choices=[profile.value for profile in Profile],
        default=None,
        help="check against a specific hardware profile",
    )

    models = subparsers.add_parser("models", help="inspect or install local models")
    models_sub = models.add_subparsers(dest="models_command", metavar="action")
    models_pull = models_sub.add_parser("pull", help="pull the recommended Ollama models")
    models_pull.add_argument(
        "--profile",
        choices=[profile.value for profile in Profile],
        default=None,
        help="pull models for a specific profile (default: configured profile)",
    )

    ingest = subparsers.add_parser(
        "ingest",
        help="import a video and extract metadata, audio, and frames",
    )
    ingest.add_argument("source", type=Path, help="path to a local video file")
    ingest.add_argument(
        "--profile",
        choices=[profile.value for profile in Profile],
        default="auto",
        help="hardware profile to use (default: auto)",
    )
    ingest.add_argument("--json", action="store_true", help="print machine-readable JSON")

    run = subparsers.add_parser(
        "run",
        help="run or resume the full pipeline for a file or job",
    )
    run.add_argument(
        "target",
        help="video file, folder of videos, public http(s) URL, or existing job ID",
    )
    run.add_argument(
        "--until",
        choices=STAGES,
        default=None,
        help="pause after this stage (resume later with the same job ID)",
    )
    run.add_argument(
        "--profile",
        choices=[profile.value for profile in Profile],
        default="auto",
        help="hardware profile for a newly created job (default: auto)",
    )
    run.add_argument(
        "--out",
        type=Path,
        default=None,
        help="export every completed job into this directory",
    )
    run.add_argument("--json", action="store_true", help="print machine-readable JSON")

    export = subparsers.add_parser(
        "export",
        help="export a finished report as Markdown, HTML, JSON, Obsidian, SRT, VTT, or PDF",
    )
    export.add_argument("job_id", help="job ID to export")
    export.add_argument(
        "--format",
        dest="export_format",
        choices=[*FORMATS, "all"],
        default="all",
        help="output format (default: all, which writes Markdown, HTML, JSON, Obsidian, SRT, VTT)",
    )
    export.add_argument(
        "--out",
        type=Path,
        default=None,
        help="output directory (default: exports/<job_id>)",
    )
    export.add_argument("--json", action="store_true", help="print machine-readable JSON")

    jobs = subparsers.add_parser("jobs", help="inspect jobs")
    jobs_sub = jobs.add_subparsers(dest="jobs_command", metavar="action")
    jobs_list = jobs_sub.add_parser("list", help="list recent jobs")
    jobs_list.add_argument("--limit", type=int, default=20, help="maximum rows (default: 20)")
    jobs_list.add_argument(
        "--status",
        choices=["queued", "running", "paused", "cancelling", "cancelled", "failed", "done"],
        default=None,
        help="filter by job status",
    )
    jobs_list.add_argument("--json", action="store_true", help="print machine-readable JSON")

    uploads = subparsers.add_parser("uploads", help="inspect or clean resumable uploads")
    uploads_sub = uploads.add_subparsers(dest="uploads_command", metavar="action")
    uploads_prune = uploads_sub.add_parser("prune", help="delete abandoned upload staging folders")
    uploads_prune.add_argument(
        "--older-than-hours",
        type=float,
        default=24.0,
        help="only delete sessions untouched for this many hours (default: 24)",
    )
    uploads_prune.add_argument("--json", action="store_true", help="print machine-readable JSON")

    ask = subparsers.add_parser("ask", help="ask a grounded question about a job")
    ask.add_argument("job_id", help="job ID to search")
    ask.add_argument("question", nargs="+", help="question text")
    ask.add_argument("--workspace", default="", help="workspace ID for conversation memory")
    ask.add_argument("--stream", action="store_true", help="stream the answer as it is written")
    ask.add_argument("--json", action="store_true", help="print machine-readable JSON")

    list_command = subparsers.add_parser("list", help="list recent jobs")
    list_command.add_argument("--limit", type=int, default=20, help="maximum rows (default: 20)")
    list_command.add_argument(
        "--status",
        choices=["queued", "running", "paused", "cancelling", "cancelled", "failed", "done"],
        default=None,
        help="filter by job status",
    )
    list_command.add_argument("--json", action="store_true", help="print machine-readable JSON")

    show = subparsers.add_parser("show", help="show one job and its artifacts")
    show.add_argument("job_id", help="job ID to show")
    show.add_argument("--json", action="store_true", help="print machine-readable JSON")

    cancel = subparsers.add_parser("cancel", help="cancel a queued or running job")
    cancel.add_argument("job_id", help="job ID to cancel")

    serve = subparsers.add_parser("serve", help="serve the local web app and open a browser")
    serve.add_argument("--host", default=None, help="bind address (default: 127.0.0.1)")
    serve.add_argument("--port", type=int, default=None, help="port (default: 8765)")
    serve.add_argument("--no-open", action="store_true", help="do not open a browser")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CLI and return a process exit code."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 0

    configure_logging(args.log_level)
    try:
        settings = _load_cli_settings(args)
        return _dispatch(args, settings)
    except VideoTResearchError as exc:
        print(f"Error: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"Hint: {exc.hint}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130


def _load_cli_settings(args: argparse.Namespace) -> AppSettings:
    settings = load_settings(args.config)
    if args.data_dir is not None:
        settings = settings.model_copy(update={"data_dir": Path(args.data_dir).expanduser()})
    settings.ensure_directories()
    return settings


def _dispatch(args: argparse.Namespace, settings: AppSettings) -> int:
    if args.command == "doctor":
        profile = Profile(args.profile) if args.profile else None
        report = run_doctor(settings, profile=profile)
        print(report_json(report) if args.json else report.format_text())
        return 0 if not report.failures else 1

    if args.command == "models":
        if args.models_command != "pull":
            print("Use `models pull` to install the recommended local models.")
            return 0
        profile = Profile(args.profile) if args.profile else None
        pulled = pull_profile_models(settings, profile=profile)
        print(f"Pulled {len(pulled)} model(s).")
        return 0

    if args.command == "ingest":
        return _command_ingest(args, settings)

    if args.command == "run":
        return _command_run(args, settings)

    if args.command == "ask":
        return _command_ask(args, settings)

    if args.command == "export":
        return _command_export(args, settings)

    if args.command == "jobs":
        if args.jobs_command != "list":
            print("Use `jobs list` to inspect recent jobs.")
            return 0
        return _command_list(args, settings)

    if args.command == "uploads":
        if args.uploads_command != "prune":
            print("Use `uploads prune` to delete abandoned upload sessions.")
            return 0
        return _command_uploads_prune(args, settings)

    if args.command == "list":
        return _command_list(args, settings)

    if args.command == "show":
        return _command_show(args, settings)

    if args.command == "cancel":
        store = JobStore(settings.catalog_path)
        active = store.request_cancel(args.job_id)
        print("Cancellation requested." if active else "Job is already finished.")
        return 0

    if args.command == "serve":
        return _command_serve(args, settings)

    raise JobError(f"Unknown command {args.command!r}.")


def _command_uploads_prune(args: argparse.Namespace, settings: AppSettings) -> int:
    root = settings.data_dir / "uploads" / "sessions"

    def total_bytes() -> int:
        if not root.is_dir():
            return 0
        size = 0
        for path in root.rglob("*"):
            try:
                if path.is_file():
                    size += path.stat().st_size
            except OSError:
                continue
        return size

    before = total_bytes()
    removed = prune_uploads(root, older_than_s=float(args.older_than_hours) * 3600.0)
    freed = max(0, before - total_bytes())
    if args.json:
        print(
            json.dumps(
                {"removed": [path.name for path in removed], "freed_bytes": freed},
                indent=2,
            )
        )
    elif removed:
        print(f"Removed {len(removed)} upload session(s), freeing {freed} bytes.")
        for path in removed:
            print(f"  - {path.name}")
    else:
        print("No abandoned upload sessions to remove.")
    return 0


def _command_ingest(args: argparse.Namespace, settings: AppSettings) -> int:
    store = JobStore(settings.catalog_path)
    job = create_job_for_file(
        settings,
        Path(args.source),
        profile=args.profile,
        store=store,
    )
    print(f"Job {job.job_id} queued for {job.source_name}")
    result = _run_with_progress(settings, store, job.job_id, until="frames")
    if args.json:
        print(json.dumps(result.to_dict(), indent=2))
    else:
        _print_job_summary(result)
        job_dir = settings.jobs_dir / result.job_id
        print(f"Artifacts: {job_dir}")
    return 0 if result.status in {"paused", "done"} else 1


def _command_run(args: argparse.Namespace, settings: AppSettings) -> int:
    store = JobStore(settings.catalog_path)
    target_text = str(args.target)
    target = Path(target_text).expanduser()
    out_dir = Path(args.out).expanduser() if args.out is not None else None

    if target.is_dir():
        return _run_folder(args, settings, store, target, out_dir)

    if _is_url(target_text):
        job = create_job_for_url(
            settings,
            target_text,
            profile=args.profile,
            store=store,
        )
        print(f"Job {job.job_id} queued for {job.source_name}")
    elif target.is_file():
        job = create_job_for_file(
            settings,
            target,
            profile=args.profile,
            store=store,
        )
        print(f"Job {job.job_id} queued for {job.source_name}")
    else:
        job = store.require_job(target_text)

    result = _run_with_progress(settings, store, job.job_id, until=args.until)
    exported: list[str] = []
    if out_dir is not None and result.status == "done":
        exported = _export_job_to(settings, result, out_dir, "all")
    if args.json:
        payload = {**result.to_dict(), "exports": exported}
        print(json.dumps(payload, indent=2))
        return 0 if result.status in {"done", "paused"} else 1
    _print_job_summary(result)
    report_path = settings.jobs_dir / result.job_id / "report.json"
    if report_path.is_file():
        print(f"Report: {report_path}")
    for path in exported:
        print(f"Export: {path}")
    return 0 if result.status in {"done", "paused"} else 1


def _run_folder(
    args: argparse.Namespace,
    settings: AppSettings,
    store: JobStore,
    folder: Path,
    out_dir: Path | None,
) -> int:
    """Process every video in a folder, continuing after individual failures."""
    videos = sorted(
        path
        for path in folder.rglob("*")
        if path.is_file() and path.suffix.lower() in MEDIA_SUFFIXES
    )
    if not videos:
        raise JobError(
            f"No supported video files found in {folder}.",
            hint=f"Supported extensions: {', '.join(sorted(MEDIA_SUFFIXES))}",
        )
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
    failures: list[tuple[Path, str]] = []
    completed: list[str] = []
    for index, video in enumerate(videos, start=1):
        print(f"[{index}/{len(videos)}] {video}", file=sys.stderr)
        try:
            job = create_job_for_file(settings, video, profile=args.profile, store=store)
            result = _run_with_progress(settings, store, job.job_id, until=args.until)
            if result.status not in {"done", "paused"}:
                failures.append((video, result.error or f"job ended as {result.status}"))
                continue
            completed.append(result.job_id)
            if out_dir is not None and result.status == "done":
                destination = out_dir / slugify(video.stem, fallback=video.stem)
                _export_job_to(settings, result, destination, "all")
        except VideoTResearchError as exc:
            failures.append((video, exc.message))
        except Exception as exc:  # keep processing the rest of the folder
            failures.append((video, f"{type(exc).__name__}: {exc}"))
    print(f"Processed {len(completed)} of {len(videos)} video(s).")
    if failures:
        print(f"{len(failures)} video(s) failed:", file=sys.stderr)
        for video, reason in failures:
            print(f"  {video.name}: {reason}", file=sys.stderr)
        return 1
    return 0


def _is_url(value: str) -> bool:
    return urlsplit(value).scheme.lower() in {"http", "https"}


def _export_job_to(
    settings: AppSettings,
    job: JobRecord,
    destination: Path,
    export_format: str,
) -> list[str]:
    """Load a finished job's models and write one or more export formats."""
    report, script, video_path = _load_job_artifacts(settings, job)
    written: list[str] = []
    formats = CORE_FORMATS if export_format == "all" else (export_format,)
    for fmt in formats:
        result = export_research(
            report,
            script,
            fmt,
            destination,
            job_dir=settings.jobs_dir / job.job_id,
            video_path=video_path,
        )
        written.extend(str(path) for path in result.files if path.is_file())
    return written


def _load_job_artifacts(
    settings: AppSettings, job: JobRecord
) -> tuple[ResearchDoc, VideoScript, Path | None]:
    job_dir = settings.jobs_dir / job.job_id
    report_path = job_dir / "report.json"
    script_path = job_dir / "script.json"
    if not report_path.is_file() or not script_path.is_file():
        raise JobError(
            f"Job {job.job_id} does not have both report.json and script.json yet.",
            hint="Run the pipeline to completion first: Video-T-Research run <job>",
        )
    try:
        report = ResearchDoc.model_validate(read_json(report_path))
        script = VideoScript.model_validate(read_json(script_path))
    except (OSError, ValueError) as exc:
        raise JobError(f"Could not read the job artifacts: {exc}") from exc
    video_path: Path | None = None
    if job.source_path and Path(job.source_path).is_file():
        video_path = Path(job.source_path)
    else:
        candidates = sorted(job_dir.glob("source.*"))
        video_path = candidates[0] if candidates else None
    return report, script, video_path


def _command_export(args: argparse.Namespace, settings: AppSettings) -> int:
    store = JobStore(settings.catalog_path)
    job = store.require_job(args.job_id)
    destination = (
        Path(args.out).expanduser() if args.out is not None else Path.cwd() / "exports" / job.job_id
    )
    written = _export_job_to(settings, job, destination, args.export_format)
    if args.json:
        print(json.dumps({"job_id": job.job_id, "files": written}, indent=2))
    else:
        print(f"Exported {job.job_id} to {destination}")
        for path in written:
            print(f"  {path}")
    return 0


def _run_with_progress(
    settings: AppSettings,
    store: JobStore,
    job_id: str,
    *,
    until: str | None,
) -> JobRecord:
    """Run a job while streaming the journal to the console."""
    done = threading.Event()
    failure: list[BaseException] = []

    def _work() -> None:
        try:
            run_job(job_id, settings, store=store, until=until)
        except BaseException as exc:  # pragma: no cover - defensive thread guard
            failure.append(exc)
        finally:
            done.set()

    worker = threading.Thread(target=_work, name=f"vtr-job-{job_id}", daemon=True)
    last_event = store.latest_event_id(job_id)
    worker.start()
    try:
        while not done.is_set():
            last_event = _print_new_events(store, job_id, last_event)
            done.wait(0.15)
    except KeyboardInterrupt:
        store.request_cancel(job_id)
        print("Cancellation requested; waiting for the current step to stop...", file=sys.stderr)
        worker.join(timeout=60.0)
        raise
    last_event = _print_new_events(store, job_id, last_event)
    if failure:
        raise failure[0]
    return store.require_job(job_id)


def _print_new_events(store: JobStore, job_id: str, after: int) -> int:
    try:
        events = store.events_after(job_id, after)
    except VideoTResearchError:
        return after
    for event in events:
        after = max(after, int(event["id"]))
        message = str(event["message"] or "").strip()
        if not message:
            continue
        fraction = float(event["fraction"] or 0.0)
        print(f"[{fraction * 100:5.1f}%] {event['stage']:<10} {message}", file=sys.stderr)
    return after


def _print_job_summary(job: JobRecord) -> None:
    print(f"Job: {job.job_id}")
    print(f"Status: {job.status} (stage {job.stage}, {job.progress * 100:.1f}%)")
    if job.error:
        print(f"Error: {job.error}")
    if job.error_hint:
        print(f"Hint: {job.error_hint}")
    for warning in job.warnings:
        print(f"Warning: {warning}")


def _command_ask(args: argparse.Namespace, settings: AppSettings) -> int:
    question = " ".join(args.question).strip()
    store = JobStore(settings.catalog_path)
    job = store.require_job(args.job_id)
    if not (settings.jobs_dir / job.job_id / "script.json").is_file():
        raise JobError(
            f"Job {job.job_id} has no Script yet.",
            hint="Run the pipeline first: Video-T-Research run <file>",
        )
    spec = resolve_profile(job.profile or settings.profile.value).spec
    llm = _try_build_llm(settings, spec)
    embeddings = _try_build_embeddings(settings, spec)
    service = QAService(settings)
    try:
        if args.stream:
            answer = None
            for event in service.stream_answer(
                question,
                job_id=job.job_id,
                workspace_id=args.workspace,
                llm=llm,
                embeddings=embeddings,
            ):
                if event.get("type") == "token":
                    print(str(event.get("text", "")), end="", flush=True)
                elif event.get("type") == "done":
                    answer = event.get("answer")
            print()
            if args.json and answer is not None:
                print(json.dumps(answer, indent=2))
            return 0
        answer = service.answer(
            question,
            job_id=job.job_id,
            workspace_id=args.workspace,
            llm=llm,
            embeddings=embeddings,
        )
    finally:
        if llm is not None:
            close_provider(llm)
        if embeddings is not None:
            close_provider(embeddings)

    if args.json:
        print(json.dumps(answer.model_dump(mode="json"), indent=2))
        return 0
    print(answer.answer)
    if answer.citations:
        print("\nSources")
        for citation in answer.citations:
            stamp = format_timestamp(citation.t_start)
            print(f"  [{stamp}] {citation.text}")
            for frame in citation.frames:
                print(f"           frame: {frame}")
    return 0


def _try_build_llm(settings: AppSettings, spec: Any) -> Any:
    try:
        return build_llm(settings, spec)
    except VideoTResearchError:
        return None


def _try_build_embeddings(settings: AppSettings, spec: Any) -> Any:
    try:
        return build_embeddings(settings, spec)
    except VideoTResearchError:
        return None


def _command_list(args: argparse.Namespace, settings: AppSettings) -> int:
    jobs = JobStore(settings.catalog_path).list_jobs(limit=args.limit, status=args.status)
    if args.json:
        print(json.dumps([job.to_dict() for job in jobs], indent=2))
        return 0
    if not jobs:
        print("No jobs yet. Add a video with `Video-T-Research ingest <file>`.")
        return 0
    print(f"{'JOB':<20} {'STATUS':<10} {'STAGE':<10} {'PROGRESS':>8}  SOURCE")
    for job in jobs:
        progress = f"{job.progress * 100:.0f}%"
        print(f"{job.job_id:<20} {job.status:<10} {job.stage:<10} {progress:>8}  {job.source_name}")
    return 0


def _command_show(args: argparse.Namespace, settings: AppSettings) -> int:
    store = JobStore(settings.catalog_path)
    job = store.require_job(args.job_id)
    job_dir = settings.jobs_dir / job.job_id
    artifacts = (
        sorted(
            path.relative_to(job_dir).as_posix() for path in job_dir.rglob("*") if path.is_file()
        )
        if job_dir.is_dir()
        else []
    )
    payload = {**job.to_dict(), "artifacts": artifacts}
    if args.json:
        print(json.dumps(payload, indent=2))
        return 0
    _print_job_summary(job)
    if job.source_path:
        print(f"Source: {job.source_path}")
    print(f"Artifacts: {job_dir}")
    for artifact in artifacts:
        print(f"  {artifact}")
    return 0


def _command_serve(args: argparse.Namespace, settings: AppSettings) -> int:
    import uvicorn

    from video_t_research.server.app import create_app

    host = args.host or settings.host
    port = args.port or settings.port
    app = create_app(settings)
    url = f"http://{host}:{port}"
    print(f"Serving Video-T-Research at {url} (press Ctrl+C to stop)")
    if not args.no_open:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=host, port=port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
