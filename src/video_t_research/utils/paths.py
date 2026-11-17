# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Filesystem helpers: atomic JSON, streaming hashes, safe names."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

from video_t_research.errors import StorageError

HASH_CHUNK = 1024 * 1024
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]+")


def ensure_dir(path: Path) -> Path:
    """Create a directory and return it."""
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise StorageError(f"Could not create directory {path}: {exc}") from exc
    return path


def write_json_atomic(path: Path, payload: Any) -> Path:
    """Write JSON atomically so a crash never leaves half a document."""
    ensure_dir(path.parent)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2, ensure_ascii=False, default=str)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except OSError as exc:
        raise StorageError(f"Could not write {path}: {exc}") from exc
    finally:
        temp_path.unlink(missing_ok=True)
    return path


def read_json(path: Path, default: Any = None) -> Any:
    """Read JSON, returning ``default`` when the file is missing."""
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise StorageError(f"Could not read {path}: {exc}") from exc


def write_text_atomic(path: Path, text: str) -> Path:
    """Write text atomically."""
    ensure_dir(path.parent)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)
    return path


def hash_file(
    path: Path,
    *,
    chunk_size: int = HASH_CHUNK,
    progress: Callable[[int, int], None] | None = None,
) -> str:
    """Hash a file with SHA-256 while streaming it in bounded memory."""
    digest = hashlib.sha256()
    total = path.stat().st_size
    read = 0
    with path.open("rb") as handle:
        while True:
            block = handle.read(chunk_size)
            if not block:
                break
            digest.update(block)
            read += len(block)
            if progress:
                progress(read, total)
    return digest.hexdigest()


def copy_file_streaming(
    source: Path,
    destination: Path,
    *,
    chunk_size: int = HASH_CHUNK,
    progress: Callable[[int, int], None] | None = None,
) -> str:
    """Copy a file with bounded memory and return its SHA-256."""
    ensure_dir(destination.parent)
    digest = hashlib.sha256()
    total = source.stat().st_size
    read = 0
    temp_path = destination.with_suffix(destination.suffix + ".part")
    with source.open("rb") as reader, temp_path.open("wb") as writer:
        while True:
            block = reader.read(chunk_size)
            if not block:
                break
            writer.write(block)
            digest.update(block)
            read += len(block)
            if progress:
                progress(read, total)
    os.replace(temp_path, destination)
    return digest.hexdigest()


def safe_filename(name: str, *, fallback: str = "video.mp4", max_length: int = 120) -> str:
    """Return a filesystem-safe filename that keeps its extension."""
    cleaned = Path(name).name.strip()
    cleaned = _UNSAFE.sub("_", cleaned).strip("._")
    if not cleaned:
        cleaned = fallback
    if len(cleaned) > max_length:
        suffix = Path(cleaned).suffix[:12]
        cleaned = f"{cleaned[: max_length - len(suffix)]}{suffix}"
    return cleaned


def free_space_bytes(path: Path) -> int:
    """Return free bytes on the volume containing ``path``."""
    probe = path
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    try:
        usage = os.statvfs(probe) if hasattr(os, "statvfs") else None
    except OSError:
        usage = None
    if usage is not None:
        return int(usage.f_bavail * usage.f_frsize)
    import shutil

    try:
        return int(shutil.disk_usage(probe).free)
    except OSError:
        return 0


def relative_to(path: Path, root: Path) -> str:
    """Return a POSIX-style relative path for API/artifacts."""
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.name


def unique_stem(path: Path) -> str:
    """Return a short, safe stem from a filename."""
    return safe_filename(path.stem, fallback="video", max_length=48)


def restrict_file_permissions(path: Path, *, platform: str | None = None) -> bool:
    """Make a secrets file owner-only, with an explicit ACL on Windows.

    ``chmod`` only maps to the read-only flag on Windows, so a fallback key file
    would otherwise inherit every principal granted on the profile directory.
    Returns ``True`` when an ACL was applied.
    """
    with suppress(OSError):
        path.chmod(stat.S_IRUSR | stat.S_IWUSR)
    if (platform or sys.platform) != "win32":
        return False
    user = os.environ.get("USERNAME")
    if not user:
        return False
    try:
        completed = subprocess.run(
            ["icacls", str(path), "/inheritance:r", "/grant:r", f"{user}:F"],
            check=False,
            capture_output=True,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return completed.returncode == 0
