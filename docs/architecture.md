# Quarry architecture

Quarry is a local-first desktop app that turns images and PDFs into searchable,
structured data: text with geometry, tables, entities, a full-text library and many
export formats. It is the 2.0 rewrite of the original `Main.py` Tkinter OCR script.

## 1. Layers

```
 ┌────────────────────────────┐   ┌──────────────────────────┐
 │  quarry.ui  (PySide6)      │   │  quarry.cli  (argparse)  │   front-ends
 │  quarry.app (QApplication) │   │  python -m quarry        │
 └─────────────┬──────────────┘   └────────────┬─────────────┘
               │  JobSpec / ProgressEvent / ExtractionResult
               ▼                                ▼
 ┌──────────────────────────────────────────────────────────────┐
 │ quarry.core.pipeline   run_job(spec, on_progress, cancel)     │   orchestration
 ├──────────┬──────────┬───────────┬──────────┬────────┬─────────┤
 │ ingest   │ enhance  │ engines   │ layout   │extract │ export  │   stages
 │ (PyMuPDF,│ (OpenCV) │ tesseract │ order,   │ regex, │ txt…pdf │
 │  OpenCV) │          │ rapidocr  │ tables   │ norm.  │         │
 │          │          │ trocr*    │          │        │         │
 ├──────────┴──────────┴───────────┴──────────┴────────┴─────────┤
 │ library (SQLite + FTS5)   settings (JSON)   platform (OS glue) │   services
 ├──────────────────────────────────────────────────────────────┤
 │ models.py · pipeline_types.py · engines/base.py                │   contracts
 └──────────────────────────────────────────────────────────────┘
```

Dependency rule: arrows only point down. `quarry.core` never imports `PySide6`,
`quarry.ui`, or `quarry.cli`. Stage modules import only contracts + `platform` +
`settings`, never each other (the pipeline wires them together). The one exception:
`layout.tables` may reuse `models` helpers, and `export` may read `models`/`pipeline_types`.

## 2. Module map and ownership

| Path | Owner | Status |
|---|---|---|
| `pyproject.toml`, `uv.lock`, `.gitignore` | foundation | done — **frozen**: do not add deps |
| `src/quarry/__init__.py`, `__main__.py` | foundation | done |
| `core/models.py` | foundation | done (contract) |
| `core/pipeline_types.py` | foundation | done (contract) |
| `core/engines/base.py`, `core/engines/registry.py` | foundation | done (contract) |
| `core/settings.py`, `core/platform.py` | foundation | done |
| `core/engines/tesseract.py`, `rapidocr.py`, `trocr.py` | engines agent | stub names pre-registered in `registry._LAZY` |
| `core/ingest/` | ingest agent | stub |
| `core/enhance/` | enhance agent | stub |
| `core/layout/` (`order.py`, `tables.py`) | layout agent | stub |
| `core/extract/` | extract agent | stub |
| `core/export/` | export agent | stub |
| `core/library/` | library agent | stub |
| `core/pipeline.py` | pipeline agent | stub |
| `cli.py` | CLI agent | stub |
| `app.py`, `ui/` | UI agent | stub |
| `tests/test_<area>.py` | each area's agent | `conftest.py` + `test_models.py` + `test_platform.py` by foundation |
| `Main.py` | legacy agent (moves to `legacy/`) | untouched |

Shared files that nobody but foundation edits: `pyproject.toml`, `models.py`,
`pipeline_types.py`, `engines/base.py`, `tests/conftest.py`. If a contract truly needs
to change, ask the coordinator; do not edit it from a feature agent. Add new fixtures in
your own `tests/test_<area>.py` (or a `tests/<area>_fixtures.py`), not in `conftest.py`.

## 3. Data flow

```
paths ──ingest.discover──► files ──ingest.load──► PageImage* (BGR ndarray, dpi, text_layer?)
                                                       │
           text_layer present & pdf_mode allows ───────┤
           (skip enhance + OCR, engine="text-layer")   │ else
                                                       ▼
                                   enhance.apply(img, EnhanceOptions) ─► ndarray
                                                       ▼
                         registry.resolve(spec.engine).recognize(img, OcrOptions) ─► [Block]
                                                       ▼
                    layout.order.sort_blocks(blocks)  +  layout.tables.detect(img, blocks)
                                                       ▼
                              Page(...)  ─► Document(pages, sha256, metadata)
                                                       ▼
                                  extract.entities(document) ─► [Entity]
                                                       ▼
                         ExtractionResult(document, entities, warnings)
                           ├─► library.Library().add(result)    (if spec.save_to_library)
                           └─► export.write_many([...], target) (for each spec.exports)
```

