"""PDF reading with PyMuPDF: per-page render + embedded text layer.

Only APIs present in both PyMuPDF 1.28 and 2.x are used: ``pymupdf.open``,
``Document.needs_pass/authenticate``, ``Page.get_pixmap(dpi=...)``,
``Page.get_text("words")``, ``Page.get_texttrace()``, ``Page.get_image_info()``,
``Page.rotation_matrix``.
"""

from __future__ import annotations

import unicodedata
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

import cv2
import numpy as np

from quarry.core.ingest.errors import CorruptFileError, EncryptedPdfError
from quarry.core.models import BBox, Block, DocumentKind, Line, PageImage, Word
from quarry.core.pipeline_types import CancelToken, PdfMode

if TYPE_CHECKING:
    import pymupdf

__all__ = [
    "PDF_EXTENSIONS",
    "MAX_RENDER_PIXELS",
    "open_pdf",
    "pdf_page_count",
    "pdf_metadata",
    "iter_pdf_pages",
    "page_text_layer",
    "assess_text_layer",
]

PDF_EXTENSIONS: frozenset[str] = frozenset({".pdf"})
MAX_RENDER_PIXELS = 60_000_000  # ~A2 at 300 dpi; larger pages render at a reduced dpi
_IN_MEMORY_LIMIT = 256 * 1024 * 1024
MIN_TEXT_CHARS = 20


def open_pdf(path: Path, password: str | None = None) -> pymupdf.Document:
    """Open a PDF (from memory when it is < 256 MB, so no OS file handle stays open).

    Raises :class:`EncryptedPdfError` (password needed / wrong) or
    :class:`CorruptFileError` (damaged / not a PDF / no pages). Caller closes the document.
    """
    import pymupdf

    try:
        if path.stat().st_size <= _IN_MEMORY_LIMIT:
            doc = pymupdf.open(stream=path.read_bytes(), filetype="pdf")
        else:
            doc = pymupdf.open(str(path), filetype="pdf")
    except FileNotFoundError:
        raise
    except Exception as exc:  # FileDataError, EmptyFileError, RuntimeError...
        raise CorruptFileError(path, f"not a readable PDF ({exc})") from exc
    if doc.needs_pass and (not password or not doc.authenticate(password)):
        doc.close()
        raise EncryptedPdfError(
            path,
            "the PDF is password protected" + (" (wrong password)" if password else ""),
        )
    if doc.page_count < 1:
        doc.close()
        raise CorruptFileError(path, "the PDF has no pages")
    return doc


def pdf_page_count(path: Path, password: str | None = None) -> int:
    doc = open_pdf(path, password)
    try:
        return int(doc.page_count)
    finally:
        doc.close()


def pdf_metadata(path: Path, password: str | None = None) -> dict[str, Any]:
    """Document info (title, author, ... non-empty string values only) + page count."""
    doc = open_pdf(path, password)
    try:
        meta = {k: v for k, v in (doc.metadata or {}).items() if isinstance(v, str) and v}
        meta["page_count"] = int(doc.page_count)
        return meta
    finally:
        doc.close()


# --------------------------------------------------------------------------- text layer


def page_text_layer(page: pymupdf.Page, scale: float) -> list[Block]:
    """Words of ``page`` grouped by PyMuPDF block/line numbers, bboxes in pixels at
    ``scale`` (= dpi / 72) in the *rotated* (as displayed/rendered) page space."""
    import pymupdf

    mat = page.rotation_matrix * pymupdf.Matrix(scale, scale)
    lines: dict[tuple[int, int], list[Word]] = {}
    for x0, y0, x1, y1, text, block_no, line_no, _ in page.get_text("words"):
        text = str(text).strip()
        if not text:
            continue
        r = pymupdf.Rect(x0, y0, x1, y1) * mat
        r.normalize()
        lines.setdefault((int(block_no), int(line_no)), []).append(
            Word(text, BBox(float(r.x0), float(r.y0), float(r.x1), float(r.y1)), None)
        )
    blocks: list[Block] = []
    cur_block: int | None = None
    cur: list[Line] = []
    for (block_no, _), words in lines.items():
        if block_no != cur_block and cur:
            blocks.append(Block.from_lines(cur))
            cur = []
        cur_block = block_no
        cur.append(Line.from_words(words))
    if cur:
        blocks.append(Block.from_lines(cur))
    return blocks


def _char_stats(text: str) -> tuple[int, float, float]:
    chars = [c for c in text if not c.isspace()]
    if not chars:
        return 0, 0.0, 0.0
    printable = sum(
        1
        for c in chars
        if c.isprintable() and c != "�" and unicodedata.category(c) not in ("Co", "Cn", "Cc")
    )
    alnum = sum(1 for c in chars if c.isalnum())
    return len(chars), printable / len(chars), alnum / len(chars)


def _wordlike_ratio(words: list[str]) -> float:
    if not words:
        return 0.0
    good = 0
    for w in words:
        core = [c for c in w if not c.isspace()]
        if core and sum(c.isalnum() for c in core) / len(core) >= 0.6 and len(core) <= 30:
            good += 1
    return good / len(words)


def _invisible_fraction(page: pymupdf.Page) -> float:
    try:
        spans = page.get_texttrace()
    except Exception:
        return 0.0
    total = hidden = 0
    for s in spans:
        n = len(s.get("chars", ()))
        total += n
        # type 3 = "ignore" (render mode 3, invisible OCR text); opacity 0 is invisible too
        if s.get("type") == 3 or float(s.get("opacity", 1.0) or 0.0) == 0.0:
            hidden += n
    return hidden / total if total else 0.0


