"""Ingest: turn input paths into page images (contract: docs/architecture.md §5).

Public API::

    SUPPORTED_EXTENSIONS: frozenset[str]     # lower-case, with dot (images + ".pdf")
    IMAGE_EXTENSIONS, PDF_EXTENSIONS          # the two halves
    file_dialog_filter() -> str               # "Images and PDFs (*.png ...);;..." for QFileDialog
    is_supported(path) -> bool
    discover(inputs, recursive=False) -> list[Path]     # sorted (natural order), deduped
    detect_kind(path) -> DocumentKind
    page_count(path) -> int
    sha256_file(path) -> str
    load(path, pdf_mode=PdfMode.AUTO, dpi=300, cancel=None, *, password=None)
        -> Iterator[PageImage]
    document_metadata(path) -> dict           # JSON-safe file/PDF info

Errors: :class:`IngestError` and subclasses :class:`UnsupportedFormatError`,
:class:`CorruptFileError`, :class:`EncryptedPdfError`; a missing file raises
``FileNotFoundError``.

Images always come out as uint8 **BGR** (``H x W x 3``): alpha composited on white,
16-bit scaled to 8-bit, EXIF orientation applied. Image ``dpi`` is the file's own DPI when
plausible (100..2400), else the ``dpi`` argument (metadata ``dpi_source`` says which).
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from quarry.core.ingest.errors import (
    CorruptFileError,
    EncryptedPdfError,
    IngestError,
    UnsupportedFormatError,
)
from quarry.core.ingest.images import IMAGE_EXTENSIONS, TIFF_EXTENSIONS, frame_count, iter_frames
from quarry.core.ingest.pdf import PDF_EXTENSIONS, iter_pdf_pages, pdf_metadata, pdf_page_count
from quarry.core.models import DocumentKind, PageImage
from quarry.core.pipeline_types import CancelToken, PdfMode

__all__ = [
    "SUPPORTED_EXTENSIONS",
    "IMAGE_EXTENSIONS",
    "PDF_EXTENSIONS",
    "IngestError",
    "UnsupportedFormatError",
    "CorruptFileError",
    "EncryptedPdfError",
    "file_dialog_filter",
    "is_supported",
    "discover",
    "detect_kind",
    "page_count",
    "sha256_file",
    "load",
    "document_metadata",
]

SUPPORTED_EXTENSIONS: frozenset[str] = IMAGE_EXTENSIONS | PDF_EXTENSIONS


def _patterns(exts: Iterable[str]) -> str:
    return " ".join(f"*{e}" for e in sorted(exts))


def file_dialog_filter() -> str:
    """Name filter string for ``QFileDialog`` (``;;``-separated), most useful first."""
    return ";;".join(
        [
            f"Images and PDFs ({_patterns(SUPPORTED_EXTENSIONS)})",
            f"Images ({_patterns(IMAGE_EXTENSIONS)})",
            f"PDF documents ({_patterns(PDF_EXTENSIONS)})",
            "All files (*)",
        ]
    )


def is_supported(path: Path | str) -> bool:
    """True if the file extension is one Quarry can ingest (case-insensitive)."""
    return Path(path).suffix.lower() in SUPPORTED_EXTENSIONS


def _natural_key(p: Path) -> list[Any]:
    parts = re.split(r"(\d+)", str(p).casefold())
    return [int(t) if t.isdigit() else t for t in parts]


def _hidden(p: Path) -> bool:
    # ".DS_Store", "._scan.png" (macOS AppleDouble), "~$tmp"
    return p.name.startswith((".", "~$"))


def discover(inputs: list[Path], recursive: bool = False) -> list[Path]:
    """Expand files/directories into the supported files they contain.

    Explicit files are kept if their extension is supported; directories contribute their
    supported, non-hidden files (sub-directories only with ``recursive``). The result is
    de-duplicated (by resolved path) and in natural order (``page2`` before ``page10``).
    Raises ``FileNotFoundError`` for an input that does not exist.
    """
    found: dict[Path, Path] = {}
    for raw in inputs:
        p = Path(raw).expanduser()
        if not p.exists():
            raise FileNotFoundError(f"input not found: {p}")
        if p.is_dir():
            it = p.rglob("*") if recursive else p.iterdir()
            for f in it:
                if recursive and any(part.startswith(".") for part in f.relative_to(p).parts[:-1]):
                    continue
                if f.is_file() and not _hidden(f) and is_supported(f):
                    found.setdefault(f.resolve(), f)
        elif is_supported(p):
            found.setdefault(p.resolve(), p)
    return sorted(found.values(), key=_natural_key)


def _check(path: Path) -> str:
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise UnsupportedFormatError(path, f"unsupported file type {ext or '(none)'}")
    if not path.is_file():
        raise FileNotFoundError(f"file not found: {path}")
    return ext


def detect_kind(path: Path) -> DocumentKind:
    """PDF for ``.pdf``; TIFF for a multi-page ``.tif/.tiff``; IMAGE otherwise."""
    path = Path(path)
    ext = _check(path)
    if ext in PDF_EXTENSIONS:
        return DocumentKind.PDF
    if ext in TIFF_EXTENSIONS:
        try:
            return DocumentKind.TIFF if frame_count(path) > 1 else DocumentKind.IMAGE
        except IngestError:
            return DocumentKind.TIFF
    return DocumentKind.IMAGE


def page_count(path: Path, password: str | None = None) -> int:
    """Pages in a PDF, frames in a TIFF, 1 for other images."""
    path = Path(path)
    ext = _check(path)
    if ext in PDF_EXTENSIONS:
        return pdf_page_count(path, password)
    return frame_count(path)


def sha256_file(path: Path) -> str:
    """Hex SHA-256 of the file's bytes (streamed in 1 MiB chunks)."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def document_metadata(path: Path, password: str | None = None) -> dict[str, Any]:
    """JSON-safe info about the file: size, kind, page count (+ PDF title/author...)."""
    path = Path(path)
    kind = detect_kind(path)
    meta: dict[str, Any] = {"file_size": path.stat().st_size, "kind": kind.value}
    if kind == DocumentKind.PDF:
        meta.update(pdf_metadata(path, password))
    else:
        meta["page_count"] = frame_count(path)
    return meta


