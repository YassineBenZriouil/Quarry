"""Simulated backend so the UI is fully demoable without the core.

Select with ``QUARRY_FAKE_SERVICES=1``. Optional knobs:

* ``QUARRY_FAKE_NO_TESSERACT=1`` - pretend Tesseract is missing (onboarding state)
* ``QUARRY_FAKE_DELAY`` - seconds per simulated page (default 0.35)
* ``QUARRY_FAKE_EMPTY_LIBRARY=1`` - start with an empty library

Documents are synthesised from a few templates (invoice, receipt, report,
handwriting note, letter) chosen by file name. Pages are drawn with QPainter
at the same geometry as the fake OCR words, so the overlay lines up.
A file whose name contains ``fail`` or ``corrupt`` fails, to demo errors.
"""

from __future__ import annotations

import hashlib
import os
import random
import re
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen

from quarry.core.models import (
    BBox,
    Block,
    BlockKind,
    Document,
    DocumentKind,
    Entity,
    EntityKind,
    ExtractionResult,
    Line,
    Page,
    Table,
    TableCell,
    Word,
)
from quarry.core.pipeline_types import (
    CancelToken,
    EnhanceOptions,
    EnhancePreset,
    ExportTarget,
    JobCancelled,
    JobSpec,
    JobStatus,
    ProgressEvent,
)
from quarry.ui.services import (
    CLASSIC_FORMAT_ID,
    DEFAULT_EXTENSIONS,
    FAVORITE_TAG,
    EngineChoice,
    FormatInfo,
    GateFn,
    LibraryEntry,
    ProgressFn,
    Services,
    TesseractStatus,
    _base_diagnostics,
    _discover_fallback,
    classic_text,
    document_kind_for,
    is_classic,
    load_qimage,
    render_pdf_page,
    static_formats,
)

PAGE_W, PAGE_H = 1240, 1754  # A4 at 150 dpi
MARGIN = 110

# --------------------------------------------------------------------------- templates

# Each page is a list of (kind, payload). kind: title | text | table | hand | gap
INVOICE = [[
    ("title", "INVOICE  No. 0412"),
    ("text", "Quarry Stoneworks Ltd. 14 Mason Row, Bristol BS1 4QA"),
    ("text", "Date: 2026-11-03    Due: 2026-12-03"),
    ("text", "Bill to: Harbour Studio, accounts@harbour.studio"),
    ("gap", ""),
    ("table", [["Qty", "Item", "Unit", "Amount"],
               ["2", "Limestone slab 60cm", "120.00", "240.00"],
               ["1", "Chisel, carbide", "38.50", "38.50"],
               ["4", "Sandstone setts", "12.25", "49.00"],
               ["1", "Delivery", "25.00", "25.00"]]),
    ("gap", ""),
    ("text", "Subtotal 352.50 EUR"),
    ("text", "VAT 20% 70.50 EUR"),
    ("title", "Total 423.00 EUR"),
    ("gap", ""),
    ("text", "IBAN: GB33 BUKB 2020 1555 5555 55"),
    ("text", "Questions? Call +44 117 496 0123 or visit https://quarry.example"),
]]

RECEIPT = [[
    ("title", "CAFE BASALT"),
    ("text", "12 Harbour Street"),
    ("text", "2026-11-21 08:42"),
    ("gap", ""),
    ("text", "Flat white 3.40"),
    ("text", "Rye toast 4.20"),
    ("text", "Orange juice 2.90"),
    ("gap", ""),
    ("title", "TOTAL 10.50 GBP"),
    ("text", "Card ending 4821"),
    ("text", "Thank you, see you soon"),
]]

REPORT = [
    [
        ("title", "Quarterly extraction report"),
        ("text", "Prepared 2026-10-01 by the operations team, ops@quarry.example"),
        ("text", "This quarter we processed more scanned documents than ever before."),
        ("text", "Accuracy on printed text stayed above ninety eight percent."),
        ("gap", ""),
        ("table", [["Region", "Documents", "Pages", "Accuracy"],
                   ["North", "1,204", "8,930", "98.6%"],
                   ["South", "988", "7,112", "97.9%"],
                   ["East", "1,530", "11,046", "98.9%"],
                   ["West", "743", "5,201", "96.4%"]]),
        ("gap", ""),
        ("text", "Budget used: 18,400.00 EUR of 25,000.00 EUR"),
    ],
    [
        ("title", "Notes and next steps"),
        ("text", "Handwritten forms remain the hardest category."),
        ("text", "We will trial the neural engine on receipts in December."),
        ("text", "Review meeting: 2026-12-14 at the Bristol office."),
        ("gap", ""),
        ("table", [["Action", "Owner", "Due"],
                   ["Retrain table detector", "Mara", "2026-12-01"],
                   ["Update language packs", "Theo", "2026-12-08"]]),
    ],
]