def _image_coverage(page: pymupdf.Page) -> float:
    try:
        infos = page.get_image_info()
    except Exception:
        return 0.0
    area = abs(page.rect) or 1.0
    best = 0.0
    for info in infos:
        x0, y0, x1, y1 = info.get("bbox", (0, 0, 0, 0))
        best = max(best, max(0.0, x1 - x0) * max(0.0, y1 - y0) / area)
    return min(1.0, best)


def assess_text_layer(page: pymupdf.Page, blocks: list[Block]) -> tuple[bool, dict[str, Any]]:
    """Decide whether ``page``'s text layer is meaningful (PdfMode.AUTO).

    Meaningful = >= 20 non-space chars, >= 90% printable, >= 50% alphanumeric, >= 60%
    word-like tokens (75% for invisible OCR layers, which are often garbage), and not a
    scan whose only visible text is a stamp/footer (page >= 60% covered by one image with
    < 200 visible characters and no invisible layer). Returns (decision, stats).
    """
    text = "\n".join(b.text for b in blocks)
    n, printable, alnum = _char_stats(text)
    words = [w.text for b in blocks for w in b.words]
    wordlike = _wordlike_ratio(words)
    invisible = _invisible_fraction(page) if n else 0.0
    coverage = _image_coverage(page)
    stats: dict[str, Any] = {
        "text_layer_chars": n,
        "text_layer_invisible": round(invisible, 3),
        "image_coverage": round(coverage, 3),
    }
    if n < MIN_TEXT_CHARS:
        return False, {**stats, "text_layer_reason": "too little text"}
    if printable < 0.9 or alnum < 0.5:
        return False, {**stats, "text_layer_reason": "text layer looks like garbage"}
    if wordlike < (0.75 if invisible > 0.5 else 0.6):
        return False, {**stats, "text_layer_reason": "text layer looks like garbage"}
    visible_chars = n * (1.0 - invisible)
    if coverage >= 0.6 and invisible < 0.5 and visible_chars < 200:
        return False, {**stats, "text_layer_reason": "scanned page with little real text"}
    return True, {**stats, "text_layer_reason": "ok"}


# --------------------------------------------------------------------------- pages


def _render(page: pymupdf.Page, dpi: int) -> tuple[np.ndarray, int]:
    """Render ``page`` to BGR uint8 at ``dpi`` (reduced if the page would be huge)."""
    w_in, h_in = page.rect.width / 72.0, page.rect.height / 72.0
    eff = dpi
    if w_in * h_in * dpi * dpi > MAX_RENDER_PIXELS:
        eff = max(36, int((MAX_RENDER_PIXELS / max(w_in * h_in, 1e-6)) ** 0.5))
    pix = page.get_pixmap(dpi=eff, alpha=False)
    n = pix.n
    arr = np.frombuffer(pix.samples, dtype=np.uint8)
    arr = arr.reshape(pix.height, pix.stride)[:, : pix.width * n].reshape(pix.height, pix.width, n)
    if n == 1:
        bgr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
    elif n == 4:
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
    else:
        bgr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
    return bgr, eff


def iter_pdf_pages(
    path: Path,
    pdf_mode: PdfMode = PdfMode.AUTO,
    dpi: int = 300,
    cancel: CancelToken | None = None,
    password: str | None = None,
) -> Iterator[PageImage]:
    """Yield one :class:`PageImage` per page (rendered at ``dpi``) with ``text_layer``:

    * ``AUTO`` — the page's text blocks if :func:`assess_text_layer` accepts them, else None
    * ``TEXT_LAYER`` — always a list (possibly empty), so the pipeline never OCRs
    * ``OCR`` — always None

    Page metadata: ``page_size_pt``, ``rendered_dpi``, ``has_text_layer`` and the stats of
    :func:`assess_text_layer`; ``warnings`` if a page could not be rendered (it is then
    a blank white page).
    """
    doc = open_pdf(path, password)
    try:
        total = int(doc.page_count)
        for i in range(total):
            if cancel is not None:
                cancel.raise_if_cancelled()
            page = doc.load_page(i)
            meta: dict[str, Any] = {
                "page_size_pt": [round(page.rect.width, 2), round(page.rect.height, 2)],
                "pdf_rotation": int(page.rotation),
            }
            warnings: list[str] = []
            try:
                image, eff_dpi = _render(page, dpi)
            except Exception as exc:
                eff_dpi = dpi
                w = max(1, round(page.rect.width * dpi / 72.0))
                h = max(1, round(page.rect.height * dpi / 72.0))
                image = np.full((h, w, 3), 255, np.uint8)
                warnings.append(f"page {i + 1} could not be rendered: {exc}")
            if eff_dpi != dpi:
                warnings.append(f"page {i + 1} is very large; rendered at {eff_dpi} dpi")
            meta["rendered_dpi"] = eff_dpi
            text_layer: list[Block] | None = None
            if pdf_mode != PdfMode.OCR:
                try:
                    blocks = page_text_layer(page, eff_dpi / 72.0)
                except Exception as exc:
                    blocks = []
                    warnings.append(f"page {i + 1}: text layer unreadable: {exc}")
                ok, stats = assess_text_layer(page, blocks)
                meta.update(stats)
                meta["has_text_layer"] = ok
                if pdf_mode == PdfMode.TEXT_LAYER or ok:
                    text_layer = blocks
            if warnings:
                meta["warnings"] = warnings
            yield PageImage(
                index=i,
                image=image,
                dpi=eff_dpi,
                source_path=str(path),
                kind=DocumentKind.PDF,
                page_count=total,
                text_layer=text_layer,
                metadata=meta,
            )
    except CorruptFileError:
        raise
    except RuntimeError as exc:  # MuPDF errors mid-document
        raise CorruptFileError(path, f"damaged PDF: {exc}") from exc
    finally:
        doc.close()
