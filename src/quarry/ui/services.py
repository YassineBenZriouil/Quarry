"""The UI's single adapter onto ``quarry.core``.

Every call the UI makes into the core's *stages* goes through a :class:`Services`
object; views only import contracts (models, pipeline_types, settings, platform).

* :class:`RealServices` - backed by ``quarry.core`` (ingest, enhance, engines,
  export, library, pipeline).
* :class:`quarry.ui.services_fake.FakeServices` - simulated jobs and library,
  selected with ``QUARRY_FAKE_SERVICES=1``.

Threading: ``run_job`` and ``export`` are called from worker threads
(``quarry.ui.workers``); ``render_page`` / ``enhance_preview`` / ``library_thumbnail``
from the thumbnail/preview pool. Everything else runs on the GUI thread and is quick.
The core ``Library`` keeps one SQLite connection per thread internally, so one
instance is shared.
"""

from __future__ import annotations

import contextlib
import html
import os
import threading
from abc import ABC, abstractmethod
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QImage, QImageReader

from quarry.core import platform, settings
from quarry.core.corrections import classic_text as core_classic_text
from quarry.core.models import DocumentKind, ExtractionResult
from quarry.core.pipeline_types import (
    CancelToken,
    EnhanceOptions,
    ExportFormat,
    ExportTarget,
    JobSpec,
    ProgressEvent,
)

__all__ = [
    "EngineChoice",
    "FormatInfo",
    "OptionField",
    "LibraryEntry",
    "TesseractStatus",
    "Services",
    "RealServices",
    "create_services",
    "DEFAULT_EXTENSIONS",
    "CLASSIC_FORMAT_ID",
    "static_formats",
    "language_display_name",
]

ProgressFn = Callable[[ProgressEvent], None]
GateFn = Callable[[], None]

DEFAULT_EXTENSIONS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp", ".gif", ".pdf"}
)
CLASSIC_FORMAT_ID = "classic"
FAVORITE_TAG = "favorite"  # fake backend only; the real library has a favorite flag
_HL_OPEN, _HL_CLOSE = "\x02", "\x03"  # search highlight sentinels (escaped before HTML)


# --------------------------------------------------------------------------- data types


@dataclass(frozen=True, slots=True)
class EngineChoice:
    name: str
    display_name: str
    available: bool
    supports_handwriting: bool = False
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class OptionField:
    """A format-specific export option (mirrors ``export.OptionSpec``)."""

    key: str
    label: str
    type: str  # bool | choice | int | str
    default: Any
    choices: tuple[str, ...] = ()
    help: str = ""


@dataclass(frozen=True, slots=True)
class FormatInfo:
    """One export choice. ``id`` is an ExportFormat value or ``"classic"``.
    ``options`` are fixed option values this choice implies (e.g. classic preset);
    ``fields`` are the user-tunable options for the export dialog."""

    id: str
    label: str
    extension: str
    description: str
    icon: str = "file"
    format: ExportFormat = ExportFormat.TXT
    options: dict[str, Any] = field(default_factory=dict)
    fields: tuple[OptionField, ...] = ()


@dataclass(slots=True)
class LibraryEntry:
    doc_id: str
    title: str
    source_path: str
    kind: str  # DocumentKind value
    page_count: int
    created_at: datetime
    tags: list[str] = field(default_factory=list)
    table_count: int | None = None  # None = unknown
    entity_kinds: tuple[str, ...] | None = None  # None = unknown
    snippet: str | None = None  # search hit, HTML with <b>…</b> highlights
    page: int | None = None  # page of the hit
    is_favorite: bool = False
    entity_count: int | None = None

    @property
    def favorite(self) -> bool:
        return self.is_favorite or FAVORITE_TAG in self.tags

    @property
    def user_tags(self) -> list[str]:
        return [t for t in self.tags if t != FAVORITE_TAG]


@dataclass(frozen=True, slots=True)
class TesseractStatus:
    path: str | None
    version: str | None = None
    languages: tuple[str, ...] = ()

    @property
    def found(self) -> bool:
        return self.path is not None


_ICONS = {"txt": "text-file", "md": "text", "json": "json", "csv": "csv", "xlsx": "xlsx",
          "docx": "file", "searchable-pdf": "pdf", "hocr": "file"}