HANDWRITING = [[
    ("hand", "Ideas for the sprint"),
    ("hand", "- faster PDF import"),
    ("hand", "- better receipt totals"),
    ("hand", "- call Dana 0117 496 0456"),
    ("hand", "Demo on 2026-12-02"),
]]

LETTER = [[
    ("title", "{name}"),
    ("text", "Dear customer,"),
    ("text", "Thank you for your order of 2026-09-18. Your stone samples are ready"),
    ("text", "for collection at our yard. Please bring this letter with you."),
    ("gap", ""),
    ("text", "Order reference: QS-55120"),
    ("text", "Balance due: 96.00 EUR"),
    ("gap", ""),
    ("text", "Kind regards,"),
    ("text", "Quarry Stoneworks, hello@quarry.example"),
]]


def _template_for(name: str) -> tuple[str, list[list[tuple[str, object]]]]:
    n = name.lower()
    if "invoice" in n:
        return "invoice", INVOICE
    if "receipt" in n:
        return "receipt", RECEIPT
    if "report" in n or "table" in n:
        return "report", REPORT
    if "hand" in n or "whiteboard" in n or "note" in n:
        return "hand", HANDWRITING
    return "letter", LETTER


# --------------------------------------------------------------------------- layout


@dataclass
class _Layout:
    blocks: list[Block]
    tables: list[Table]
    page: list[tuple[str, object]]


def _seed(*parts: object) -> int:
    return int(hashlib.sha1("|".join(map(str, parts)).encode()).hexdigest()[:8], 16)


def _words_for(text: str, x: float, y: float, size: float, rng: random.Random,
               hand: bool = False, low: bool = False) -> list[Word]:
    words = []
    cw = size * 0.6
    for tok in text.split(" "):
        if not tok:
            x += cw
            continue
        w = len(tok) * cw
        roll = rng.random()
        if low:
            conf = rng.uniform(0.45, 0.75)
        elif hand:
            conf = rng.uniform(0.55, 0.93)
        elif roll < 0.86:
            conf = rng.uniform(0.9, 0.995)
        elif roll < 0.97:
            conf = rng.uniform(0.7, 0.9)
        else:
            conf = rng.uniform(0.4, 0.6)
        words.append(Word(tok, BBox(x, y, x + w, y + size * 1.25), round(conf, 3), hand))
        x += w + cw
    return words


def _layout(name: str, page_index: int) -> _Layout:
    kind, pages = _template_for(name)
    spec = pages[min(page_index, len(pages) - 1)]
    rng = random.Random(_seed(name, page_index))
    y = float(MARGIN)
    blocks: list[Block] = []
    tables: list[Table] = []
    title = Path(name).stem.replace("-", " ").replace("_", " ").capitalize()
    for item_kind, payload in spec:
        if item_kind == "gap":
            y += 26
            continue
        if item_kind == "table":
            rows: list[list[str]] = payload  # type: ignore[assignment]
            ncols = len(rows[0])
            col_w = (PAGE_W - 2 * MARGIN) / ncols
            row_h = 52.0
            cells: list[TableCell] = []
            tb_lines: list[Line] = []
            for r, row in enumerate(rows):
                row_words: list[Word] = []
                for c, txt in enumerate(row):
                    cx, cy = MARGIN + c * col_w, y + r * row_h
                    ws = _words_for(txt, cx + 14, cy + 14, 22, rng)
                    cells.append(TableCell(r, c, txt, BBox(cx, cy, cx + col_w, cy + row_h),
                                           is_header=r == 0, confidence=0.96))
                    row_words.extend(ws)
                tb_lines.append(Line.from_words(row_words))
            bb = BBox(MARGIN, y, PAGE_W - MARGIN, y + row_h * len(rows))
            tables.append(Table(len(rows), ncols, cells, bb, 0.94, "lines"))
            blocks.append(Block.from_lines(tb_lines, BlockKind.TABLE))
            y += row_h * len(rows) + 16
            continue
        text = str(payload).replace("{name}", title)
        if item_kind == "title":
            size = 40.0
        elif item_kind == "hand":
            size = 38.0
        else:
            size = 25.0
        low = kind == "receipt" and rng.random() < 0.15
        ws = _words_for(text, MARGIN + (rng.uniform(-6, 10) if item_kind == "hand" else 0),
                        y, size, rng, hand=item_kind == "hand", low=low)
        line = Line.from_words(ws)
        bk = BlockKind.TITLE if item_kind == "title" else BlockKind.TEXT
        blk = Block.from_lines([line], bk)
        blk.handwritten = item_kind == "hand"
        blocks.append(blk)
        y += size * 1.25 + (22 if item_kind != "text" else 16)
    return _Layout(blocks, tables, spec)