Coordinates: all bboxes are pixels of the image OCR ran on. If enhance rescales
(upscale) or rotates, the pipeline maps bboxes back into the coordinates of the page as
ingested (`PageImage.image`) before building the `Page`, so overlays in the UI and
searchable-PDF text placement line up with the original page raster. `Page.rotation`
records any 90° auto-rotation that was applied.

## 4. Threading model

* The core is **synchronous**. Every long-running core function accepts an optional
  `cancel: CancelToken` and calls `cancel.raise_if_cancelled()` at safe points (at least
  between pages); cancellation surfaces as `JobCancelled`.
* Progress is reported through `on_progress: Callable[[ProgressEvent], None]`, invoked on
  the **calling thread**. `fraction` is overall job progress (0..1, monotonic).
* The UI runs `pipeline.run_job` inside a `QRunnable` on `QThreadPool.globalInstance()`
  (or a dedicated pool with `maxThreadCount=1` for OCR jobs). The runnable owns a
  `QObject` with signals `progress(object)`, `finished(object)`, `failed(str)`; the
  `on_progress` callback just emits `progress` — Qt queues it to the GUI thread. Never
  touch widgets from the worker.
* Engine instances are cached singletons (`registry.get`) and must be thread-safe
  (internal lock if the backend is not). SQLite: one `Library` connection per thread.
* The CLI calls `run_job` directly on the main thread and installs a SIGINT handler that
  calls `cancel.cancel()`.

## 5. Public contracts