def classic_format() -> FormatInfo:
    return FormatInfo(CLASSIC_FORMAT_ID, "Classic (original Img-To-Txt format)", ".txt",
                      "One extracted_text.txt with a '--- name ---' header per file",
                      "text-file", ExportFormat.TXT, {"preset": "classic", "single_file": True})


def is_classic(target: ExportTarget) -> bool:
    o = target.options
    return o.get("preset") == "classic" or o.get("style") == "classic"


def core_formats() -> list[FormatInfo]:
    """Export choices from ``export.available_formats()`` (with their option fields),
    plus the classic choice; :func:`static_formats` when the export stage is missing."""
    try:
        from quarry.core import export

        out: list[FormatInfo] = []
        for f in export.available_formats():
            fields = tuple(OptionField(o.key, o.label, o.type, o.default,
                                       tuple(o.choices), o.help) for o in f.options)
            out.append(FormatInfo(f.format.value, f.display_name, f.extension,
                                  f.description, _ICONS.get(f.format.value, "file"),
                                  f.format, {}, fields))
            if f.format == ExportFormat.TXT:
                out.append(classic_format())
        if out:
            return out
    except Exception:  # noqa: BLE001
        pass
    return static_formats()


def apply_field_template(results: list[ExtractionResult], template_path: Path,
                         out_path: Path) -> Path:
    """Run a field template over ``results`` and write one row per document to
    ``out_path`` (CSV/XLSX/JSON by suffix). Raises ``ValueError`` for a bad template."""
    from quarry.core.export import write_template_rows
    from quarry.core.extract import load_template
    from quarry.core.extract.templates import apply_template_batch

    template = load_template(Path(template_path))
    rows = apply_template_batch(list(results), template)
    return write_template_rows(rows, Path(out_path), fields=[f.name for f in template.fields],
                               template_name=template.name)


def static_formats() -> list[FormatInfo]:
    """Fallback export list when ``export.available_formats()`` is missing."""
    return [
        FormatInfo("txt", "Plain text", ".txt", "Reading-order text, one file per document",
                   "text-file", ExportFormat.TXT),
        classic_format(),
        FormatInfo("md", "Markdown", ".md", "Headings, lists and tables as Markdown",
                   "text", ExportFormat.MD),
        FormatInfo("json", "JSON", ".json", "Everything: text, geometry, tables, data",
                   "json", ExportFormat.JSON),
        FormatInfo("csv", "CSV", ".csv", "Detected tables, one file per table",
                   "csv", ExportFormat.CSV),
        FormatInfo("xlsx", "Excel workbook", ".xlsx", "One sheet per table plus text and data",
                   "xlsx", ExportFormat.XLSX),
        FormatInfo("docx", "Word document", ".docx", "Editable text with headings and tables",
                   "file", ExportFormat.DOCX),
        FormatInfo("searchable-pdf", "Searchable PDF", ".pdf",
                   "Original pages with an invisible text layer", "pdf",
                   ExportFormat.SEARCHABLE_PDF),
        FormatInfo("hocr", "hOCR", ".hocr", "HTML with word boxes, for other OCR tools",
                   "file", ExportFormat.HOCR),
    ]


def language_display_name(code: str) -> str:
    try:
        from quarry.core.engines.languages import display_name

        return display_name(code)
    except Exception:  # noqa: BLE001
        from quarry.ui.presets import LANGUAGE_NAMES

        return LANGUAGE_NAMES.get(code, code)


# --------------------------------------------------------------------------- interface