def load(
    path: Path,
    pdf_mode: PdfMode = PdfMode.AUTO,
    dpi: int = 300,
    cancel: CancelToken | None = None,
    *,
    password: str | None = None,
) -> Iterator[PageImage]:
    """Yield the pages of ``path`` as :class:`PageImage` (see module docs).

    PDFs: rendered at ``dpi``; ``text_layer`` set per ``pdf_mode`` (see
    :func:`quarry.core.ingest.pdf.iter_pdf_pages`). Images: one page per frame,
    ``text_layer`` None. ``cancel`` is checked before every page. The source file is read
    into memory, so no handle is held open between pages.
    """
    path = Path(path)
    ext = _check(path)
    dpi = max(36, min(1200, int(dpi or 300)))
    if ext in PDF_EXTENSIONS:
        yield from iter_pdf_pages(path, pdf_mode, dpi, cancel, password)
        return
    if cancel is not None:
        cancel.raise_if_cancelled()
    total = frame_count(path)
    kind = DocumentKind.TIFF if (ext in TIFF_EXTENSIONS and total > 1) else DocumentKind.IMAGE
    for i, (img, meta) in enumerate(iter_frames(path)):
        if cancel is not None:
            cancel.raise_if_cancelled()
        file_dpi = meta.get("dpi")
        meta["dpi_source"] = "file" if file_dpi else "assumed"
        yield PageImage(
            index=i,
            image=img,
            dpi=round(file_dpi) if file_dpi else dpi,
            source_path=str(path),
            kind=kind,
            page_count=total,
            text_layer=None,
            metadata=meta,
        )