def _entities_for(text: str, page: int) -> list[Entity]:
    out: list[Entity] = []
    pats = [
        (EntityKind.EMAIL, r"[\w.+-]+@[\w-]+\.[\w.]+"),
        (EntityKind.URL, r"https?://[\w./-]+"),
        (EntityKind.DATE, r"\b\d{4}-\d{2}-\d{2}\b"),
        (EntityKind.AMOUNT, r"\b\d[\d,]*\.\d{2} (?:EUR|GBP)\b"),
        (EntityKind.IBAN, r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){3,7}\b"),
        (EntityKind.PHONE, r"\+?\d[\d ]{8,}\d"),
    ]
    for kind, pat in pats:
        for m in re.finditer(pat, text):
            v = m.group(0).strip()
            norm = v.replace(" ", "") if kind in (EntityKind.IBAN, EntityKind.PHONE) else None
            out.append(Entity(kind, v, norm, page, None, 0.93))
    for m in re.finditer(r"^(Order reference|Date|Due|Card ending|Bill to):\s*(.+)$", text, re.M):
        out.append(Entity(EntityKind.KEY_VALUE, m.group(2), None, page, None, 0.88, m.group(1)))
    return out


def fake_result(path: Path, engine: str = "tesseract", languages: list[str] | None = None,
                created: datetime | None = None) -> ExtractionResult:
    name = path.name
    _, pages_spec = _template_for(name)
    n_pages = len(pages_spec) if path.suffix.lower() == ".pdf" else 1
    pages: list[Page] = []
    entities: list[Entity] = []
    for i in range(n_pages):
        lay = _layout(name, i)
        pg = Page(i, PAGE_W, PAGE_H, 150, None, lay.blocks, lay.tables,
                  languages or ["eng"], engine, 420.0 + 37 * i)
        if "receipt" in name.lower():
            pg.warnings.append("Low contrast: try the Receipt enhancement preset.")
        pages.append(pg)
        entities.extend(_entities_for(pg.text, i))
    # Attach bboxes to entities by locating the first word of the value.
    for ent in entities:
        first = ent.value.split(" ")[0]
        for b in pages[ent.page or 0].blocks:
            hit = next((w for w in b.words if w.text == first), None)
            if hit is not None and hit.bbox is not None:
                ent.bbox = hit.bbox
                break
    doc = Document(str(path), document_kind_for(path), pages,
                   {"title": path.stem.replace("-", " ").replace("_", " ")},
                   hashlib.sha256(str(path).encode()).hexdigest())
    if created is not None:
        doc.created_at = created
    warnings = [w for p in pages for w in p.warnings]
    return ExtractionResult(doc, entities, warnings, 420.0 * n_pages)


def render_fake_page(name: str, index: int, max_side: int) -> QImage:
    lay = _layout(name, index)
    kind, _ = _template_for(name)
    scale = min(1.0, max_side / PAGE_H)
    img = QImage(round(PAGE_W * scale), round(PAGE_H * scale), QImage.Format.Format_RGB32)
    paper = QColor("#FBF8F1") if kind != "receipt" else QColor("#F4F1EA")
    img.fill(paper)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.scale(scale, scale)
    ink = QColor("#24211D")
    for t in lay.tables:
        if t.bbox is None:
            continue
        p.setPen(QPen(QColor("#6E675C"), 1.6))
        p.setBrush(Qt.BrushStyle.NoBrush)
        for c in t.cells:
            if c.bbox is not None:
                if c.is_header:
                    p.fillRect(QRectF(c.bbox.x0, c.bbox.y0, c.bbox.width, c.bbox.height),
                               QColor("#ECE6DA"))
                p.drawRect(QRectF(c.bbox.x0, c.bbox.y0, c.bbox.width, c.bbox.height))
    for b in lay.blocks:
        for w in b.words:
            if w.bbox is None:
                continue
            size = w.bbox.height / 1.25
            f = QFont("Menlo" if not w.handwritten else "Bradley Hand")
            f.setStyleHint(QFont.StyleHint.Monospace if not w.handwritten
                           else QFont.StyleHint.Cursive)
            f.setPixelSize(max(4, round(size * (0.95 if not w.handwritten else 1.1))))
            f.setBold(b.kind == BlockKind.TITLE)
            p.setFont(f)
            p.setPen(QColor("#1D3F78") if w.handwritten else ink)
            p.drawText(QPointF(w.bbox.x0, w.bbox.y0 + size * 1.0), w.text)
    p.end()
    return img