class Services(ABC):
    """Everything the UI needs from the core."""

    is_fake: bool = False

    # -- engines / environment -------------------------------------------------------
    @abstractmethod
    def engines(self) -> list[EngineChoice]: ...

    @abstractmethod
    def engine_languages(self, engine: str) -> list[str]:
        """Installed language codes for ``engine`` ("auto" = the resolved engine)."""

    def language_install_help(self, languages: Iterable[str] | None = None) -> str:
        """Platform-specific instructions for installing more OCR languages."""
        if platform.IS_MAC:
            return "Install all languages with Homebrew: brew install tesseract-lang"
        if platform.IS_WINDOWS:
            return ("Re-run the Tesseract installer and tick the languages under "
                    "'Additional language data'.")
        return "Install the tesseract-ocr language packages for your distribution."

    @abstractmethod
    def tesseract_status(self, override: str | None = None) -> TesseractStatus: ...

    @abstractmethod
    def reload_engines(self) -> None:
        """Forget cached engine instances (after the Tesseract path changed)."""

    # -- inputs ------------------------------------------------------------------------
    @abstractmethod
    def supported_extensions(self) -> frozenset[str]: ...

    def file_dialog_filter(self) -> str:
        exts = sorted(self.supported_extensions())
        pats = " ".join(f"*{e}" for e in exts)
        return f"Images and PDFs ({pats});;All files (*)"

    @abstractmethod
    def discover(self, inputs: list[Path], recursive: bool = True) -> list[Path]: ...

    @abstractmethod
    def page_count(self, path: Path) -> int: ...

    @abstractmethod
    def render_page(self, path: Path, index: int = 0, max_side: int = 1600) -> QImage:
        """Raster of one page for thumbnails / viewer. Null QImage on failure."""

    @abstractmethod
    def enhance_preview(self, image: QImage, options: EnhanceOptions) -> QImage:
        """Apply enhancement to a (small) preview image."""

    def quality_hints(self, image: QImage) -> list[str]:
        """Short advice about the image quality (blur, low contrast, small text)."""
        return []

    # -- jobs (worker thread) ------------------------------------------------------------
    @abstractmethod
    def run_job(self, spec: JobSpec, on_progress: ProgressFn | None,
                cancel: CancelToken | None,
                gate: GateFn | None = None) -> list[ExtractionResult]:
        """Run one job. ``gate`` is called between pages and may block (pause) or raise
        ``JobCancelled``. Raise with a readable message when every file failed."""

    # -- export (worker thread) ----------------------------------------------------------
    @abstractmethod
    def export_formats(self) -> list[FormatInfo]: ...

    @abstractmethod
    def export(self, results: list[ExtractionResult], target: ExportTarget) -> list[Path]: ...

    def apply_template(self, results: list[ExtractionResult], template_path: Path,
                       out_path: Path) -> Path:
        """Field template over ``results`` -> CSV/XLSX/JSON rows (worker thread)."""
        return apply_field_template(results, template_path, out_path)

    # -- library (GUI thread) ------------------------------------------------------------
    @abstractmethod
    def library_list(self, limit: int = 500, offset: int = 0,
                     entity_kind: str | None = None) -> list[LibraryEntry]: ...

    @abstractmethod
    def library_search(self, query: str, limit: int = 100,
                       entity_kind: str | None = None) -> list[LibraryEntry]: ...

    @abstractmethod
    def library_get(self, doc_id: str) -> ExtractionResult | None: ...

    @abstractmethod
    def library_add(self, result: ExtractionResult) -> str: ...

    @abstractmethod
    def library_delete(self, doc_id: str) -> bool: ...

    @abstractmethod
    def library_set_tags(self, doc_id: str, tags: list[str]) -> None: ...

    @abstractmethod
    def library_set_favorite(self, doc_id: str, favorite: bool) -> None: ...

    def library_thumbnail(self, doc_id: str, page: int = 0) -> QImage:
        """Stored thumbnail (any thread). Null QImage when none is stored."""
        return QImage()

    @abstractmethod
    def library_vacuum(self) -> None: ...

    @abstractmethod
    def library_backup(self, dest: Path) -> Path: ...

    @abstractmethod
    def library_clear(self) -> None: ...

    # -- misc ----------------------------------------------------------------------------
    @abstractmethod
    def diagnostics(self) -> dict[str, str]: ...

    def close(self) -> None:  # noqa: B027 - optional hook
        """Release resources (library connections)."""


# --------------------------------------------------------------------------- helpers


def classic_text(results: list[ExtractionResult]) -> str:
    """The original Main.py output: ``--- name ---`` header, text, blank line."""
    parts = []
    for r in results:
        name = Path(r.document.source_path).name
        parts.append(f"--- {name} ---\n{core_classic_text(r.document)}\n\n")
    return "".join(parts)


def load_qimage(path: Path, max_side: int) -> QImage:
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if size.isValid() and max(size.width(), size.height()) > max_side:
        size.scale(max_side, max_side, Qt.AspectRatioMode.KeepAspectRatio)
        reader.setScaledSize(size)
    img = reader.read()
    return img if not img.isNull() else QImage()


def render_pdf_page(path: Path, index: int, max_side: int) -> QImage:
    try:
        import pymupdf
    except ImportError:  # pragma: no cover
        return QImage()
    try:
        with pymupdf.open(str(path)) as doc:
            if index >= doc.page_count:
                return QImage()
            page = doc.load_page(index)
            rect = page.rect
            zoom = max_side / max(rect.width, rect.height, 1)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            img = QImage(pix.samples, pix.width, pix.height, pix.stride,
                         QImage.Format.Format_RGB888)
            return img.copy()
    except Exception:  # noqa: BLE001
        return QImage()


