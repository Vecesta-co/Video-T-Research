# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Resumable upload staging tests."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from video_t_research.errors import ConfigurationError, StorageError
from video_t_research.pipeline import upload as upload_module
from video_t_research.pipeline.upload import (
    UploadSession,
    import_local_file,
    upload_status,
)


def test_resumable_upload_round_trip(tmp_path: Path) -> None:
    session = UploadSession.create(tmp_path, "../unsafe name.mp4", expected_size=6)

    assert session.filename == "unsafe_name.mp4"
    assert session.append(b"abc", offset=0) == 3
    assert session.append(b"def", offset=3) == 6

    reopened = UploadSession.load(tmp_path, session.upload_id)
    assert reopened.offset == 6
    assert upload_status(reopened)["complete"] is True

    staged = reopened.finalize()

    assert staged.path.read_bytes() == b"abcdef"
    assert staged.sha256 == hashlib.sha256(b"abcdef").hexdigest()
    assert staged.size_bytes == 6
    assert staged.filename == "unsafe_name.mp4"

    reopened.discard()
    assert not reopened.staging_dir.exists()


def test_append_rejects_wrong_offset(tmp_path: Path) -> None:
    session = UploadSession.create(tmp_path, "clip.mp4")
    session.append(b"first")

    with pytest.raises(ConfigurationError, match="offset mismatch"):
        session.append(b"second", offset=0)


def test_append_rejects_oversized_chunk(tmp_path: Path) -> None:
    session = UploadSession.create(tmp_path, "clip.mp4", expected_size=4)

    with pytest.raises(ConfigurationError, match="exceeded"):
        session.append(b"too large")


def test_finalize_rejects_incomplete_upload(tmp_path: Path) -> None:
    session = UploadSession.create(tmp_path, "clip.mp4", expected_size=10)
    session.append(b"abc")

    with pytest.raises(ConfigurationError, match="incomplete"):
        session.finalize()


def test_create_rejects_zero_size(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="greater than zero"):
        UploadSession.create(tmp_path, "clip.mp4", expected_size=0)


def test_load_rejects_unsafe_identifier(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError, match="Invalid upload identifier"):
        UploadSession.load(tmp_path, "../escape")


def test_load_rejects_missing_session(tmp_path: Path) -> None:
    with pytest.raises(StorageError, match="was not found"):
        UploadSession.load(tmp_path, "missing")


def test_import_local_file_streams_and_hashes(tmp_path: Path) -> None:
    source = tmp_path / "source.mp4"
    source.write_bytes(b"video-bytes" * 1000)
    staging = tmp_path / "staging"

    staged = import_local_file(source, staging)

    assert staged.size_bytes == source.stat().st_size
    assert staged.sha256 == hashlib.sha256(source.read_bytes()).hexdigest()
    assert staged.path.read_bytes() == source.read_bytes()


def test_import_local_file_rejects_empty_file(tmp_path: Path) -> None:
    source = tmp_path / "empty.mp4"
    source.touch()

    with pytest.raises(StorageError, match="empty"):
        import_local_file(source, tmp_path / "staging")


def test_import_local_file_rejects_missing_file(tmp_path: Path) -> None:
    with pytest.raises(StorageError, match="not found"):
        import_local_file(tmp_path / "missing.mp4", tmp_path / "staging")


def test_ten_gigabyte_sparse_upload_finalizes_without_reading_the_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 10 GB sparse upload must stay a size/offset operation, not a full read."""
    size = 10 * 1024**3
    session = UploadSession.create(tmp_path, "large.mp4", expected_size=size)
    with session.part_path.open("wb") as handle:
        handle.seek(size - 1)
        handle.write(b"\0")

    reads: list[Path] = []

    def fake_hash(path: Path) -> str:
        reads.append(path)
        return "0" * 64

    monkeypatch.setattr(upload_module, "hash_file", fake_hash)

    staged = session.finalize()

    assert staged.size_bytes == size
    assert session.offset == size
    assert reads == [session.part_path]
    assert upload_status(session)["complete"] is True
