# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Streaming, resumable uploads that never hold a video in memory.

The API creates an upload, PATCHes chunks at increasing offsets, and completes
it. Chunks are appended to a ``.part`` file on disk; the finalize step streams a
SHA-256 over the finished file. Local files use the same staging layout.
"""

from __future__ import annotations

import json
import shutil
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from video_t_research.errors import ConfigurationError, StorageError
from video_t_research.pipeline.progress import ProgressCallback, emit
from video_t_research.utils.paths import (
    ensure_dir,
    free_space_bytes,
    hash_file,
    safe_filename,
    write_json_atomic,
)

UPLOAD_STATE = "upload.json"
PART_FILE = "blob.part"
MIN_FREE_BYTES = 64 * 1024 * 1024
MAX_UPLOAD_BYTES = 32 * 1024 * 1024 * 1024


@dataclass(frozen=True)
class StagedUpload:
    """A completed upload ready to become a job."""

    upload_id: str
    path: Path
    filename: str
    size_bytes: int
    sha256: str


class UploadSession:
    """One resumable upload backed by a staging folder."""

    def __init__(
        self,
        staging_dir: Path,
        upload_id: str,
        filename: str,
        expected_size: int | None,
    ) -> None:
        self.staging_dir = staging_dir
        self.upload_id = upload_id
        self.filename = safe_filename(filename)
        self.expected_size = expected_size
        self.part_path = staging_dir / PART_FILE
        self.state_path = staging_dir / UPLOAD_STATE

    @property
    def offset(self) -> int:
        """Bytes already received."""
        try:
            return self.part_path.stat().st_size
        except OSError:
            return 0

    @classmethod
    def create(
        cls,
        root: Path,
        filename: str,
        expected_size: int | None = None,
        *,
        upload_id: str | None = None,
    ) -> UploadSession:
        """Create a new staging folder with resumable state."""
        if expected_size is not None and expected_size <= 0:
            raise ConfigurationError("Upload size must be greater than zero.")
        if expected_size is not None and expected_size > MAX_UPLOAD_BYTES:
            raise ConfigurationError(
                f"Upload size exceeds the {MAX_UPLOAD_BYTES // (1024**3)} GiB limit.",
                hint="Split the media or raise MAX_UPLOAD_BYTES for a trusted local install.",
            )
        identifier = upload_id or uuid.uuid4().hex
        folder = ensure_dir(root / identifier)
        session = cls(folder, identifier, filename, expected_size)
        session._save_state()
        return session

    @classmethod
    def load(cls, root: Path, upload_id: str) -> UploadSession:
        """Reopen an upload after a client reconnect or crash."""
        if not _safe_id(upload_id):
            raise ConfigurationError("Invalid upload identifier.")
        folder = root / upload_id
        state_path = folder / UPLOAD_STATE
        if not state_path.is_file():
            raise StorageError(f"Upload {upload_id!r} was not found.")
        payload = json.loads(state_path.read_text(encoding="utf-8"))
        return cls(
            folder,
            upload_id,
            str(payload.get("filename", "video.mp4")),
            int(payload["expected_size"]) if payload.get("expected_size") is not None else None,
        )

    def _save_state(self) -> None:
        write_json_atomic(
            self.state_path,
            {
                "upload_id": self.upload_id,
                "filename": self.filename,
                "expected_size": self.expected_size,
                "received": self.offset,
            },
        )

    def append(self, chunk: bytes, *, offset: int | None = None) -> int:
        """Append one chunk and return the new offset.

        ``offset`` must match the current file size, making retries safe: a
        client that lost the response can ask for the offset and resume.
        """
        current = self.offset
        if offset is not None and offset != current:
            raise ConfigurationError(
                f"Upload offset mismatch: expected {current}, got {offset}.",
                hint="Re-read the upload status and resume from its current offset.",
            )
        if not chunk:
            return current
        if self.expected_size is not None and current + len(chunk) > self.expected_size:
            raise ConfigurationError("Upload exceeded its declared size.")
        if current + len(chunk) > MAX_UPLOAD_BYTES:
            raise ConfigurationError(
                f"Upload exceeds the {MAX_UPLOAD_BYTES // (1024**3)} GiB limit.",
                hint="Split the media or raise MAX_UPLOAD_BYTES for a trusted local install.",
            )
        if free_space_bytes(self.staging_dir) < len(chunk) + MIN_FREE_BYTES:
            raise StorageError(
                "Not enough free disk space for this upload.",
                hint="Free some space or choose a different data folder in Settings.",
            )
        try:
            with self.part_path.open("ab") as handle:
                handle.write(chunk)
        except OSError as exc:
            raise StorageError(f"Could not write upload chunk: {exc}") from exc
        return self.offset

    def finalize(self, *, progress: ProgressCallback | None = None) -> StagedUpload:
        """Verify the size, hash the file, and return the staged media path."""
        size = self.offset
        if self.expected_size is not None and size != self.expected_size:
            raise ConfigurationError(
                f"Upload is incomplete: received {size} of {self.expected_size} bytes.",
                hint="Resume the upload from the reported offset.",
            )
        emit(progress, "ingest", 0.7, "Verifying upload", detail={"bytes": size})
        digest = hash_file(self.part_path)
        self._save_state()
        return StagedUpload(
            upload_id=self.upload_id,
            path=self.part_path,
            filename=self.filename,
            size_bytes=size,
            sha256=digest,
        )

    def discard(self) -> None:
        """Remove staging data after a successful move or cancel."""
        shutil.rmtree(self.staging_dir, ignore_errors=True)


def import_local_file(
    source: Path,
    staging_root: Path,
    *,
    progress: ProgressCallback | None = None,
) -> StagedUpload:
    """Stream a local file into staging without loading it in memory."""
    resolved = Path(source).expanduser()
    if not resolved.is_file():
        raise StorageError(
            f"Media file not found: {resolved}",
            hint="Check the path, or pass an http(s) URL instead.",
        )
    size = resolved.stat().st_size
    if size <= 0:
        raise StorageError(f"Media file is empty: {resolved}")
    if free_space_bytes(staging_root) < size + MIN_FREE_BYTES:
        raise StorageError("Not enough free disk space to import this file.")
    session = UploadSession.create(staging_root, resolved.name, size)
    emit(progress, "ingest", 0.05, "Copying media", detail={"bytes": size})

    def _on_copy(read: int, total: int) -> None:
        fraction = 0.05 + 0.65 * (read / max(1, total))
        emit(
            progress,
            "ingest",
            fraction,
            "Copying media",
            detail={"bytes_read": read, "bytes_total": total},
        )

    from video_t_research.utils.paths import copy_file_streaming

    digest = copy_file_streaming(resolved, session.part_path, progress=_on_copy)
    session._save_state()
    emit(progress, "ingest", 0.75, "Media copied")
    return StagedUpload(
        upload_id=session.upload_id,
        path=session.part_path,
        filename=session.filename,
        size_bytes=size,
        sha256=digest,
    )


def upload_status(session: UploadSession) -> dict[str, Any]:
    """Return resumable upload status for the API."""
    return {
        "upload_id": session.upload_id,
        "filename": session.filename,
        "offset": session.offset,
        "expected_size": session.expected_size,
        "complete": session.expected_size is not None and session.offset == session.expected_size,
    }


def _safe_id(value: str) -> bool:
    return bool(value) and all(character.isalnum() or character in "-_" for character in value)


def prune_uploads(
    root: Path,
    *,
    older_than_s: float = 24 * 3600,
    now: float | None = None,
) -> list[Path]:
    """Remove abandoned upload staging folders older than ``older_than_s``.

    The activity time is the newest mtime of the session folder, its ``.part``
    file, and its state file, so a long upload whose folder mtime is old is not
    deleted while chunks are still arriving. Only folders with a safe session
    identifier are touched; anything else in the directory is left alone.
    """
    if not root.is_dir():
        return []
    cutoff = (now if now is not None else time.time()) - max(0.0, older_than_s)
    removed: list[Path] = []
    for child in sorted(root.iterdir()):
        if not child.is_dir() or not _safe_id(child.name):
            continue
        try:
            activity = child.stat().st_mtime
            for name in (PART_FILE, UPLOAD_STATE):
                candidate = child / name
                if candidate.exists():
                    activity = max(activity, candidate.stat().st_mtime)
            if activity >= cutoff:
                continue
        except OSError:
            continue
        shutil.rmtree(child, ignore_errors=True)
        if not child.exists():
            removed.append(child)
    return removed
