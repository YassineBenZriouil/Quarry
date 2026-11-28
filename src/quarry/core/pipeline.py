"""Pipeline: orchestrates ingest -> quality hints -> enhance -> OCR (or PDF text layer) ->
layout order / tables -> entities -> library -> export for a :class:`JobSpec`.

Contract (docs/architecture.md §5)::

    run_job(spec, on_progress=None, cancel=None) -> list[ExtractionResult]
    process_page(page, spec, engine=None) -> Page

Extras used by the CLI and the UI:

* :func:`run_job_detailed` — same as ``run_job`` plus keyword options (``max_workers``,
  ``use_cache``, ``library``, ``gate``) and returns a :class:`JobOutcome` (results,
  per-file failures, exported paths, library doc ids, timings).
* :class:`JobQueue` — Qt-free multi-job queue with pause/resume/cancel/reorder/retry.

Semantics:

* **Synchronous.** ``on_progress`` is always invoked on the *calling* thread, even with
  ``max_workers > 1`` (worker threads post events to a queue the caller drains).
  ``ProgressEvent.fraction`` is monotonic over the whole job, weighted by page counts.
* **Cancellation** is checked between pages (and between files); it raises
  :class:`JobCancelled` after emitting ``ProgressEvent(status=CANCELLED)``. The partial
  :class:`JobOutcome` is attached to the exception as ``exc.outcome``. Files already
  saved to the library stay there; exports are not written for a cancelled job.
* **Per-file isolation.** An exception while processing one file emits
  ``ProgressEvent(status=FAILED, error=..., file=...)``; the file is absent from the
  returned results and listed in ``JobOutcome.failures``. The job continues and ends with
  ``ProgressEvent(fraction=1.0, status=DONE)``.
* **Deterministic order**: results follow the order of ``ingest.discover`` regardless of
  which worker finishes first.
* **Coordinates**: OCR runs on the enhanced image; boxes are mapped back to the ingested
  page raster using the enhance report's ``rotation`` (degrees, *clockwise*, applied to
  the ingested image before OCR) and the actual image sizes (covers ``scale``). Small
  deskew angles are not undone (boxes are within a few pixels for typical skew).
* **Optional stages degrade gracefully**: if ``enhance``, ``layout`` or ``extract`` is
  not importable/implemented, the stage is skipped with a warning; an *exception inside*
  a stage on one page becomes a page warning. ``ingest`` and the OCR engine are required.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import json
import queue
import threading
import time
import traceback
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING, Any

from quarry.core.engines import registry
from quarry.core.engines.base import OcrEngine
from quarry.core.models import (
    SCHEMA_VERSION,
    BBox,
    Block,
    Document,
    DocumentKind,
    Entity,
    ExtractionResult,
    Line,
    Page,
    PageImage,
    Table,
    Word,
    utcnow,
)
from quarry.core.pipeline_types import (
    CancelToken,
    JobCancelled,
    JobSpec,
    JobStatus,
    PdfMode,
    ProgressCallback,
    ProgressEvent,
)

if TYPE_CHECKING:
    import numpy as np

    from quarry.core.library import Library

__all__ = [
    "run_job",
    "run_job_detailed",
    "process_page",
    "options_key",
    "quality_hints",
    "expand_inputs",
    "FileFailure",
    "JobOutcome",
    "ResultCache",
    "RESULT_CACHE",
    "JobQueue",
    "JobItem",
    "QueueEvent",
    "QueueEventKind",
]

TEXT_LAYER_ENGINE = "text-layer"


def _quarry_version() -> str:
    try:
        from quarry import __version__

        return __version__
    except Exception:  # pragma: no cover
        return "?"


# =========================================================================== stage access


def _stage(module: str) -> ModuleType | None:
    """Import a stage module lazily (so tests/fakes in ``sys.modules`` are honoured)."""
    try:
        return importlib.import_module(module)
    except ImportError:
        return None


def _stage_fn(module: str, name: str) -> Callable[..., Any] | None:
    mod = _stage(module)
    fn = getattr(mod, name, None) if mod is not None else None
    return fn if callable(fn) else None


def _require(module: str, name: str) -> Callable[..., Any]:
    fn = _stage_fn(module, name)
    if fn is None:
        raise RuntimeError(f"{module}.{name} is not available (stage not implemented)")
    return fn


# =========================================================================== results


@dataclass(slots=True)
class FileFailure:
    """One input file that could not be processed."""

    path: str
    error: str
    traceback: str | None = None

    def to_dict(self) -> dict[str, str]:
        return {"file": self.path, "error": self.error}


@dataclass(slots=True)
class JobOutcome:
    """Everything :func:`run_job_detailed` produced."""

    job_id: str
    files: list[Path] = field(default_factory=list)
    results: list[ExtractionResult] = field(default_factory=list)
    failures: list[FileFailure] = field(default_factory=list)
    exported: list[Path] = field(default_factory=list)
    export_errors: list[str] = field(default_factory=list)
    doc_ids: list[str] = field(default_factory=list)  # library ids, same order as results
    cached: list[str] = field(default_factory=list)  # source paths served from the cache
    warnings: list[str] = field(default_factory=list)  # job-level (missing inputs, ...)
    status: JobStatus = JobStatus.RUNNING
    elapsed_ms: float = 0.0
    started_at: datetime = field(default_factory=utcnow)
    finished_at: datetime | None = None

    @property
    def page_count(self) -> int:
        return sum(r.document.page_count for r in self.results)

    @property
    def ok(self) -> bool:
        return self.status == JobStatus.DONE and not self.failures and not self.export_errors


# =========================================================================== cache


def options_key(spec: JobSpec) -> str:
    """Stable hash of every option that influences a file's result (not inputs/exports)."""
    payload = {
        "engine": spec.engine,
        "ocr": spec.ocr.to_dict(),
        "enhance": spec.enhance.to_dict(),
        "pdf_mode": spec.pdf_mode.value,
        "detect_tables": spec.detect_tables,
        "extract_entities": spec.extract_entities,
        "schema": SCHEMA_VERSION,
        "quarry": _quarry_version(),
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


class ResultCache:
    """Thread-safe in-memory LRU of results keyed by ``(sha256, options_key)``."""

    def __init__(self, max_entries: int = 32) -> None:
        self.max_entries = max_entries
        self._data: OrderedDict[tuple[str, str], dict[str, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, sha256: str, key: str) -> ExtractionResult | None:
        with self._lock:
            d = self._data.get((sha256, key))
            if d is None:
                return None
            self._data.move_to_end((sha256, key))
        return ExtractionResult.from_dict(d)  # fresh copy every time

    def put(self, sha256: str, key: str, result: ExtractionResult) -> None:
        if not sha256:
            return
        d = result.to_dict()
        with self._lock:
            self._data[(sha256, key)] = d
            self._data.move_to_end((sha256, key))
            while len(self._data) > self.max_entries:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        return len(self._data)


RESULT_CACHE = ResultCache()


# =========================================================================== quality hints


def quality_hints(image: np.ndarray, dpi: int = 300) -> list[str]:
    """Cheap heuristics that predict poor OCR (shown as page warnings, never fatal)."""
    import cv2
    import numpy as np

    hints: list[str] = []
    if image is None or image.size == 0:
        return ["empty page image"]
    h, w = image.shape[:2]
    if min(h, w) < 300:
        hints.append(f"low resolution ({w}x{h} px): OCR may be inaccurate")
    if dpi and dpi < 150:
        hints.append(f"low dpi ({dpi}): consider rescanning at 300 dpi")
    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    scale = min(1.0, 1200.0 / max(h, w))
    if scale < 1.0:
        gray = cv2.resize(gray, (max(1, int(w * scale)), max(1, int(h * scale))))
    std = float(np.std(gray))
    if std < 1.0:
        hints.append("page looks blank")
        return hints
    if std < 20.0:
        hints.append("low contrast: try the 'receipt' or 'photo' enhance preset")
    if float(cv2.Laplacian(gray, cv2.CV_64F).var()) < 40.0:
        hints.append("image looks blurry")
    return hints


# =========================================================================== coordinates


class _CoordMap:
    """Maps boxes from the OCR image (rotated clockwise by ``rotation`` then resized to
    ``enh_w x enh_h``) back to the ingested page (``orig_w x orig_h``)."""

    def __init__(self, orig_w: int, orig_h: int, rotation: int, enh_w: int, enh_h: int) -> None:
        self.w, self.h = float(orig_w), float(orig_h)
        self.rot = int(rotation) % 360
        if self.rot not in (0, 90, 180, 270):
            self.rot = 0
        rw, rh = (orig_w, orig_h) if self.rot in (0, 180) else (orig_h, orig_w)
        self.sx = rw / enh_w if enh_w else 1.0
        self.sy = rh / enh_h if enh_h else 1.0

    @property
    def identity(self) -> bool:
        return self.rot == 0 and abs(self.sx - 1) < 1e-9 and abs(self.sy - 1) < 1e-9

    def point(self, x: float, y: float) -> tuple[float, float]:
        x, y = x * self.sx, y * self.sy
        if self.rot == 90:
            x, y = y, self.h - x
        elif self.rot == 180:
            x, y = self.w - x, self.h - y
        elif self.rot == 270:
            x, y = self.w - y, x
        return x, y

    def bbox(self, b: BBox | None) -> BBox | None:
        if b is None or self.identity:
            return b
        xa, ya = self.point(b.x0, b.y0)
        xb, yb = self.point(b.x1, b.y1)
        clamp_x = lambda v: min(max(v, 0.0), self.w)  # noqa: E731
        clamp_y = lambda v: min(max(v, 0.0), self.h)  # noqa: E731
        return BBox(
            clamp_x(min(xa, xb)), clamp_y(min(ya, yb)), clamp_x(max(xa, xb)), clamp_y(max(ya, yb))
        )

    def word(self, w: Word) -> Word:
        return replace(w, bbox=self.bbox(w.bbox))

    def line(self, ln: Line) -> Line:
        return replace(ln, bbox=self.bbox(ln.bbox), words=[self.word(w) for w in ln.words])

    def block(self, b: Block) -> Block:
        return replace(b, bbox=self.bbox(b.bbox), lines=[self.line(ln) for ln in b.lines])

    def table(self, t: Table) -> Table:
        return replace(
            t,
            bbox=self.bbox(t.bbox),
            cells=[replace(c, bbox=self.bbox(c.bbox)) for c in t.cells],
        )


# =========================================================================== page


def _uses_text_layer(page: PageImage, spec: JobSpec) -> bool:
    return page.text_layer is not None and spec.pdf_mode != PdfMode.OCR


def _needs_ocr(page: PageImage, spec: JobSpec) -> bool:
    if _uses_text_layer(page, spec):
        return False
    return not (page.kind == DocumentKind.PDF and spec.pdf_mode == PdfMode.TEXT_LAYER)


def _timed(timings: dict[str, float] | None, key: str, t0: float) -> None:
    if timings is not None:
        timings[key] = timings.get(key, 0.0) + (time.perf_counter() - t0) * 1000.0


def _layout(
    image: np.ndarray,
    blocks: list[Block],
    width: int,
    spec: JobSpec,
    warnings: list[str],
    timings: dict[str, float] | None,
) -> tuple[list[Block], list[Table]]:
    t0 = time.perf_counter()
    sort_blocks = _stage_fn("quarry.core.layout.order", "sort_blocks")
    if sort_blocks is not None and blocks:
        try:
            blocks = list(sort_blocks(blocks, width))
        except Exception as exc:
            warnings.append(f"reading order failed: {exc}")
    _timed(timings, "layout", t0)
    tables: list[Table] = []
    if spec.detect_tables:
        t0 = time.perf_counter()
        detect = _stage_fn("quarry.core.layout.tables", "detect")
        if detect is None:
            warnings.append("table detection unavailable (layout.tables not installed)")
        else:
            try:
                tables = list(detect(image, blocks))
            except Exception as exc:
                warnings.append(f"table detection failed: {exc}")
        _timed(timings, "tables", t0)
    return blocks, tables


def _derule(
    image: np.ndarray,
    spec: JobSpec,
    warnings: list[str],
    timings: dict[str, float] | None,
) -> np.ndarray:
    """Return the image OCR should run on: with table rules painted out when table
    detection is on (OCR engines misread text boxed by grid lines). Table detection keeps
    using the original ``image``; coordinates are identical."""
    if not spec.detect_tables:
        return image
    remove_rules = _stage_fn("quarry.core.layout.tables", "remove_rules")
    if remove_rules is None:
        return image
    t0 = time.perf_counter()
    try:
        cleaned = remove_rules(image)
    except Exception as exc:
        warnings.append(f"rule removal failed, OCR ran with table lines: {exc}")
        return image
    finally:
        _timed(timings, "derule", t0)
    if cleaned is None or getattr(cleaned, "shape", None) != image.shape:
        return image
    return cleaned


def process_page(
    page: PageImage,
    spec: JobSpec,
    engine: OcrEngine | None = None,
    *,
    timings: dict[str, float] | None = None,
) -> Page:
    """Turn one ingested page into a :class:`Page` (text layer or enhance + OCR, then
    reading order and tables). ``engine`` is resolved from the registry when OCR is
    needed and none is given. Stage timings (ms) are accumulated into ``timings``."""
    t_start = time.perf_counter()
    warnings: list[str] = []
    rotation = 0
    languages: list[str] = []

    if _uses_text_layer(page, spec):
        engine_name = TEXT_LAYER_ENGINE
        blocks, tables = _layout(
            page.image, list(page.text_layer or []), page.width, spec, warnings, timings
        )
    elif not _needs_ocr(page, spec):
        engine_name = TEXT_LAYER_ENGINE
        blocks, tables = [], []
        warnings.append("page has no usable text layer and pdf_mode is text-layer (OCR off)")
    else:
        warnings.extend(quality_hints(page.image, page.dpi))
        if engine is None:
            engine = registry.resolve(spec.engine, handwriting=spec.ocr.handwriting)
        engine_name = engine.name
        languages = list(spec.ocr.languages)

        t0 = time.perf_counter()
        work = page.image
        apply_with_report = _stage_fn("quarry.core.enhance", "apply_with_report")
        if apply_with_report is None:
            if spec.enhance.preset.value != "none":
                warnings.append("image enhancement unavailable; OCR ran on the raw image")
        else:
            try:
                work, report = apply_with_report(page.image, spec.enhance)
                rotation = int(getattr(report, "rotation", 0) or 0) % 360
            except Exception as exc:
                warnings.append(f"enhancement failed, using the raw image: {exc}")
                work, rotation = page.image, 0
        _timed(timings, "enhance", t0)

        enh_h, enh_w = int(work.shape[0]), int(work.shape[1])
        cmap = _CoordMap(page.width, page.height, rotation, enh_w, enh_h)
        eff_dpi = max(1, round(page.dpi / max(cmap.sx, cmap.sy, 1e-6)))
        opts = replace(spec.ocr, dpi=eff_dpi)

        ocr_input = _derule(work, spec, warnings, timings)
        t0 = time.perf_counter()
        raw_blocks = list(engine.recognize(ocr_input, opts))
        _timed(timings, "ocr", t0)

        if work is not page.image and not any(b.text.strip() for b in raw_blocks):
            # Enhancement can push a page below the engine's text detection (e.g. a
            # textured photo background classified as a picture). Retry on the page as
            # ingested before giving up; its boxes need no coordinate mapping.
            t0 = time.perf_counter()
            retry_opts = replace(spec.ocr, dpi=page.dpi)
            retry = list(engine.recognize(_derule(page.image, spec, warnings, None), retry_opts))
            _timed(timings, "ocr", t0)
            if any(b.text.strip() for b in retry):
                warnings.append("no text found on the enhanced image; OCR used the original")
                work, raw_blocks, rotation = page.image, retry, 0
                enh_h, enh_w = int(work.shape[0]), int(work.shape[1])
                cmap = _CoordMap(page.width, page.height, 0, enh_w, enh_h)

        blocks, tables = _layout(work, raw_blocks, enh_w, spec, warnings, timings)
        if not cmap.identity:
            blocks = [cmap.block(b) for b in blocks]
            tables = [cmap.table(t) for t in tables]

    return Page(
        index=page.index,
        width=page.width,
        height=page.height,
        dpi=page.dpi,
        blocks=blocks,
        tables=tables,
        languages=languages,
        engine=engine_name,
        elapsed_ms=(time.perf_counter() - t_start) * 1000.0,
        text_layer_used=_uses_text_layer(page, spec),
        rotation=rotation,
        warnings=warnings,
    )


# =========================================================================== inputs


def expand_inputs(inputs: Iterable[Path], recursive: bool = False) -> tuple[list[Path], list[str]]:
    """Resolve files/folders to supported files via ``ingest.discover`` (sorted, deduped).
    Missing paths are reported in the second element instead of raising."""
    present: list[Path] = []
    missing: list[Path] = []
    for raw in inputs:
        p = Path(raw)
        if p.exists():
            present.append(p)
        else:
            missing.append(p)
    discover = _require("quarry.core.ingest", "discover")
    files = list(discover(present, recursive)) if present else []
    return [Path(f) for f in files], [f"input not found: {m}" for m in missing]


# =========================================================================== progress


class _Progress:
    """Computes monotonic, page-weighted job fractions. Only touched by the caller thread."""

    def __init__(self, job_id: str, cb: ProgressCallback | None, weights: list[int]) -> None:
        self.job_id = job_id
        self.cb = cb
        self.weights = [max(1, w) for w in weights]
        self.total = float(sum(self.weights)) or 1.0
        self.done = [0.0] * len(weights)
        self.pages_done = [0] * len(weights)
        self.last = 0.0

    def fraction(self) -> float:
        f = sum(w * d for w, d in zip(self.weights, self.done, strict=True)) / self.total
        self.last = max(self.last, min(f, 0.999))
        return self.last

    def emit(self, **kw: Any) -> None:
        if self.cb is None:
            return
        fraction = kw.pop("fraction", None)
        self.cb(
            ProgressEvent(
                job_id=self.job_id,
                fraction=self.fraction() if fraction is None else fraction,
                **kw,
            )
        )

    def handle(self, msg: tuple[Any, ...]) -> None:
        kind = msg[0]
        if kind == "start":
            _, i, path = msg
            self.emit(message=f"Processing {Path(path).name}", file=path)
        elif kind == "page":
            _, i, path, page_idx, page_count = msg
            self.pages_done[i] += 1
            self.done[i] = max(self.done[i], min(1.0, self.pages_done[i] / max(1, page_count)))
            self.emit(
                message=f"{Path(path).name}: page {self.pages_done[i]}/{page_count}",
                file=path,
                page=page_idx,
                page_count=page_count,
            )
        elif kind == "done":
            _, i, path, cached = msg
            self.done[i] = 1.0
            self.emit(
                message=f"Finished {Path(path).name}" + (" (cached)" if cached else ""), file=path
            )
        elif kind == "fail":
            _, i, path, error = msg
            self.done[i] = 1.0
            self.emit(
                message=f"Failed {Path(path).name}: {error}",
                file=path,
                status=JobStatus.FAILED,
                error=error,
            )
        elif kind == "info":
            _, text, error = msg
            self.emit(message=text, error=error)


# =========================================================================== job


class _EngineHolder:
    """Resolves the OCR engine once per job, lazily (text-layer-only jobs need none)."""

    def __init__(self, spec: JobSpec) -> None:
        self.spec = spec
        self._engine: OcrEngine | None = None
        self._error: Exception | None = None
        self._lock = threading.Lock()

    def get(self) -> OcrEngine:
        with self._lock:
            if self._engine is None and self._error is None:
                try:
                    self._engine = registry.resolve(
                        self.spec.engine, handwriting=self.spec.ocr.handwriting
                    )
                except Exception as exc:
                    self._error = exc
            if self._error is not None:
                raise self._error
            assert self._engine is not None
            return self._engine


@dataclass(slots=True)
class _Ctx:
    spec: JobSpec
    cancel: CancelToken
    gate: Callable[[], None] | None
    post: Callable[[tuple[Any, ...]], None]
    engines: _EngineHolder
    key: str
    use_cache: bool
    cache: ResultCache
    library: Library | None


def _checkpoint(ctx: _Ctx) -> None:
    if ctx.gate is not None:
        ctx.gate()
    ctx.cancel.raise_if_cancelled()


def _process_file(i: int, path: Path, ctx: _Ctx) -> tuple[ExtractionResult, str | None, bool]:
    """Process one file -> (result, library doc id or None, served_from_cache)."""
    spec = ctx.spec
    t_file = time.perf_counter()
    _checkpoint(ctx)
    ctx.post(("start", i, str(path)))
    ingest = _stage("quarry.core.ingest")
    sha256_file = _require("quarry.core.ingest", "sha256_file")
    load = _require("quarry.core.ingest", "load")
    sha = str(sha256_file(path))

    if ctx.use_cache:
        cached = ctx.cache.get(sha, ctx.key)
        from_library = False
        if cached is None and ctx.library is not None:
            cached = ctx.library.find_cached(sha, ctx.key)
            from_library = cached is not None
        if cached is not None:
            cached.document.source_path = str(path)
            doc_id = None
            if ctx.library is not None:
                doc_id = cached.document.id if from_library else _save(ctx, cached, None)
            ctx.post(("done", i, str(path), True))
            return cached, doc_id, True

    timings: dict[str, float] = {}
    pages: list[Page] = []
    thumbs: dict[int, bytes | None] = {}
    kind: DocumentKind | None = None
    file_warnings: list[str] = []
    make_thumb = None
    if ctx.library is not None:
        from quarry.core.library import make_thumbnail as make_thumb

    t0 = time.perf_counter()
    gen = load(path, spec.pdf_mode, dpi=spec.ocr.dpi, cancel=ctx.cancel)
    with contextlib.closing(gen) if hasattr(gen, "close") else contextlib.nullcontext(gen):
        it: Iterator[PageImage] = iter(gen)
        while True:
            _checkpoint(ctx)
            t0 = time.perf_counter()
            try:
                pimg = next(it)
            except StopIteration:
                break
            _timed(timings, "ingest", t0)
            kind = kind or pimg.kind
            engine = ctx.engines.get() if _needs_ocr(pimg, spec) else None
            page = process_page(pimg, spec, engine, timings=timings)
            pages.append(page)
            if make_thumb is not None:
                try:
                    thumbs[page.index] = make_thumb(pimg.image)
                except Exception as exc:  # thumbnails are cosmetic
                    file_warnings.append(f"thumbnail failed for page {page.index + 1}: {exc}")
            ctx.post(("page", i, str(path), page.index, max(1, int(pimg.page_count))))
            del pimg
    _checkpoint(ctx)

    if kind is None:
        detect_kind = getattr(ingest, "detect_kind", None)
        kind = detect_kind(path) if callable(detect_kind) else DocumentKind.IMAGE
        file_warnings.append("file has no pages")
    try:
        size = path.stat().st_size
    except OSError:
        size = 0
    engines_used = sorted({p.engine for p in pages if p.engine})
    doc = Document(
        source_path=str(path),
        kind=DocumentKind(kind),
        pages=pages,
        sha256=sha,
        metadata={
            "file_name": path.name,
            "file_size": size,
            "engines": engines_used,
            "options_key": ctx.key,
            "job_id": spec.job_id,
            "quarry_version": _quarry_version(),
        },
    )

    entities: list[Entity] = []
    if spec.extract_entities:
        t0 = time.perf_counter()
        extract = _stage_fn("quarry.core.extract", "entities")
        if extract is None:
            file_warnings.append("entity extraction unavailable (extract not installed)")
        else:
            try:
                entities = list(extract(doc))
            except Exception as exc:
                file_warnings.append(f"entity extraction failed: {exc}")
        _timed(timings, "entities", t0)

    doc.metadata["timings_ms"] = {k: round(v, 2) for k, v in sorted(timings.items())}
    result = ExtractionResult(
        document=doc,
        entities=entities,
        warnings=file_warnings,
        elapsed_ms=(time.perf_counter() - t_file) * 1000.0,
    )
    if ctx.use_cache:
        ctx.cache.put(sha, ctx.key, result)
    doc_id = _save(ctx, result, thumbs) if ctx.library is not None else None
    ctx.post(("done", i, str(path), False))
    return result, doc_id, False


def _save(
    ctx: _Ctx, result: ExtractionResult, thumbs: dict[int, bytes | None] | None
) -> str | None:
    assert ctx.library is not None
    try:
        return ctx.library.add(
            result, thumbnails=thumbs, options_key=ctx.key, job_id=ctx.spec.job_id
        )
    except Exception as exc:
        result.warnings.append(f"could not save to library: {exc}")
        return None


def run_job(
    spec: JobSpec,
    on_progress: ProgressCallback | None = None,
    cancel: CancelToken | None = None,
) -> list[ExtractionResult]:
    """Run a job; return one result per successfully processed file (input order).
    See the module docstring for progress/cancellation/error semantics."""
    return run_job_detailed(spec, on_progress, cancel).results


def run_job_detailed(
    spec: JobSpec,
    on_progress: ProgressCallback | None = None,
    cancel: CancelToken | None = None,
    *,
    max_workers: int = 1,
    use_cache: bool = False,
    cache: ResultCache | None = None,
    library: Library | None = None,
    gate: Callable[[], None] | None = None,
) -> JobOutcome:
    """Run a job and return a :class:`JobOutcome`.

    * ``max_workers`` — files processed in parallel (thread pool; output order is kept).
    * ``use_cache`` — reuse results for identical content + options (``cache``, default
      the process-wide :data:`RESULT_CACHE`, then ``library.find_cached``).
    * ``library`` — Library to save into when ``spec.save_to_library``; if None a
      default ``Library()`` is opened (and closed) for the job. The job is recorded in
      the library's job history.
    * ``gate`` — called in the worker between pages; may block (pause) and may raise
      :class:`JobCancelled`. Used by :class:`JobQueue` for pause/resume.
    """
    cancel = cancel or CancelToken()
    t_job = time.perf_counter()
    outcome = JobOutcome(job_id=spec.job_id)
    prog = _Progress(spec.job_id, on_progress, [])
    prog.emit(fraction=0.0, message="Discovering files", status=JobStatus.RUNNING)

    own_library = False
    lib: Library | None = None
    try:
        files, missing = expand_inputs(spec.inputs, spec.recursive)
        outcome.files = files
        outcome.warnings.extend(missing)
        for m in missing:
            outcome.failures.append(FileFailure(m.removeprefix("input not found: "), m))
            prog.emit(
                message=m,
                status=JobStatus.FAILED,
                error=m,
                file=m.removeprefix("input not found: "),
            )
        if spec.save_to_library:
            if library is None:
                from quarry.core.library import Library as _Library

                lib, own_library = _Library(), True
            else:
                lib = library
            with contextlib.suppress(Exception):
                lib.record_job(
                    spec.to_dict(), JobStatus.RUNNING.value, started_at=outcome.started_at
                )

        page_count = _stage_fn("quarry.core.ingest", "page_count")
        weights: list[int] = []
        for f in files:
            try:
                weights.append(int(page_count(f)) if page_count else 1)
            except Exception:
                weights.append(1)
        prog = _Progress(spec.job_id, on_progress, weights)
        prog.emit(fraction=0.0, message=f"Found {len(files)} file(s)")

        ctx = _Ctx(
            spec=spec,
            cancel=cancel,
            gate=gate,
            post=prog.handle,
            engines=_EngineHolder(spec),
            key=options_key(spec),
            use_cache=use_cache,
            cache=cache or RESULT_CACHE,
            library=lib,
        )
        slots: list[tuple[ExtractionResult, str | None, bool] | None] = [None] * len(files)
        if max_workers <= 1 or len(files) <= 1:
            _run_serial(files, ctx, slots, outcome, prog)
        else:
            _run_parallel(files, ctx, slots, outcome, prog, max_workers)

        for f, slot in zip(files, slots, strict=True):
            if slot is None:
                continue
            res, doc_id, was_cached = slot
            outcome.results.append(res)
            if doc_id:
                outcome.doc_ids.append(doc_id)
            if was_cached:
                outcome.cached.append(str(f))
        outcome.failures.sort(key=lambda fl: _order(fl.path, files))

        cancel.raise_if_cancelled()
        if outcome.results:
            _export(spec, outcome, prog)
        outcome.status = JobStatus.DONE
    except JobCancelled as exc:
        outcome.status = JobStatus.CANCELLED
        _finish(outcome, t_job, lib, own_library)
        prog.emit(message="Cancelled", status=JobStatus.CANCELLED)
        exc.outcome = outcome  # type: ignore[attr-defined]
        raise
    except Exception as exc:
        outcome.status = JobStatus.FAILED
        _finish(outcome, t_job, lib, own_library, error=f"{type(exc).__name__}: {exc}")
        prog.emit(message=f"Job failed: {exc}", status=JobStatus.FAILED, error=str(exc))
        raise
    _finish(outcome, t_job, lib, own_library)
    n_ok, n_bad = len(outcome.results), len(outcome.failures)
    msg = f"Done: {n_ok} file(s) processed" + (f", {n_bad} failed" if n_bad else "")
    prog.emit(fraction=1.0, message=msg, status=JobStatus.DONE)
    return outcome


def _order(path: str, files: list[Path]) -> int:
    for idx, f in enumerate(files):
        if str(f) == path:
            return idx
    return -1


def _fail(
    i: int,
    path: Path,
    exc: BaseException,
    outcome: JobOutcome,
    post: Callable[[tuple[Any, ...]], None],
) -> None:
    err = f"{type(exc).__name__}: {exc}"
    tb = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    outcome.failures.append(FileFailure(str(path), err, tb))
    post(("fail", i, str(path), err))


def _run_serial(
    files: list[Path], ctx: _Ctx, slots: list[Any], outcome: JobOutcome, prog: _Progress
) -> None:
    for i, path in enumerate(files):
        ctx.cancel.raise_if_cancelled()
        try:
            slots[i] = _process_file(i, path, ctx)
        except JobCancelled:
            raise
        except Exception as exc:
            _fail(i, path, exc, outcome, prog.handle)


def _run_parallel(
    files: list[Path],
    ctx: _Ctx,
    slots: list[Any],
    outcome: JobOutcome,
    prog: _Progress,
    max_workers: int,
) -> None:
    events: queue.SimpleQueue[tuple[Any, ...]] = queue.SimpleQueue()
    wctx = replace(ctx, post=events.put)

    def drain() -> None:
        while True:
            try:
                prog.handle(events.get_nowait())
            except queue.Empty:
                return

    pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="quarry-job")
    futures: dict[Future[Any], tuple[int, Path]] = {}
    cancelled = False
    try:
        for i, path in enumerate(files):
            futures[pool.submit(_process_file, i, path, wctx)] = (i, path)
        pending = set(futures)
        while pending:
            done = {f for f in pending if f.done()}
            for fut in sorted(done, key=lambda f: futures[f][0]):
                pending.discard(fut)
                i, path = futures[fut]
                exc = fut.exception() if not fut.cancelled() else JobCancelled()
                if exc is None:
                    slots[i] = fut.result()
                elif isinstance(exc, JobCancelled):
                    cancelled = True
                else:
                    drain()  # keep this file's earlier page events before its failure
                    _fail(i, path, exc, outcome, events.put)
            drain()
            if ctx.cancel.cancelled:
                cancelled = True
                for fut in pending:
                    fut.cancel()
            if pending:
                with contextlib.suppress(queue.Empty):
                    prog.handle(events.get(timeout=0.05))
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
        drain()
    if cancelled:
        raise JobCancelled()


def _export(spec: JobSpec, outcome: JobOutcome, prog: _Progress) -> None:
    if not spec.exports:
        return
    write_many = _stage_fn("quarry.core.export", "write_many")
    for target in spec.exports:
        prog.emit(message=f"Exporting {target.format.value} to {target.path}")
        try:
            if write_many is None:
                raise RuntimeError("export module is not available")
            outcome.exported.extend(Path(p) for p in write_many(outcome.results, target))
        except Exception as exc:
            err = f"export {target.format.value} failed: {type(exc).__name__}: {exc}"
            outcome.export_errors.append(err)
            prog.emit(message=err, error=err)


def _finish(
    outcome: JobOutcome, t_job: float, lib: Library | None, own: bool, error: str | None = None
) -> None:
    outcome.elapsed_ms = (time.perf_counter() - t_job) * 1000.0
    outcome.finished_at = utcnow()
    if lib is None:
        return
    with contextlib.suppress(Exception):
        lib.update_job(
            outcome.job_id,
            status=outcome.status.value,
            finished_at=outcome.finished_at,
            elapsed_ms=outcome.elapsed_ms,
            error=error or ("; ".join(outcome.export_errors) or None),
            n_files=len(outcome.files),
            n_done=len(outcome.results),
            n_failed=len(outcome.failures),
            n_pages=outcome.page_count,
            doc_ids=outcome.doc_ids,
            failures=[f.to_dict() for f in outcome.failures],
        )
    if own:
        lib.close()


# =========================================================================== queue


class QueueEventKind(StrEnum):
    ADDED = "added"  # job appended (caller thread)
    REMOVED = "removed"  # job removed (caller thread)
    MOVED = "moved"  # order changed (caller thread)
    STARTED = "started"  # job began running (worker thread)
    PROGRESS = "progress"  # ProgressEvent from the running job (worker thread)
    FINISHED = "finished"  # job reached DONE/FAILED/CANCELLED (worker or caller thread)
    PAUSED = "paused"
    RESUMED = "resumed"
    CLEARED = "cleared"  # finished jobs removed
    IDLE = "idle"  # nothing left to run (worker thread)


@dataclass(slots=True)
class JobItem:
    """One job in a :class:`JobQueue`. ``JobQueue.items()`` returns copies (snapshots)."""

    spec: JobSpec
    status: JobStatus = JobStatus.QUEUED
    fraction: float = 0.0
    message: str = ""
    error: str | None = None
    outcome: JobOutcome | None = None
    attempts: int = 0
    created_at: datetime = field(default_factory=utcnow)
    started_at: datetime | None = None
    finished_at: datetime | None = None

    @property
    def job_id(self) -> str:
        return self.spec.job_id

    @property
    def results(self) -> list[ExtractionResult]:
        return self.outcome.results if self.outcome else []

    @property
    def failures(self) -> list[FileFailure]:
        return self.outcome.failures if self.outcome else []

    def snapshot(self) -> JobItem:
        return replace(self)


@dataclass(frozen=True, slots=True)
class QueueEvent:
    kind: QueueEventKind
    job_id: str | None = None
    item: JobItem | None = None  # snapshot at the time of the event
    progress: ProgressEvent | None = None


QueueCallback = Callable[[QueueEvent], None]
Runner = Callable[..., JobOutcome]


class JobQueue:
    """Qt-free queue running :class:`JobSpec` s one at a time on a background thread.

    * ``add(spec)``/``extend(specs)`` append; ``move(job_id, index)``, ``move_up``,
      ``move_down`` reorder queued jobs; ``remove(job_id)`` drops a non-running job.
    * ``pause()`` stops starting new jobs *and* pauses the running job between pages;
      ``resume()`` continues. ``cancel(job_id)``/``cancel_all()`` cancel queued or running
      jobs (a paused job is cancelled immediately).
    * ``retry(job_id)``: a FAILED/CANCELLED job is re-queued as is; a DONE job with failed
      files is re-queued as a *new* job containing only those files. ``retry_failed()``
      does this for every eligible job. ``clear_finished()`` drops final jobs.
    * ``subscribe(cb)`` registers a callback receiving :class:`QueueEvent`; it returns an
      unsubscribe function. Callbacks run on the queue's worker thread (STARTED, PROGRESS,
      FINISHED, IDLE) or on the thread that called the mutating method (ADDED, REMOVED,
      MOVED, PAUSED, RESUMED, CLEARED, FINISHED for a cancelled queued job). The UI should
      re-emit them as Qt signals (queued connection). Exceptions in callbacks are ignored.
    """

    def __init__(
        self,
        runner: Runner | None = None,
        *,
        max_workers: int = 1,
        use_cache: bool = False,
        library: Library | None = None,
        autostart: bool = True,
    ) -> None:
        self._runner: Runner = runner or run_job_detailed
        self._runner_kwargs: dict[str, Any] = {
            "max_workers": max_workers,
            "use_cache": use_cache,
            "library": library,
        }
        self._items: list[JobItem] = []
        self._tokens: dict[str, CancelToken] = {}
        self._subs: list[QueueCallback] = []
        self._cond = threading.Condition(threading.RLock())
        self._paused = False
        self._stopping = False
        self._running: str | None = None
        self._thread: threading.Thread | None = None
        self._autostart = autostart

    # ---------------------------------------------------------------- events

    def subscribe(self, callback: QueueCallback) -> Callable[[], None]:
        with self._cond:
            self._subs.append(callback)

        def unsubscribe() -> None:
            with self._cond:
                if callback in self._subs:
                    self._subs.remove(callback)

        return unsubscribe

    def _emit(
        self,
        kind: QueueEventKind,
        item: JobItem | None = None,
        progress: ProgressEvent | None = None,
    ) -> None:
        with self._cond:
            subs = list(self._subs)
            snap = item.snapshot() if item is not None else None
        ev = QueueEvent(kind, item.job_id if item else None, snap, progress)
        for cb in subs:
            with contextlib.suppress(Exception):
                cb(ev)

    # ---------------------------------------------------------------- inspection

    def items(self) -> list[JobItem]:
        with self._cond:
            return [it.snapshot() for it in self._items]

    def get(self, job_id: str) -> JobItem | None:
        with self._cond:
            it = self._find(job_id)
            return it.snapshot() if it else None

    @property
    def paused(self) -> bool:
        return self._paused

    @property
    def running_job_id(self) -> str | None:
        return self._running

    def _find(self, job_id: str) -> JobItem | None:
        return next((it for it in self._items if it.job_id == job_id), None)

    # ---------------------------------------------------------------- mutation

    def add(self, spec: JobSpec) -> str:
        with self._cond:
            if self._find(spec.job_id) is not None:
                raise ValueError(f"job {spec.job_id} is already queued")
            item = JobItem(spec=spec)
            self._items.append(item)
            self._cond.notify_all()
        self._emit(QueueEventKind.ADDED, item)
        if self._autostart:
            self.start()
        return spec.job_id

    def extend(self, specs: Iterable[JobSpec]) -> list[str]:
        return [self.add(s) for s in specs]

    def remove(self, job_id: str) -> bool:
        with self._cond:
            item = self._find(job_id)
            if item is None or item.status == JobStatus.RUNNING:
                return False
            self._items.remove(item)
        self._emit(QueueEventKind.REMOVED, item)
        return True

    def move(self, job_id: str, index: int) -> bool:
        """Move a job to position ``index`` in the list (clamped)."""
        with self._cond:
            item = self._find(job_id)
            if item is None:
                return False
            self._items.remove(item)
            index = max(0, min(index, len(self._items)))
            self._items.insert(index, item)
            self._cond.notify_all()
        self._emit(QueueEventKind.MOVED, item)
        return True

    def move_up(self, job_id: str) -> bool:
        with self._cond:
            item = self._find(job_id)
            idx = self._items.index(item) if item else -1
        return idx > 0 and self.move(job_id, idx - 1)

    def move_down(self, job_id: str) -> bool:
        with self._cond:
            item = self._find(job_id)
            idx = self._items.index(item) if item else -1
        return 0 <= idx < len(self._items) - 1 and self.move(job_id, idx + 1)

    def pause(self) -> None:
        with self._cond:
            if self._paused:
                return
            self._paused = True
        self._emit(QueueEventKind.PAUSED)

    def resume(self) -> None:
        with self._cond:
            if not self._paused:
                return
            self._paused = False
            self._cond.notify_all()
        self._emit(QueueEventKind.RESUMED)

    def cancel(self, job_id: str) -> bool:
        with self._cond:
            item = self._find(job_id)
            if item is None or item.status.is_final:
                return False
            if item.status == JobStatus.RUNNING:
                self._tokens[job_id].cancel()
                self._cond.notify_all()
                return True
            item.status = JobStatus.CANCELLED
            item.finished_at = utcnow()
            item.message = "Cancelled"
        self._emit(QueueEventKind.FINISHED, item)
        return True

    def cancel_all(self) -> None:
        for it in self.items():
            self.cancel(it.job_id)

    def retry(self, job_id: str) -> str | None:
        """Re-queue a failed/cancelled job, or a new job for a done job's failed files.
        Returns the queued job id, or None if there is nothing to retry."""
        with self._cond:
            item = self._find(job_id)
            if item is None or not item.status.is_final:
                return None
            if item.status in (JobStatus.FAILED, JobStatus.CANCELLED):
                item.status = JobStatus.QUEUED
                item.fraction, item.message, item.error = 0.0, "", None
                item.outcome, item.started_at, item.finished_at = None, None, None
                item.attempts += 1
                self._cond.notify_all()
                new_item = None
            else:
                failed = [Path(f.path) for f in item.failures]
                if not failed:
                    return None
                spec = JobSpec.from_dict({**item.spec.to_dict(), "job_id": None})
                spec.inputs, spec.recursive = failed, False
                new_item = JobItem(spec=spec, attempts=item.attempts + 1)
                self._items.append(new_item)
                self._cond.notify_all()
        if new_item is None:
            self._emit(QueueEventKind.ADDED, item)
            if self._autostart:
                self.start()
            return job_id
        self._emit(QueueEventKind.ADDED, new_item)
        if self._autostart:
            self.start()
        return new_item.job_id

    def retry_failed(self) -> list[str]:
        out: list[str] = []
        for it in self.items():
            if it.status in (JobStatus.FAILED, JobStatus.CANCELLED) or (
                it.status == JobStatus.DONE and it.failures
            ):
                jid = self.retry(it.job_id)
                if jid:
                    out.append(jid)
        return out

    def clear_finished(self) -> int:
        with self._cond:
            before = len(self._items)
            self._items = [it for it in self._items if not it.status.is_final]
            n = before - len(self._items)
        if n:
            self._emit(QueueEventKind.CLEARED)
        return n

    # ---------------------------------------------------------------- lifecycle

    def start(self) -> None:
        """Start the worker thread (idempotent)."""
        with self._cond:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stopping = False
            self._thread = threading.Thread(target=self._loop, name="quarry-job-queue", daemon=True)
            self._thread.start()

    def shutdown(self, wait: bool = True, *, cancel_running: bool = True) -> None:
        """Stop the worker after the current job (cancelled when ``cancel_running``)."""
        with self._cond:
            self._stopping = True
            if cancel_running and self._running:
                self._tokens[self._running].cancel()
            self._cond.notify_all()
            thread = self._thread
        if wait and thread is not None:
            thread.join()

    def wait(self, timeout: float | None = None) -> bool:
        """Block until no job is queued or running (or ``timeout``). True if idle."""
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            while self._running or (
                not self._paused and any(it.status == JobStatus.QUEUED for it in self._items)
            ):
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return False
                self._cond.wait(remaining if remaining is not None else 0.1)
            return True

    def _gate(self, token: CancelToken) -> None:
        with self._cond:
            while self._paused and not token.cancelled and not self._stopping:
                self._cond.wait(0.2)
        token.raise_if_cancelled()

    def _next(self) -> JobItem | None:
        with self._cond:
            while True:
                if self._stopping:
                    return None
                if not self._paused:
                    for it in self._items:
                        if it.status == JobStatus.QUEUED:
                            it.status = JobStatus.RUNNING
                            it.started_at = utcnow()
                            it.message = "Starting"
                            self._running = it.job_id
                            self._tokens[it.job_id] = CancelToken()
                            return it
                self._cond.wait(0.2)

    def _loop(self) -> None:
        was_busy = False
        while True:
            with self._cond:
                idle = self._running is None and not any(
                    it.status == JobStatus.QUEUED for it in self._items
                )
            if idle and was_busy:
                self._emit(QueueEventKind.IDLE)
                was_busy = False
            item = self._next()
            if item is None:
                return
            was_busy = True
            self._run_item(item)

    def _run_item(self, item: JobItem) -> None:
        token = self._tokens[item.job_id]
        self._emit(QueueEventKind.STARTED, item)

        def on_progress(ev: ProgressEvent) -> None:
            with self._cond:
                item.fraction = ev.fraction
                item.message = ev.message
            self._emit(QueueEventKind.PROGRESS, item, ev)

        status, error, outcome = JobStatus.DONE, None, None
        try:
            outcome = self._runner(
                item.spec,
                on_progress,
                token,
                gate=lambda: self._gate(token),
                **self._runner_kwargs,
            )
            if outcome.files and not outcome.results and outcome.failures:
                status, error = JobStatus.FAILED, "all files failed"
            elif outcome.export_errors and not outcome.exported:
                status, error = JobStatus.FAILED, "; ".join(outcome.export_errors)
        except JobCancelled as exc:
            status = JobStatus.CANCELLED
            outcome = getattr(exc, "outcome", None)
        except Exception as exc:
            status, error = JobStatus.FAILED, f"{type(exc).__name__}: {exc}"
        with self._cond:
            item.status, item.error, item.outcome = status, error, outcome
            item.finished_at = utcnow()
            if status == JobStatus.DONE:
                item.fraction = 1.0
            item.message = {
                JobStatus.DONE: "Done",
                JobStatus.FAILED: f"Failed: {error}",
                JobStatus.CANCELLED: "Cancelled",
            }[status]
            self._running = None
            self._tokens.pop(item.job_id, None)
            self._cond.notify_all()
        self._emit(QueueEventKind.FINISHED, item)