Already implemented (import them, don't redefine them):

```python
# quarry.core.models
BBox(x0, y0, x1, y1)             # frozen; width/height/area/center/union/intersection/iou,
                                 # scaled, translated, from_xywh, from_points, union_all
Word(text, bbox=None, confidence=None, handwritten=False)
Line(text, bbox, confidence, words=[], handwritten=False);  Line.from_words(words)
Block(text, bbox, confidence, lines=[], kind=BlockKind.TEXT, handwritten=False)
                                 # Block.from_lines(lines, kind); .words
TableCell(row, col, text, bbox, row_span=1, col_span=1, is_header=False, confidence=None)
Table(n_rows, n_cols, cells, bbox, confidence, detector);  .grid() -> list[list[str]]
Page(index, width, height, dpi=300, source_image=None, blocks, tables, languages,
     engine, elapsed_ms, text_layer_used, rotation, warnings);  .text, .lines
Document(source_path, kind: DocumentKind, pages, metadata, sha256, id, created_at)
                                 # .text (pages joined by "\n\n\f"), .page_count, .name
Entity(kind: EntityKind, value, normalized=None, page=None, bbox=None, confidence=None, key=None)
ExtractionResult(document, entities, warnings, elapsed_ms);  .text
PageImage(index, image: ndarray, dpi, source_path, kind, page_count=1,
          text_layer: list[Block] | None = None, metadata={})
# Document / ExtractionResult (and every part) have to_dict()/from_dict() JSON round-trip.
# Confidence is 0..1 or None. Page indices are 0-based.

# quarry.core.engines.base
class OcrEngine(ABC):
    name: ClassVar[str]; display_name: ClassVar[str]; supports_handwriting: ClassVar[bool]
    def is_available(self) -> bool
    def available_languages(self) -> list[str]
    def recognize(self, image: np.ndarray, options: OcrOptions) -> list[Block]
    def unavailable_reason(self) -> str | None   # optional
    def version(self) -> str | None              # optional
OcrOptions(languages=["eng"], layout=PageLayout.AUTO, psm=None, handwriting=False,
           dpi=300, min_confidence=0.0, extra={})
EngineUnavailableError, EngineNotFoundError

# quarry.core.engines.registry
register(name, engine_or_class); register_lazy(name, "pkg.mod:Class"); unregister(name)
get(name) -> OcrEngine; resolve(name="auto", *, handwriting=False) -> OcrEngine
list_engines() -> list[EngineInfo]; list_available() -> list[str]; names(); reset_cache()
# auto = tesseract, then rapidocr, then anything else; trocr first only when handwriting=True

# quarry.core.pipeline_types
EnhancePreset(none|auto|document|photo|receipt|handwriting); PRESET_DEFAULTS
EnhanceOptions(preset, deskew, denoise, binarize, contrast, upscale, auto_rotate)
                                 # flags None -> preset default; .effective(flag), .resolved()
PdfMode(auto|text-layer|ocr)
ExportFormat(txt|md|json|csv|xlsx|docx|searchable-pdf|hocr);  .extension
ExportTarget(format, path, options={})
JobSpec(inputs, engine="auto", ocr, enhance, pdf_mode, detect_tables=True,
        extract_entities=True, exports=[], save_to_library=False, recursive=False, job_id)
JobStatus(queued|running|done|failed|cancelled);  .is_final
ProgressEvent(job_id, fraction, message="", file=None, page=None, page_count=None,
              status=RUNNING, error=None)
ProgressCallback = Callable[[ProgressEvent], None]
CancelToken().cancel() / .cancelled / .raise_if_cancelled();  JobCancelled

# quarry.core.settings
Settings(...) dataclass; load(path=None) -> Settings; save(settings, path=None) -> Path
config_dir(), data_dir(), cache_dir(), models_dir(), settings_path(), library_db_path()
# QUARRY_HOME env var relocates everything (tests use the `quarry_home` fixture)

# quarry.core.platform
IS_WINDOWS, IS_MAC, IS_LINUX, is_frozen(), bundle_dirs()
find_tesseract(override=None, *, use_settings=True) -> str | None
tesseract_candidates(override=None) -> list[str]
tessdata_dir(tesseract_cmd=None, override=None) -> str | None
open_in_file_manager(path, *, reveal=True)
subprocess_kwargs() -> dict      # pass to every subprocess call
sanitize_filename(name, replacement="_", max_len=200) -> str
long_path(path) -> str
```

To be implemented by feature agents (signatures are binding):

```python
# quarry.core.ingest
SUPPORTED_EXTENSIONS: frozenset[str]   # lower-case, with dot
discover(inputs: list[Path], recursive: bool = False) -> list[Path]   # sorted, deduped
detect_kind(path: Path) -> DocumentKind
page_count(path: Path) -> int
sha256_file(path: Path) -> str
load(path: Path, pdf_mode: PdfMode = PdfMode.AUTO, dpi: int = 300,
     cancel: CancelToken | None = None) -> Iterator[PageImage]
# PDF text layer: in AUTO, a page counts as "has text" if it has >= ~20 chars of
# extractable, mostly printable text and is not just an invisible OCR layer of garbage;
# blocks get bboxes scaled from PDF points to pixels at `dpi` (scale = dpi / 72).

# quarry.core.enhance
apply(image: np.ndarray, options: EnhanceOptions) -> np.ndarray
apply_with_report(image, options) -> tuple[np.ndarray, EnhanceReport]
#   EnhanceReport(dataclass in enhance): steps: list[str], skew_deg: float,
#   rotation: int (0/90/180/270), scale: float  — the pipeline uses rotation/scale to map
#   bboxes back to the original page raster.
detect_rotation(image) -> int
estimate_skew(image) -> float

# quarry.core.engines.tesseract / rapidocr / trocr
class TesseractEngine(OcrEngine)    # name="tesseract"; uses platform.find_tesseract(),
                                    # tessdata_dir(); image_to_data -> Word/Line/Block
class RapidOcrEngine(OcrEngine)     # name="rapidocr"; line-level Blocks from quads
class TrOcrEngine(OcrEngine)        # name="trocr"; supports_handwriting=True; models only
                                    # from settings.models_dir() (no implicit download)

# quarry.core.layout
layout.order.sort_blocks(blocks: list[Block], page_width: int) -> list[Block]
layout.tables.detect(image: np.ndarray, blocks: list[Block]) -> list[Table]

# quarry.core.extract
entities(document: Document) -> list[Entity]

# quarry.core.export
FORMATS: tuple[ExportFormat, ...]
write(result: ExtractionResult, fmt: ExportFormat, path: Path,
      options: dict | None = None) -> list[Path]
write_many(results: list[ExtractionResult], target: ExportTarget) -> list[Path]
# searchable-pdf needs the page rasters: use Page.source_image, or re-render
# Document.source_path (PDF) / re-read the image; never require the UI.

# quarry.core.library
class Library:
    def __init__(self, db_path: Path | None = None)
    def add(self, result: ExtractionResult) -> str
    def get(self, doc_id: str) -> ExtractionResult | None
    def delete(self, doc_id: str) -> bool
    def search(self, query: str, limit: int = 50, offset: int = 0) -> list[SearchHit]
    def history(self, limit: int = 100, offset: int = 0) -> list[DocumentSummary]
    def find_by_sha256(self, sha256: str) -> list[DocumentSummary]
    def tag(self, doc_id: str, tags: list[str]) -> None
    def close(self) -> None      # + __enter__/__exit__
# SearchHit(doc_id, page, snippet, rank, source_path); DocumentSummary(doc_id,
# source_path, kind, page_count, created_at, title, tags) — defined in core/library.

# quarry.core.pipeline
run_job(spec: JobSpec, on_progress: ProgressCallback | None = None,
        cancel: CancelToken | None = None) -> list[ExtractionResult]
process_page(page: PageImage, spec: JobSpec, engine: OcrEngine) -> Page

# quarry.cli
main(argv: list[str] | None = None) -> int
# quarry.app
main(argv: list[str] | None = None) -> int
```

## 6. Platform support (binding rules for every agent)

Quarry ships on **Windows 10/11 x64** and **macOS 14+ (arm64 and Intel)**; Linux x86_64 is
best-effort. CI runs the test suite on `windows-latest` and `macos-15` (arm64), plus `ubuntu-latest`
(best-effort), with `fail-fast: false` so every OS reports.

1. **Paths:** `pathlib.Path` everywhere. Never build paths with `+ "/"` or hardcode
   separators, drive letters or `~` (use `Path.home()` / `platformdirs`). Store paths in
   JSON/SQLite as `str(path)`; compare with `Path` objects, not strings.
2. **OS checks** only through `quarry.core.platform` (`IS_WINDOWS`, `IS_MAC`, …). No
   `sys.platform` / `os.name` checks elsewhere.
3. **Text I/O:** every `open()`, `read_text()`, `write_text()` passes `encoding="utf-8"`
   (Windows defaults to cp1252). CSV: `newline=""`, and `encoding="utf-8-sig"` for files
   meant for Excel.
4. **Subprocesses:** argument lists only, never `shell=True`; always pass
   `**platform.subprocess_kwargs()` (adds `CREATE_NO_WINDOW` on Windows so no console
   flashes from the GUI). Locate binaries with `platform.find_tesseract()`, never assume
   `PATH` (Finder-launched apps get a minimal PATH).
5. **Images with non-ASCII paths:** `cv2.imread/imwrite` fail on Windows for non-ASCII
   names. Use `cv2.imdecode(np.fromfile(path, np.uint8), flags)` and
   `cv2.imencode(ext, img)[1].tofile(path)` (or Pillow).
6. **Output names:** every generated file name goes through
   `platform.sanitize_filename()` (Windows-reserved chars `<>:"/\|?*`, names like `CON`,
   `NUL`, `COM1`, trailing dots/spaces).
7. **Long paths:** keep generated names short (≤ 200 chars); when passing very long paths
   to Win32-level APIs use `platform.long_path()`. Don't nest output folders deeply.
8. **Data locations:** config/data/cache/models/SQLite only via `quarry.core.settings`
   helpers (platformdirs: `%APPDATA%\Quarry`, `~/Library/Application Support/Quarry`).
   Never write next to the executable or into the install dir (read-only on both OSes).
9. **Files in use:** Windows can't delete/replace open files — close handles (PyMuPDF
   docs, SQLite connections, PIL images) promptly, prefer `with`; write atomically via
   temp file + `os.replace`.
