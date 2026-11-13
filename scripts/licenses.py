# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Generate the third-party dependency licence report.

The report is built from the installed environment, so it reflects exactly the
packages a release was tested with. Run it after ``uv sync --all-groups``:

    uv run python scripts/licenses.py
    uv run python scripts/licenses.py --output docs/THIRD_PARTY.md

Platform-specific extras can add packages (for example CUDA wheels on Linux),
which is why CI regenerates the report on Ubuntu and uploads it as an artifact.
"""

from __future__ import annotations

import argparse
import sys
from importlib.metadata import distributions
from pathlib import Path


def _licence(metadata: object) -> str:
    get = getattr(metadata, "get", None)
    expression = get("License-Expression") if callable(get) else None
    if expression:
        return str(expression)
    licence = get("License") if callable(get) else None
    if licence and str(licence).strip() and str(licence).strip().upper() != "UNKNOWN":
        return str(licence).strip().replace("\n", " ")[:120]
    classifiers = get_all("Classifier", metadata)
    for classifier in classifiers:
        if classifier.startswith("License ::"):
            return classifier.removeprefix("License ::").strip()
    return "See package metadata"


def get_all(key: str, metadata: object) -> list[str]:
    """Read every value for a metadata key."""
    get = getattr(metadata, "get_all", None)
    if callable(get):
        return [str(value) for value in (get(key) or [])]
    return []


def _project_url(metadata: object) -> str:
    get = getattr(metadata, "get", None)
    homepage = get("Home-page") if callable(get) else None
    if homepage:
        return str(homepage)
    for entry in get_all("Project-URL", metadata):
        if "," in entry:
            label, url = entry.split(",", 1)
            if label.strip().lower() in {"homepage", "repository", "source"}:
                return url.strip()
    return ""


def build_report() -> str:
    rows: list[tuple[str, str, str, str]] = []
    for dist in distributions():
        name = dist.metadata.get("Name") or dist.metadata.get("Summary") or "unknown"
        if name.lower().replace("_", "-") == "video-t-research":
            continue
        version = dist.version or ""
        rows.append((name, version, _licence(dist.metadata), _project_url(dist.metadata)))
    rows.sort(key=lambda row: row[0].lower())

    lines = [
        "# Third-party licences",
        "",
        "Video-T-Research is Apache-2.0. It depends on the packages below.",
        "This file is generated from the installed environment with",
        "`uv run python scripts/licenses.py`; regenerate it when dependencies change.",
        "",
        "| Package | Version | Licence | Project |",
        "| --- | --- | --- | --- |",
    ]
    for name, version, licence, url in rows:
        project = f"[link]({url})" if url else ""
        safe_licence = licence.replace("|", "\\|")
        lines.append(f"| {name} | {version} | {safe_licence} | {project} |")
    lines.append("")
    lines.append(
        "Optional extras (`stt`, `vectors`, `gpu`, `pdf`) are not installed by "
        "`uv sync --all-groups`; install an extra and regenerate this report to "
        "include its licences."
    )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/THIRD_PARTY.md"),
        help="report path, or - for stdout",
    )
    args = parser.parse_args(argv)

    report = build_report()
    if str(args.output) == "-":
        sys.stdout.write(report)
    else:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(report, encoding="utf-8")
        print(f"Wrote {args.output} ({report.count(chr(10))} lines)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
