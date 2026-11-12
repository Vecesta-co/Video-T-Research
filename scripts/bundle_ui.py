# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Copy the built React app into the Python package for wheel builds.

The Vite output is generated in ``web/dist`` and served at runtime from
``src/video_t_research/webdist``. Keeping the copy step in one place means the
Makefile target, CI, and release scripts all bundle exactly the same files.
"""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import sys
from collections.abc import Callable
from pathlib import Path
from types import TracebackType
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = REPO_ROOT / "web" / "dist"
DEFAULT_DESTINATION = REPO_ROOT / "src" / "video_t_research" / "webdist"


def _remove_error(
    function: Callable[[str], Any],
    path: str,
    _error: tuple[type[BaseException], BaseException, TracebackType | None],
) -> None:
    """Retry a failed delete after clearing Windows read-only attributes."""
    try:
        os.chmod(path, stat.S_IWRITE)
        function(path)
    except OSError as exc:
        raise PermissionError(f"Could not replace {path}: {exc}") from exc


def _replace_tree(source: Path, destination: Path) -> None:
    """Delete the old bundle without tripping over OneDrive/Windows attributes."""
    if destination.is_dir():
        shutil.rmtree(destination, onerror=_remove_error)
    elif destination.exists():
        destination.unlink()
    shutil.copytree(source, destination)


def bundle(source: Path, destination: Path) -> int:
    """Replace ``destination`` with the contents of the Vite build."""
    source = source.resolve()
    destination = destination.resolve()
    index = source / "index.html"
    if not index.is_file():
        print(
            f"{source} does not contain a built web app. Run `npm --prefix web run build` first.",
            file=sys.stderr,
        )
        return 2
    if destination == source:
        print("Refusing to bundle the web build into itself.", file=sys.stderr)
        return 2
    _replace_tree(source, destination)
    size = sum(path.stat().st_size for path in destination.rglob("*") if path.is_file())
    print(f"Bundled {source} -> {destination} ({size} bytes)")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Run the bundle step with optional source and destination overrides."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source",
        type=Path,
        default=DEFAULT_SOURCE,
        help="Vite output directory (default: web/dist)",
    )
    parser.add_argument(
        "--destination",
        type=Path,
        default=DEFAULT_DESTINATION,
        help="package directory for the bundled app",
    )
    args = parser.parse_args(argv)
    return bundle(args.source, args.destination)


if __name__ == "__main__":
    raise SystemExit(main())
