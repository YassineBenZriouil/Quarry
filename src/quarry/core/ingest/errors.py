"""Error types raised by :mod:`quarry.core.ingest` (all subclass :class:`IngestError`)."""

from __future__ import annotations

from pathlib import Path

__all__ = ["IngestError", "UnsupportedFormatError", "CorruptFileError", "EncryptedPdfError"]


class IngestError(Exception):
    """A file could not be read as an image or PDF. ``path`` is the offending file."""

    def __init__(self, path: Path | str, message: str) -> None:
        self.path = Path(path)
        super().__init__(f"{self.path.name}: {message}")


class UnsupportedFormatError(IngestError):
    """The file extension / content is not a supported image or PDF type."""


class CorruptFileError(IngestError):
    """The file exists but is damaged, truncated or not what its extension claims."""


class EncryptedPdfError(IngestError):
    """The PDF is password protected (and no/wrong password was given)."""