10. **Line endings:** write `\n`; let readers cope with `\r\n`.
11. **Qt UI:** HiDPI is on by default in Qt 6 — don't set the old AA_ attributes; use
    vector/SVG or `devicePixelRatio`-aware pixmaps. Follow light/dark through
    `QGuiApplication.styleHints().colorScheme()` + `colorSchemeChanged` (works for Windows
    dark mode and macOS appearance). Keyboard shortcuts via `QKeySequence.StandardKey`
    (Open, Save, Copy, Find, Preferences, Quit…) so macOS gets ⌘ and Windows gets Ctrl;
    custom ones use `"Ctrl+…"` (Qt maps Ctrl→⌘ on macOS). Use the native menu bar on macOS
    (Preferences/About/Quit roles), file dialogs via `QFileDialog` static methods. Open
    folders with `platform.open_in_file_manager()`.
12. **Library versions differ per platform** (see `pyproject.toml` `[tool.uv]`): Intel Macs
    get pymupdf 1.28.x and onnxruntime 1.23.x, others get pymupdf 2.x and onnxruntime 1.32;
    macOS gets opencv 5.0.x, Windows 5.1.x. Use only APIs present in all of them
    (`import pymupdf`, `Page.get_text("dict"/"words")`, `Page.get_pixmap(dpi=…)`,
    `Page.insert_text(..., render_mode=3)`), and `cv2` APIs stable since 4.x.
13. **Tests** must not depend on the host OS: monkeypatch `platform.IS_*` to cover other
    branches, generate inputs at runtime, use `tmp_path`, skip (don't fail) when an optional
    engine like Tesseract is missing: `pytest.importorskip` / `pytest.mark.skipif(
    platform.find_tesseract(use_settings=False) is None, ...)`.

## 7. Testing

`uv run pytest` runs everything. Fixtures in `tests/conftest.py` synthesize inputs into
`tmp_path`: `clean_text_image`, `skewed_text_image` (+7°), `rotated_90_image`,
`grid_table_image` (3×3 ruled, contents `GRID_ROWS`), `unicode_path_image`, `sample_pdf`
(3 pages: two with a text layer, one image-only) and `quarry_home` (isolated settings/data
dirs). Helper functions `make_text_image`, `rotate_image`, `make_grid_table` can be imported
from `conftest` (`from conftest import make_text_image`). Qt tests use `pytest-qt`'s `qtbot`
and must run headless (`QT_QPA_PLATFORM=offscreen` in CI).
