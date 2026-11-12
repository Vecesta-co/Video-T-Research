# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Vansh Dhawan (Vecesta.co)

"""Domain errors and stable CLI exit codes.

Every expected failure raises a ``VideoTResearchError`` subclass. The CLI and
API translate these into exit codes and JSON error bodies without leaking
paths or credentials from the environment.
"""

from __future__ import annotations


class VideoTResearchError(Exception):
    """Base class for expected, user-actionable failures."""

    exit_code = 1

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:
        if self.hint:
            return f"{self.message}\nHint: {self.hint}"
        return self.message


class ConfigurationError(VideoTResearchError):
    """Invalid or incomplete configuration."""

    exit_code = 2


class ProviderError(VideoTResearchError):
    """A model provider returned an error or an invalid response."""

    exit_code = 3


class ProviderUnavailable(ProviderError):  # noqa: N818 - established public name
    """A provider or its model/runtime is not installed or not reachable."""


class OfflineModeError(VideoTResearchError):
    """A network request was blocked because offline mode is enabled."""

    exit_code = 4

    def __init__(self, host: str) -> None:
        super().__init__(
            f"Offline mode blocked a request to {host!r}.",
            hint="Turn off offline mode in Settings or configure a local provider.",
        )


class MediaError(VideoTResearchError):
    """A media file could not be read, written, or processed."""

    exit_code = 5


class ProbeError(MediaError):
    """ffprobe could not read the media metadata."""


class TranscriptionError(MediaError):
    """Speech-to-text failed or produced invalid output."""

    exit_code = 6


class StorageError(VideoTResearchError):
    """The local catalog or artifact store could not be read or written."""

    exit_code = 7


class JobError(VideoTResearchError):
    """A job is missing, failed, or in the wrong state."""

    exit_code = 8


class CitationError(VideoTResearchError):
    """A citation could not be validated against the source moments."""

    exit_code = 9


class CancelledError(VideoTResearchError):
    """The user cancelled a running job."""

    exit_code = 130
