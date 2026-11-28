"""Types that describe a job and its progress — shared by pipeline, CLI and UI.

Threading model: the core is synchronous. ``pipeline.run_job(spec, on_progress, cancel)``
runs on whatever thread calls it (the UI calls it from a QThreadPool worker) and reports
through ``on_progress`` callbacks on that same thread; it checks ``cancel`` between pages
(and engines may check it between lines) and raises :class:`JobCancelled` when set.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

from quarry.core.engines.base import OcrOptions
from quarry.core.models import new_id

__all__ = [
    "EnhancePreset",
    "EnhanceOptions",
    "PRESET_DEFAULTS",
    "PdfMode",
    "ExportFormat",
    "ExportTarget",
    "JobSpec",
    "JobStatus",
    "ProgressEvent",
    "ProgressCallback",
    "CancelToken",
    "JobCancelled",
]


# --------------------------------------------------------------------------- enhancement


class EnhancePreset(StrEnum):
    NONE = "none"  # pass the image through untouched
    AUTO = "auto"  # enhance module inspects the image and decides
    DOCUMENT = "document"  # scans / clean printed pages
    PHOTO = "photo"  # phone photos of documents: perspective, uneven light
    RECEIPT = "receipt"  # thermal paper: low contrast, narrow, curled
    HANDWRITING = "handwriting"  # keep strokes; no aggressive binarization


_FLAGS = ("deskew", "denoise", "binarize", "contrast", "upscale", "auto_rotate")

# Default value of each flag per preset. ``EnhanceOptions`` flags left as None take these.
# AUTO's values are the *starting point*; enhance.apply() may adapt per image.
PRESET_DEFAULTS: dict[EnhancePreset, dict[str, bool]] = {
    EnhancePreset.NONE: dict.fromkeys(_FLAGS, False),
    EnhancePreset.AUTO: {
        "deskew": True,
        "denoise": False,
        "binarize": False,
        "contrast": True,
        "upscale": True,
        "auto_rotate": True,
    },
    EnhancePreset.DOCUMENT: {
        "deskew": True,
        "denoise": True,
        "binarize": True,
        "contrast": False,
        "upscale": True,
        "auto_rotate": True,
    },
    EnhancePreset.PHOTO: {
        "deskew": True,
        "denoise": True,
        "binarize": False,
        "contrast": True,
        "upscale": True,
        "auto_rotate": True,
    },
    EnhancePreset.RECEIPT: {
        "deskew": True,
        "denoise": True,
        "binarize": True,
        "contrast": True,
        "upscale": True,
        "auto_rotate": True,
    },
    EnhancePreset.HANDWRITING: {
        "deskew": True,
        "denoise": True,
        "binarize": False,
        "contrast": True,
        "upscale": False,
        "auto_rotate": True,
    },
}


@dataclass(slots=True)
class EnhanceOptions:
    """Preset + per-flag overrides. ``None`` means "use the preset's default"."""

    preset: EnhancePreset = EnhancePreset.AUTO
    deskew: bool | None = None
    denoise: bool | None = None
    binarize: bool | None = None
    contrast: bool | None = None
    upscale: bool | None = None
    auto_rotate: bool | None = None

    def effective(self, flag: str) -> bool:
        """Resolved value of ``flag`` (override if set, else preset default)."""
        if flag not in _FLAGS:
            raise KeyError(flag)
        value = getattr(self, flag)
        return PRESET_DEFAULTS[self.preset][flag] if value is None else bool(value)

    def resolved(self) -> dict[str, bool]:
        return {f: self.effective(f) for f in _FLAGS}

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"preset": self.preset.value}
        d.update({f: getattr(self, f) for f in _FLAGS})
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> EnhanceOptions:
        try:
            preset = EnhancePreset(d.get("preset", "auto"))
        except ValueError:
            preset = EnhancePreset.AUTO
        kwargs = {f: d.get(f) for f in _FLAGS if isinstance(d.get(f), bool)}
        return cls(preset=preset, **kwargs)


# --------------------------------------------------------------------------- job spec


class PdfMode(StrEnum):
    AUTO = "auto"  # per page: use the text layer if it is good, otherwise OCR
    TEXT_LAYER = "text-layer"  # only use embedded text; never OCR (fast, may be empty)
    OCR = "ocr"  # always rasterize and OCR, ignore any text layer


class ExportFormat(StrEnum):
    TXT = "txt"
    MD = "md"
    JSON = "json"
    CSV = "csv"  # tables (one file per table, or entities if no tables — exporter decides)
    XLSX = "xlsx"  # one sheet per table + text + entities sheets
    DOCX = "docx"
    SEARCHABLE_PDF = "searchable-pdf"  # original image(s) + invisible text layer
    HOCR = "hocr"

    @property
    def extension(self) -> str:
        return {"searchable-pdf": ".pdf", "hocr": ".hocr"}.get(self.value, f".{self.value}")


@dataclass(slots=True)
class ExportTarget:
    """Where/how to export. ``path`` is a directory (one output per input, named after the
    input) unless ``options['single_file']`` is true, in which case it is the file path."""

    format: ExportFormat
    path: Path
    options: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"format": self.format.value, "path": str(self.path), "options": dict(self.options)}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ExportTarget:
        return cls(ExportFormat(d["format"]), Path(d["path"]), dict(d.get("options", {})))


@dataclass(slots=True)
class JobSpec:
    inputs: list[Path]  # files and/or directories (directories are scanned by ingest)
    engine: str = "auto"
    ocr: OcrOptions = field(default_factory=OcrOptions)
    enhance: EnhanceOptions = field(default_factory=EnhanceOptions)
    pdf_mode: PdfMode = PdfMode.AUTO
    detect_tables: bool = True
    extract_entities: bool = True
    exports: list[ExportTarget] = field(default_factory=list)
    save_to_library: bool = False
    recursive: bool = False  # when an input is a directory
    job_id: str = field(default_factory=new_id)

    def to_dict(self) -> dict[str, Any]:
        return {
            "job_id": self.job_id,
            "inputs": [str(p) for p in self.inputs],
            "engine": self.engine,
            "ocr": self.ocr.to_dict(),
            "enhance": self.enhance.to_dict(),
            "pdf_mode": self.pdf_mode.value,
            "detect_tables": self.detect_tables,
            "extract_entities": self.extract_entities,
            "exports": [e.to_dict() for e in self.exports],
            "save_to_library": self.save_to_library,
            "recursive": self.recursive,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> JobSpec:
        return cls(
            inputs=[Path(p) for p in d.get("inputs", [])],
            engine=d.get("engine", "auto"),
            ocr=OcrOptions.from_dict(d.get("ocr", {})),
            enhance=EnhanceOptions.from_dict(d.get("enhance", {})),
            pdf_mode=PdfMode(d.get("pdf_mode", "auto")),
            detect_tables=bool(d.get("detect_tables", True)),
            extract_entities=bool(d.get("extract_entities", True)),
            exports=[ExportTarget.from_dict(e) for e in d.get("exports", [])],
            save_to_library=bool(d.get("save_to_library", False)),
            recursive=bool(d.get("recursive", False)),
            job_id=d.get("job_id") or new_id(),
        )


# --------------------------------------------------------------------------- progress


class JobStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"

    @property
    def is_final(self) -> bool:
        return self in (JobStatus.DONE, JobStatus.FAILED, JobStatus.CANCELLED)


@dataclass(frozen=True, slots=True)
class ProgressEvent:
    job_id: str
    fraction: float  # overall job progress, 0..1, monotonic non-decreasing
    message: str = ""
    file: str | None = None  # current input path
    page: int | None = None  # current 0-based page index
    page_count: int | None = None  # pages in current file, if known
    status: JobStatus = JobStatus.RUNNING
    error: str | None = None  # set with status FAILED (whole job) or for a per-file failure


ProgressCallback = Callable[[ProgressEvent], None]


class JobCancelled(Exception):
    """Raised inside the core when a CancelToken has been cancelled."""


class CancelToken:
    """Thread-safe cancellation flag. The UI thread calls ``cancel()``; the worker polls."""

    __slots__ = ("_event",)

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise JobCancelled()