def qimage_to_bgr(image: QImage) -> Any:
    import numpy as np

    img = image.convertToFormat(QImage.Format.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    arr = np.frombuffer(img.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)
    rgb = arr[:, : w * 3].reshape(h, w, 3)
    return rgb[:, :, ::-1].copy()


def bgr_to_qimage(arr: Any) -> QImage:
    import numpy as np

    a = np.ascontiguousarray(arr)
    if a.dtype != np.uint8:
        a = np.clip(a, 0, 255).astype(np.uint8)
    if a.ndim == 2:
        h, w = a.shape
        return QImage(a.data, w, h, a.strides[0], QImage.Format.Format_Grayscale8).copy()
    rgb = np.ascontiguousarray(a[:, :, 2::-1])
    h, w = rgb.shape[:2]
    return QImage(rgb.data, w, h, rgb.strides[0], QImage.Format.Format_RGB888).copy()


def highlight_html(snippet: str) -> str:
    """Escape a snippet that uses the sentinel markers and turn them into <b>…</b>."""
    return html.escape(snippet).replace(_HL_OPEN, "<b>").replace(_HL_CLOSE, "</b>")


def _entry_from_summary(s: Any) -> LibraryEntry:
    created = s.created_at if isinstance(s.created_at, datetime) else datetime.now()
    if created.tzinfo is not None:
        created = created.astimezone()
    title = s.title or Path(s.source_path).stem or "Untitled"
    return LibraryEntry(
        doc_id=str(s.doc_id), title=str(title), source_path=str(s.source_path),
        kind=str(getattr(s.kind, "value", s.kind) or "image"),
        page_count=int(s.page_count or 1), created_at=created, tags=list(s.tags or []),
        is_favorite=bool(getattr(s, "favorite", False)),
        entity_count=getattr(s, "entity_count", None),
    )


def _discover_fallback(inputs: list[Path], recursive: bool, exts: frozenset[str]) -> list[Path]:
    found: set[Path] = set()
    for p in inputs:
        p = Path(p)
        if p.is_dir():
            it = p.rglob("*") if recursive else p.iterdir()
            for c in it:
                if c.is_file() and c.suffix.lower() in exts and not c.name.startswith("."):
                    found.add(c)
        elif p.is_file() and p.suffix.lower() in exts:
            found.add(p)
    return sorted(found)


def document_kind_for(path: Path) -> DocumentKind:
    ext = path.suffix.lower()
    if ext == ".pdf":
        return DocumentKind.PDF
    if ext in (".tif", ".tiff"):
        return DocumentKind.TIFF
    return DocumentKind.IMAGE


# --------------------------------------------------------------------------- real impl


class RealServices(Services):
    """Backed by ``quarry.core``. Stage modules are imported lazily."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path
        self._library: Any = None
        self._lib_lock = threading.Lock()

    # -- engines ---------------------------------------------------------------------------
    def engines(self) -> list[EngineChoice]:
        from quarry.core.engines import registry

        return [EngineChoice(i.name, i.display_name, i.available, i.supports_handwriting,
                             i.reason) for i in registry.list_engines()]

    def engine_languages(self, engine: str) -> list[str]:
        from quarry.core.engines import registry

        try:
            eng = registry.resolve(engine) if engine == "auto" else registry.get(engine)
            return list(eng.available_languages())
        except Exception:  # noqa: BLE001
            return []

    def language_install_help(self, languages: Iterable[str] | None = None) -> str:
        try:
            from quarry.core.engines.languages import install_instructions

            return install_instructions(list(languages or []))
        except Exception:  # noqa: BLE001
            return super().language_install_help(languages)

    def tesseract_status(self, override: str | None = None) -> TesseractStatus:
        path = platform.find_tesseract(override) if override else platform.find_tesseract()
        if path is None:
            return TesseractStatus(None)
        version = None
        langs: tuple[str, ...] = ()
        if not override:
            try:
                from quarry.core.engines import registry

                eng = registry.get("tesseract")
                version = eng.version()
                langs = tuple(eng.available_languages())
            except Exception:  # noqa: BLE001
                pass
        return TesseractStatus(path, version, langs)

    def reload_engines(self) -> None:
        from quarry.core.engines import registry

        registry.reset_cache()

    # -- inputs ------------------------------------------------------------------------------
    def supported_extensions(self) -> frozenset[str]:
        try:
            from quarry.core import ingest

            return frozenset(ingest.SUPPORTED_EXTENSIONS)
        except Exception:  # noqa: BLE001
            return DEFAULT_EXTENSIONS

    def file_dialog_filter(self) -> str:
        try:
            from quarry.core import ingest

            return str(ingest.file_dialog_filter())
        except Exception:  # noqa: BLE001
            return super().file_dialog_filter()

    def discover(self, inputs: list[Path], recursive: bool = True) -> list[Path]:
        try:
            from quarry.core import ingest

            return list(ingest.discover(inputs, recursive=recursive))
        except Exception:  # noqa: BLE001
            return _discover_fallback(inputs, recursive, self.supported_extensions())

    def page_count(self, path: Path) -> int:
        try:
            from quarry.core import ingest

            return int(ingest.page_count(path))
        except Exception:  # noqa: BLE001
            return 1

    def render_page(self, path: Path, index: int = 0, max_side: int = 1600) -> QImage:
        if path.suffix.lower() == ".pdf":
            return render_pdf_page(path, index, max_side)
        img = load_qimage(path, max_side) if index == 0 else QImage()
        if img.isNull():
            try:
                from quarry.core import ingest
                from quarry.core.pipeline_types import PdfMode

                for page in ingest.load(path, PdfMode.OCR, dpi=150):
                    if page.index == index:
                        q = bgr_to_qimage(page.image)
                        return q.scaled(max_side, max_side, Qt.AspectRatioMode.KeepAspectRatio,
                                        Qt.TransformationMode.SmoothTransformation)
            except Exception:  # noqa: BLE001
                return QImage()
        return img

    def enhance_preview(self, image: QImage, options: EnhanceOptions) -> QImage:
        try:
            from quarry.core import enhance

            return bgr_to_qimage(enhance.apply(qimage_to_bgr(image), options))
        except Exception:  # noqa: BLE001
            return image

    def quality_hints(self, image: QImage) -> list[str]:
        try:
            from quarry.core import enhance

            return list(enhance.quality_score(qimage_to_bgr(image)).hints)
        except Exception:  # noqa: BLE001
            return []

    # -- jobs --------------------------------------------------------------------------------
    def run_job(self, spec: JobSpec, on_progress: ProgressFn | None,
                cancel: CancelToken | None,
                gate: GateFn | None = None) -> list[ExtractionResult]:
        from quarry.core import pipeline

        lib = self._lib() if spec.save_to_library else None
        outcome = pipeline.run_job_detailed(spec, on_progress, cancel, library=lib, gate=gate)
        if not outcome.results and outcome.failures:
            raise RuntimeError(outcome.failures[0].error)
        if outcome.export_errors:
            for r in outcome.results:
                r.warnings.extend(f"Export: {e}" for e in outcome.export_errors)
        return list(outcome.results)

    # -- export ------------------------------------------------------------------------------
    def export_formats(self) -> list[FormatInfo]:
        return core_formats()

    def export(self, results: list[ExtractionResult], target: ExportTarget) -> list[Path]:
        from quarry.core import export

        opts = dict(target.options)
        if is_classic(target):
            opts.pop("style", None)
            opts["preset"] = "classic"
        return list(export.write_many(results, ExportTarget(target.format, target.path, opts)))

    # -- library -----------------------------------------------------------------------------
    def _lib(self) -> Any:
        with self._lib_lock:
            if self._library is None:
                from quarry.core.library import Library

                self._library = Library(self._db_path)
            return self._library

    def library_list(self, limit: int = 500, offset: int = 0,
                     entity_kind: str | None = None) -> list[LibraryEntry]:
        try:
            rows = self._lib().list_documents(limit=limit, offset=offset,
                                              entity_kind=entity_kind or None)
        except Exception:  # noqa: BLE001
            return []
        return [_entry_from_summary(s) for s in rows]

    def library_search(self, query: str, limit: int = 100,
                       entity_kind: str | None = None) -> list[LibraryEntry]:
        if not query.strip():
            return self.library_list(limit, entity_kind=entity_kind)
        lib = self._lib()
        try:
            hits = lib.search(query, limit=limit * 3, entity_kind=entity_kind or None,
                              highlight=(_HL_OPEN, _HL_CLOSE))
        except Exception:  # noqa: BLE001
            return []
        out: list[LibraryEntry] = []
        seen: set[str] = set()
        for h in hits:
            if h.doc_id in seen:
                continue
            seen.add(h.doc_id)
            s = lib.summary(h.doc_id)
            if s is None:
                continue
            e = _entry_from_summary(s)
            e.snippet, e.page = highlight_html(h.snippet), h.page
            out.append(e)
            if len(out) >= limit:
                break
        return out

    def library_get(self, doc_id: str) -> ExtractionResult | None:
        try:
            return self._lib().get(doc_id)
        except Exception:  # noqa: BLE001
            return None

    def library_add(self, result: ExtractionResult) -> str:
        return str(self._lib().add(result))

    def library_delete(self, doc_id: str) -> bool:
        return bool(self._lib().delete(doc_id))

    def library_set_tags(self, doc_id: str, tags: list[str]) -> None:
        self._lib().update(doc_id, tags=[t for t in tags if t != FAVORITE_TAG])

    def library_set_favorite(self, doc_id: str, favorite: bool) -> None:
        self._lib().set_favorite(doc_id, favorite)

    def library_thumbnail(self, doc_id: str, page: int = 0) -> QImage:
        try:
            png = self._lib().get_thumbnail(doc_id, page)
        except Exception:  # noqa: BLE001
            return QImage()
        if not png:
            return QImage()
        img = QImage()
        img.loadFromData(QByteArray(bytes(png)), "PNG")
        return img

    def library_vacuum(self) -> None:
        self._lib().vacuum()

    def library_backup(self, dest: Path) -> Path:
        return Path(self._lib().backup(dest))

    def library_clear(self) -> None:
        lib = self._lib()
        while True:
            rows = lib.list_documents(limit=500)
            if not rows:
                break
            for s in rows:
                lib.delete(s.doc_id)

    # -- misc --------------------------------------------------------------------------------
    def diagnostics(self) -> dict[str, str]:
        info = _base_diagnostics(self)
        with contextlib.suppress(Exception):
            st = self._lib().stats()
            info["Library"] = (f"{st.documents} documents, {st.pages} pages, "
                               f"FTS {'on' if st.fts_enabled else 'off'}, "
                               f"{st.db_size_bytes // 1024} KB")
        return info

    def close(self) -> None:
        with self._lib_lock:
            if self._library is not None:
                with contextlib.suppress(Exception):
                    self._library.close()
                self._library = None


def _base_diagnostics(svc: Services) -> dict[str, str]:
    import sys

    import PySide6

    from quarry import __version__ as qv

    info: dict[str, str] = {
        "Quarry": str(qv),
        "Python": sys.version.split()[0],
        "PySide6": PySide6.__version__,
        "OS": ("Windows" if platform.IS_WINDOWS else "macOS" if platform.IS_MAC else "Linux")
        + f" ({sys.platform})",
        "Frozen": str(platform.is_frozen()),
        "Services": "simulated" if svc.is_fake else "core",
        "Data folder": str(settings.data_dir()),
        "Settings file": str(settings.settings_path()),
    }
    try:
        st = svc.tesseract_status()
        info["Tesseract"] = st.path or "not found"
        if st.version:
            info["Tesseract version"] = st.version
        if st.languages:
            info["Tesseract languages"] = ", ".join(st.languages)
    except Exception as exc:  # noqa: BLE001
        info["Tesseract"] = f"error: {exc}"
    try:
        for e in svc.engines():
            info[f"Engine {e.name}"] = "available" if e.available else f"unavailable ({e.reason})"
    except Exception as exc:  # noqa: BLE001
        info["Engines"] = f"error: {exc}"
    for mod in ("pymupdf", "cv2", "numpy", "rapidocr_onnxruntime"):
        try:
            m = __import__(mod)
            info[mod] = str(getattr(m, "__version__", getattr(m, "VersionBind", "installed")))
        except Exception:  # noqa: BLE001
            info[mod] = "missing"
    return info


def create_services(fake: bool | None = None) -> Services:
    """``QUARRY_FAKE_SERVICES=1`` (or ``fake=True``) selects the simulated backend."""
    if fake is None:
        fake = os.environ.get("QUARRY_FAKE_SERVICES", "").strip().lower() in ("1", "true", "yes")
    if fake:
        from quarry.ui.services_fake import FakeServices

        return FakeServices()
    return RealServices()