# --------------------------------------------------------------------------- service


class FakeServices(Services):
    is_fake = True

    def __init__(self, *, delay: float | None = None, empty_library: bool | None = None,
                 tesseract: bool | None = None) -> None:
        env_delay = os.environ.get("QUARRY_FAKE_DELAY")
        self.delay = delay if delay is not None else float(env_delay or 0.35)
        if tesseract is None:
            tesseract = os.environ.get("QUARRY_FAKE_NO_TESSERACT", "") not in ("1", "true")
        self.tesseract_found = tesseract
        self._lock = threading.Lock()
        self._docs: dict[str, ExtractionResult] = {}
        self._tags: dict[str, list[str]] = {}
        self.exported: list[tuple[str, str, int]] = []
        if empty_library is None:
            empty_library = os.environ.get("QUARRY_FAKE_EMPTY_LIBRARY", "") in ("1", "true")
        if not empty_library:
            self._seed_library()

    def _seed_library(self) -> None:
        now = datetime.now().astimezone()
        demo = [
            ("invoice-0412.pdf", 0, ["invoices", "favorite"]),
            ("quarterly-report.pdf", 1, ["reports"]),
            ("receipt-cafe-basalt.jpg", 2, ["receipts", "expenses"]),
            ("whiteboard-notes.jpg", 4, ["meetings"]),
            ("supplier-letter.tiff", 9, []),
            ("invoice-0398.pdf", 17, ["invoices"]),
            ("receipt-hardware.png", 25, ["receipts", "expenses"]),
            ("lease-agreement.pdf", 48, ["contracts", "favorite"]),
        ]
        root = Path.home() / "Documents" / "Scans"
        for name, days, tags in demo:
            r = fake_result(root / name, created=now - timedelta(days=days, hours=days * 3))
            self._docs[r.document.id] = r
            self._tags[r.document.id] = list(tags)

    # -- engines ------------------------------------------------------------------------
    def engines(self) -> list[EngineChoice]:
        return [
            EngineChoice("tesseract", "Tesseract", self.tesseract_found, False,
                         None if self.tesseract_found else "Tesseract is not installed."),
            EngineChoice("rapidocr", "Neural (RapidOCR)", True, False, None),
            EngineChoice("trocr", "Handwriting (TrOCR)", False, True,
                         "Handwriting model not installed. Install the 'handwriting' extra "
                         "and add the model in Settings."),
        ]

    def engine_languages(self, engine: str) -> list[str]:
        if engine == "rapidocr":
            return ["eng", "chi_sim"]
        if engine in ("tesseract", "auto") and self.tesseract_found:
            return ["eng", "deu", "fra", "spa", "ita", "nld", "por", "pol", "osd"]
        return ["eng"]

    def tesseract_status(self, override: str | None = None) -> TesseractStatus:
        if override:
            p = Path(override)
            if p.is_file():
                return TesseractStatus(str(p), "5.5.0", ("eng",))
            return TesseractStatus(None)
        if not self.tesseract_found:
            return TesseractStatus(None)
        return TesseractStatus("/opt/homebrew/bin/tesseract", "5.5.0",
                               tuple(self.engine_languages("tesseract")))

    def reload_engines(self) -> None:
        pass

    # -- inputs ---------------------------------------------------------------------------
    def supported_extensions(self) -> frozenset[str]:
        return DEFAULT_EXTENSIONS

    def discover(self, inputs: list[Path], recursive: bool = True) -> list[Path]:
        real = _discover_fallback(inputs, recursive, DEFAULT_EXTENSIONS)
        virtual = [Path(p) for p in inputs
                   if not Path(p).exists() and Path(p).suffix.lower() in DEFAULT_EXTENSIONS]
        return sorted(set(real) | set(virtual))

    def page_count(self, path: Path) -> int:
        if path.suffix.lower() == ".pdf":
            if path.is_file():
                try:
                    import pymupdf

                    with pymupdf.open(str(path)) as d:
                        return d.page_count
                except Exception:
                    return 1
            return len(_template_for(path.name)[1])
        return 1

    def render_page(self, path: Path, index: int = 0, max_side: int = 1600) -> QImage:
        if path.is_file():
            img = render_pdf_page(path, index, max_side) if path.suffix.lower() == ".pdf" \
                else load_qimage(path, max_side)
            if not img.isNull():
                return img
        return render_fake_page(path.name, index, max_side)

    def enhance_preview(self, image: QImage, options: EnhanceOptions) -> QImage:
        flags = options.resolved()
        if options.preset == EnhancePreset.NONE and not any(flags.values()):
            return image
        import numpy as np

        gray = image.convertToFormat(QImage.Format.Format_Grayscale8)
        w, h, bpl = gray.width(), gray.height(), gray.bytesPerLine()
        arr = np.frombuffer(gray.constBits(), np.uint8, count=bpl * h).reshape(h, bpl)[:, :w]
        a = arr.astype(np.float32)
        if flags.get("contrast"):
            a = np.clip((a - 128.0) * 1.6 + 128.0, 0, 255)
        if flags.get("binarize"):
            a = np.where(a > 150, 255.0, 0.0)
        out = np.ascontiguousarray(a.astype(np.uint8))
        return QImage(out.data, w, h, out.strides[0], QImage.Format.Format_Grayscale8).copy()

    # -- jobs ---------------------------------------------------------------------------------
    def run_job(self, spec: JobSpec, on_progress: ProgressFn | None,
                cancel: CancelToken | None,
                gate: GateFn | None = None) -> list[ExtractionResult]:
        emit = on_progress or (lambda e: None)
        files = self.discover(list(spec.inputs), spec.recursive)
        counts = [self.page_count(f) for f in files]
        total = max(1, sum(counts))
        done = 0
        results: list[ExtractionResult] = []
        engine = spec.engine if spec.engine != "auto" else (
            "tesseract" if self.tesseract_found else "rapidocr")
        for f, n in zip(files, counts, strict=True):
            failed = any(k in f.name.lower() for k in ("fail", "corrupt"))
            for page in range(n):
                for step in range(4):
                    if gate is not None:
                        gate()
                    if cancel is not None and cancel.cancelled:
                        raise JobCancelled()
                    time.sleep(self.delay / 4)
                    frac = (done + (step + 1) / 4) / total
                    msg = ("Reading", "Enhancing", "Recognising text", "Finding tables")[step]
                    emit(ProgressEvent(spec.job_id, min(frac, 0.999),
                                       f"{msg} - page {page + 1} of {n}", str(f), page, n))
                    if failed and page == 0 and step == 1:
                        break
                if failed:
                    break
                done += 1
            if failed:
                done += n
                emit(ProgressEvent(spec.job_id, done / total,
                                   f"Couldn't read {f.name}", str(f), None, n,
                                   JobStatus.FAILED,
                                   "The file is damaged or not an image. "
                                   "Open it in another app and save it again."))
                continue
            r = fake_result(f, engine, list(spec.ocr.languages))
            if not spec.detect_tables:
                for p in r.document.pages:
                    p.tables = []
            if not spec.extract_entities:
                r.entities = []
            results.append(r)
            if spec.save_to_library:
                self.library_add(r)
        for target in spec.exports:
            self.export(results, target)
        emit(ProgressEvent(spec.job_id, 1.0, "Done", None, None, None, JobStatus.DONE))
        return results

    # -- export ---------------------------------------------------------------------------------
    def export_formats(self) -> list[FormatInfo]:
        return static_formats()

    def export(self, results: list[ExtractionResult], target: ExportTarget) -> list[Path]:
        out = Path(target.path)
        written: list[Path] = []
        if is_classic(target) or target.options.get("single_file"):
            name = "extracted_text.txt" if is_classic(target) \
                else f"quarry-export{target.format.extension}"
            path = out if out.suffix else out / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(classic_text(results), encoding="utf-8", newline="\n")
            written.append(path)
        else:
            out.mkdir(parents=True, exist_ok=True)
            template = str(target.options.get("name_template", "{name}"))
            for r in results:
                stem = template.replace("{name}", Path(r.document.source_path).stem)
                stem = stem.replace("{date}", datetime.now().strftime("%Y-%m-%d"))
                stem = stem.replace("{format}", target.format.value)
                path = out / f"{stem}{target.format.extension}"
                if target.format.value in ("txt", "md", "hocr", "json"):
                    path.write_text(r.document.text, encoding="utf-8", newline="\n")
                else:
                    path.write_bytes(b"")
                written.append(path)
        with self._lock:
            self.exported.append((target.format.value, str(out), len(results)))
        time.sleep(min(self.delay, 0.2))
        return written

    # -- library --------------------------------------------------------------------------------
    def _entry(self, r: ExtractionResult) -> LibraryEntry:
        d = r.document
        return LibraryEntry(
            d.id, str(d.metadata.get("title") or Path(d.source_path).stem), d.source_path,
            d.kind.value if isinstance(d.kind, DocumentKind) else str(d.kind), d.page_count,
            d.created_at.astimezone(), list(self._tags.get(d.id, [])),
            sum(len(p.tables) for p in d.pages),
            tuple(sorted({e.kind.value for e in r.entities})),
        )

    def library_list(self, limit: int = 500, offset: int = 0,
                     entity_kind: str | None = None) -> list[LibraryEntry]:
        with self._lock:
            rs = sorted(self._docs.values(), key=lambda r: r.document.created_at, reverse=True)
            if entity_kind:
                rs = [r for r in rs if any(e.kind.value == entity_kind for e in r.entities)]
            return [self._entry(r) for r in rs[offset:offset + limit]]

    def library_search(self, query: str, limit: int = 100,
                       entity_kind: str | None = None) -> list[LibraryEntry]:
        q = query.strip().lower()
        if not q:
            return self.library_list(limit, entity_kind=entity_kind)
        terms = [t for t in re.split(r"\s+", q) if t]
        out: list[LibraryEntry] = []
        with self._lock:
            rs = sorted(self._docs.values(), key=lambda r: r.document.created_at, reverse=True)
            for r in rs:
                hay = (r.document.text + " " + r.document.source_path + " "
                       + " ".join(self._tags.get(r.document.id, []))).lower()
                if not all(t in hay for t in terms):
                    continue
                if entity_kind and not any(x.kind.value == entity_kind for x in r.entities):
                    continue
                e = self._entry(r)
                text = r.document.text.replace("\f", " ").replace("\n", " ")
                idx = text.lower().find(terms[0])
                if idx >= 0:
                    a, b = max(0, idx - 40), min(len(text), idx + 80)
                    snip = ("…" if a else "") + text[a:b] + ("…" if b < len(text) else "")
                    snip = _html_escape(snip)
                    for t in terms:
                        snip = re.sub(f"({re.escape(_html_escape(t))})", r"<b>\1</b>", snip,
                                      flags=re.I)
                    e.snippet = snip
                    e.page = r.document.text[:idx].count("\f")
                out.append(e)
                if len(out) >= limit:
                    break
        return out

    def library_get(self, doc_id: str) -> ExtractionResult | None:
        with self._lock:
            return self._docs.get(doc_id)

    def library_add(self, result: ExtractionResult) -> str:
        with self._lock:
            self._docs[result.document.id] = result
            self._tags.setdefault(result.document.id, [])
        return result.document.id

    def library_delete(self, doc_id: str) -> bool:
        with self._lock:
            self._tags.pop(doc_id, None)
            return self._docs.pop(doc_id, None) is not None

    def library_set_tags(self, doc_id: str, tags: list[str]) -> None:
        with self._lock:
            fav = FAVORITE_TAG in self._tags.get(doc_id, [])
            clean = sorted(dict.fromkeys(t.strip() for t in tags
                                         if t.strip() and t != FAVORITE_TAG))
            self._tags[doc_id] = clean + ([FAVORITE_TAG] if fav else [])

    def library_set_favorite(self, doc_id: str, favorite: bool) -> None:
        with self._lock:
            tags = [t for t in self._tags.get(doc_id, []) if t != FAVORITE_TAG]
            self._tags[doc_id] = tags + ([FAVORITE_TAG] if favorite else [])

    def library_vacuum(self) -> None:
        time.sleep(0.05)

    def library_backup(self, dest: Path) -> Path:
        dest.write_text("fake library backup\n", encoding="utf-8")
        return dest

    def library_clear(self) -> None:
        with self._lock:
            self._docs.clear()
            self._tags.clear()

    def diagnostics(self) -> dict[str, str]:
        return _base_diagnostics(self)


def _html_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


__all__ = ["FakeServices", "fake_result", "render_fake_page", "CLASSIC_FORMAT_ID"]
