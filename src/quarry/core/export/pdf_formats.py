"""Searchable PDF: the original page raster with an invisible, selectable text layer.

* PDF inputs: each page is copied from the source PDF. Pages whose text came from the
  embedded text layer (``Page.text_layer_used``) are copied untouched; OCR'd pages get
  invisible text (``render_mode=3``) placed from the word bboxes.
* Image inputs (PNG/JPEG/TIFF frames...): the page image (``Page.source_image`` if it
  exists, else ``Document.source_path``) is placed on a page sized from ``Page.dpi`` and
  the text layer is added the same way.
* If no raster can be found, a blank page of the right size carries the text layer and
  a warning is recorded in ``Ctx.options["_warnings"]``.

Text is sized to the bbox height and stretched horizontally to the bbox width, so
selection/search highlights line up with the words. Uses only PyMuPDF APIs available
in 1.24+ and 2.x.
"""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from quarry.core.models import DocumentKind, ExtractionResult, Page

from ._common import Ctx, atomic_path

__all__ = ["write_searchable_pdf", "add_text_layer"]

_FONT = "helv"


def add_text_layer(pdf_page: Any, page: Page) -> int:
    """Draw ``page``'s words as invisible text onto ``pdf_page``; returns words placed.

    Bboxes (pixels of the page raster, ``page.width x page.height``) are scaled to the
    PDF page's visible rect; rotated PDF pages are handled via the derotation matrix.
    """
    import pymupdf

    if page.width <= 0 or page.height <= 0:
        return 0
    rect = pdf_page.rect
    sx, sy = rect.width / page.width, rect.height / page.height
    rotation = int(pdf_page.rotation or 0)
    derot = pdf_page.derotation_matrix
    placed = 0
    for line in page.lines:
        units = [(w.text, w.bbox) for w in line.words if w.bbox is not None and w.text.strip()]
        if not units and line.bbox is not None and line.text.strip():
            units = [(line.text, line.bbox)]
        for text, bb in units:
            assert bb is not None
            x0, y0, x1, y1 = bb.x0 * sx, bb.y0 * sy, bb.x1 * sx, bb.y1 * sy
            h, w = y1 - y0, x1 - x0
            if h <= 0.5 or w <= 0.5:
                continue
            fs = max(1.0, h * 0.85)
            tl = pymupdf.get_text_length(text, fontname=_FONT, fontsize=fs)
            if tl <= 0:
                continue
            origin = pymupdf.Point(x0, y1 - 0.2 * h)
            if rotation:
                fs = max(1.0, min(fs, fs * w / tl))
                pdf_page.insert_text(origin * derot, text, fontsize=fs, fontname=_FONT,
                                     render_mode=3, rotate=rotation)  # fmt: skip
            else:
                morph = (origin, pymupdf.Matrix(w / tl, 1))
                pdf_page.insert_text(origin, text, fontsize=fs, fontname=_FONT,
                                     render_mode=3, morph=morph)  # fmt: skip
            placed += 1
    return placed


def _image_bytes(path: Path, frame: int) -> tuple[bytes, int, int] | None:
    """Encoded image bytes for ``frame`` of ``path`` (JPEG passthrough, else PNG)."""
    from PIL import Image

    try:
        with Image.open(path) as im:
            n = getattr(im, "n_frames", 1)
            if im.format == "JPEG" and n == 1:
                return path.read_bytes(), im.width, im.height
            im.seek(min(frame, n - 1))
            fr = im.convert("RGB") if im.mode not in ("RGB", "L", "1") else im.copy()
            buf = io.BytesIO()
            fr.save(buf, format="PNG", optimize=False)
            return buf.getvalue(), fr.width, fr.height
    except (OSError, ValueError):
        return None


def _append_document(out: Any, r: ExtractionResult, warnings: list[str]) -> None:
    import pymupdf

    doc = r.document
    src = Path(doc.source_path)
    if doc.kind == DocumentKind.PDF and src.is_file():
        with pymupdf.open(str(src)) as srcpdf:
            for page in doc.pages:
                if not 0 <= page.index < srcpdf.page_count:
                    warnings.append(f"{doc.name}: page {page.index + 1} not in source PDF")
                    continue
                out.insert_pdf(srcpdf, from_page=page.index, to_page=page.index)
                if not page.text_layer_used:
                    add_text_layer(out[out.page_count - 1], page)
        return
    for page in doc.pages:
        dpi = page.dpi or 300
        w_pt, h_pt = page.width * 72.0 / dpi, page.height * 72.0 / dpi
        if w_pt <= 0 or h_pt <= 0:
            w_pt, h_pt = 595.0, 842.0
        candidates = [Path(page.source_image)] if page.source_image else []
        if doc.kind != DocumentKind.PDF:
            candidates.append(src)
        img = None
        for c in candidates:
            if c.is_file():
                frame = 0 if c != src else page.index
                img = _image_bytes(c, frame)
                if img:
                    break
        pdf_page = out.new_page(width=w_pt, height=h_pt)
        if img:
            pdf_page.insert_image(pdf_page.rect, stream=img[0])
        else:
            warnings.append(f"{doc.name}: page {page.index + 1} image not found; text only")
        add_text_layer(pdf_page, page)


def write_searchable_pdf(results: list[ExtractionResult], path: Path, ctx: Ctx) -> list[Path]:
    """Write one PDF containing every page of ``results`` (in order)."""
    import pymupdf

    warnings: list[str] = ctx.options.setdefault("_warnings", [])
    out = pymupdf.open()
    try:
        for r in results:
            _append_document(out, r, warnings)
        if out.page_count == 0:
            out.new_page()
        out.set_metadata({"producer": "Quarry", "creator": "Quarry",
                          "title": ", ".join(r.document.name for r in results)[:200]})  # fmt: skip
        with atomic_path(path) as tmp:
            out.save(str(tmp), garbage=3, deflate=True)
    finally:
        out.close()
    return [path]
