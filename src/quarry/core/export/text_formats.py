"""Text-based writers: TXT (plain / classic / layout), Markdown, JSON and hOCR."""

from __future__ import annotations

import html
import json
from pathlib import Path
from typing import Any

from quarry import __version__ as _QUARRY_VERSION
from quarry.core.corrections import classic_text as _classic
from quarry.core.corrections import corrections, document_text
from quarry.core.layout.render import table_to_markdown, to_markdown_layout, to_text_layout
from quarry.core.models import SCHEMA_VERSION, BBox, Document, ExtractionResult, Page

from ._common import Ctx, clean_xml_text, write_text_atomic

__all__ = [
    "classic_text",
    "render_txt",
    "render_markdown",
    "render_json",
    "render_hocr",
    "write_txt",
    "write_md",
    "write_json",
    "write_hocr",
]

# --------------------------------------------------------------------------- txt


def classic_text(results: list[ExtractionResult]) -> str:
    """The original app's ``extracted_text.txt`` format.

    ``Main.py`` wrote ``f"--- {filename} ---\n{text}\n\n"`` for each image, where
    ``filename`` is the base name of the input and ``text`` the raw
    ``pytesseract.image_to_string`` output, which ends with a newline. Quarry writes the
    same bytes around the text: ``text`` is the page text (user corrections applied)
    terminated by ``\n``, pages of a multi-page input separated by ``\f``. The framing
    is byte-exact; the recognized text itself can differ from the old app wherever
    Quarry's preprocessing, engine settings or reading order produce different OCR.
    Files appear in the order given (the CLI/UI sort them naturally; ``Main.py`` used
    ``os.listdir`` order).
    """
    return "".join(f"--- {r.document.name} ---\n{_classic(r.document)}\n\n" for r in results)


def _page_sep(mode: str, n: int) -> str:
    if mode == "blank":
        return "\n\n"
    if mode == "marker":
        return f"\n\n--- Page {n} ---\n\n"
    return "\n\n\f"


def _doc_text(doc: Document, options: dict[str, Any]) -> str:
    layout = options.get("preset") == "layout"
    mode = options.get("page_separator", "formfeed")
    parts = []
    for i, p in enumerate(doc.pages):
        if i:
            parts.append(_page_sep(mode, i + 1))
        fixed = corrections(doc).get(p.index)
        if fixed is not None:
            parts.append(fixed)  # a corrected page has no layout to reproduce
        else:
            parts.append(to_text_layout(p) if layout else p.text)
    return "".join(parts)


def render_txt(results: list[ExtractionResult], options: dict[str, Any]) -> str:
    """Render TXT. ``preset``: ``plain`` (default), ``classic`` or ``layout``."""
    if options.get("preset") == "classic":
        return classic_text(results)
    if len(results) == 1:
        return _doc_text(results[0].document, options) + "\n"
    return "".join(
        f"--- {r.document.name} ---\n{_doc_text(r.document, options)}\n\n" for r in results
    )


def write_txt(results: list[ExtractionResult], path: Path, ctx: Ctx) -> list[Path]:
    return [write_text_atomic(path, render_txt(results, ctx.options))]


# --------------------------------------------------------------------------- markdown


def _md_cell(s: Any) -> str:
    return str("" if s is None else s).replace("|", "\\|").replace("\n", " ")


def _mean_conf(doc: Document) -> float | None:
    vals = [p.mean_confidence for p in doc.pages if p.mean_confidence is not None]
    return sum(vals) / len(vals) if vals else None


def render_markdown(results: list[ExtractionResult], options: dict[str, Any]) -> str:
    """Markdown: ``#`` per file, ``##`` per page, tables as GFM, optional entity table."""
    out: list[str] = []
    for ri, r in enumerate(results):
        doc = r.document
        if ri:
            out.append("---")
        out.append(f"# {doc.name}")
        if options.get("include_metadata", True):
            engines = sorted({p.engine for p in doc.pages if p.engine})
            conf = _mean_conf(doc)
            meta = [f"{doc.page_count} page{'s' if doc.page_count != 1 else ''}"]
            if engines:
                meta.append("engine: " + ", ".join(engines))
            if conf is not None:
                meta.append(f"confidence: {conf:.0%}")
            out.append("_" + " · ".join(meta) + "_")
        headings = options.get("page_headings", True) and doc.page_count > 1
        for p in doc.pages:
            if headings:
                out.append(f"## Page {p.index + 1}")
            fixed = corrections(doc).get(p.index)
            if fixed is not None:
                body = fixed
            else:
                body = to_markdown_layout(p) if options.get("layout", True) else p.text
            if not options.get("layout", True) and p.tables:
                body += "\n\n" + "\n\n".join(table_to_markdown(t) for t in p.tables)
            if body.strip():
                out.append(body)
        if options.get("include_entities", True) and r.entities:
            out.append("## Entities")
            rows = ["| Kind | Key | Value | Normalized | Page |", "| --- | --- | --- | --- | --- |"]
            for e in r.entities:
                page = "" if e.page is None else str(e.page + 1)
                rows.append(
                    f"| {e.kind.value} | {_md_cell(e.key)} | {_md_cell(e.value)} | "
                    f"{_md_cell(e.normalized)} | {page} |"
                )
            out.append("\n".join(rows))
    return "\n\n".join(out) + "\n"


def write_md(results: list[ExtractionResult], path: Path, ctx: Ctx) -> list[Path]:
    return [write_text_atomic(path, render_markdown(results, ctx.options))]


# --------------------------------------------------------------------------- json


def _strip_words(d: dict[str, Any]) -> dict[str, Any]:
    for page in d["document"]["pages"]:
        for block in page["blocks"]:
            for line in block["lines"]:
                line["words"] = []
    return d


def _add_corrections(r: ExtractionResult, d: dict[str, Any]) -> dict[str, Any]:
    """Keep the recognized structure and add the effective (corrected) text next to it:
    ``corrected_text`` on every corrected page, plus ``text`` (effective full text) and
    ``corrected`` at the result level. ``from_dict`` ignores the extra keys."""
    fixed = corrections(r.document)
    for page in d["document"]["pages"]:
        if int(page["index"]) in fixed:
            page["corrected_text"] = fixed[int(page["index"])]
    d["corrected"] = bool(fixed)
    d["text"] = document_text(r.document)
    return d


def render_json(results: list[ExtractionResult], options: dict[str, Any], merged: bool) -> str:
    """``ExtractionResult.to_dict()`` (or ``{"schema_version", "results": [...]}`` merged).

    Each result also carries ``text`` (effective text, user corrections applied) and
    ``corrected``; corrected pages get ``corrected_text`` next to the recognized blocks.
    """
    dicts = [_add_corrections(r, r.to_dict()) for r in results]
    if not options.get("include_words", True):
        dicts = [_strip_words(d) for d in dicts]
    payload: Any = (
        {"schema_version": SCHEMA_VERSION, "generator": "quarry", "results": dicts}
        if merged
        else dicts[0]
    )
    indent = options.get("indent", 2)
    return json.dumps(payload, indent=indent if indent else None, ensure_ascii=False) + "\n"


def write_json(results: list[ExtractionResult], path: Path, ctx: Ctx) -> list[Path]:
    merged = len(results) > 1 or bool(ctx.options.get("merge"))
    return [write_text_atomic(path, render_json(results, ctx.options, merged))]


# --------------------------------------------------------------------------- hocr


def _hbox(b: BBox | None) -> str:
    if b is None:
        return "bbox 0 0 0 0"
    return f"bbox {round(b.x0)} {round(b.y0)} {round(b.x1)} {round(b.y1)}"


def _esc(s: str) -> str:
    return html.escape(clean_xml_text(s), quote=True)


def _hocr_page(p: Page, image: str, pno: int, counters: dict[str, int]) -> list[str]:
    def nid(kind: str) -> str:
        counters[kind] = counters.get(kind, 0) + 1
        return f"{kind}_{counters[kind]}"

    title = f'image "{_esc(image)}"; bbox 0 0 {p.width} {p.height}; ppageno {pno}'
    if p.dpi:
        title += f"; scan_res {p.dpi} {p.dpi}"
    out = [f"  <div class='ocr_page' id='{nid('page')}' title='{title}'>"]
    for b in p.blocks:
        out.append(f"   <div class='ocr_carea' id='{nid('block')}' title='{_hbox(b.bbox)}'>")
        out.append(f"    <p class='ocr_par' id='{nid('par')}' title='{_hbox(b.bbox)}'>")
        for ln in b.lines:
            lt = _hbox(ln.bbox)
            out.append(f"     <span class='ocr_line' id='{nid('line')}' title='{lt}'>")
            words = ln.words or [_LineWord(ln.text, ln.bbox, ln.confidence)]
            for w in words:
                wt = _hbox(w.bbox)
                if w.confidence is not None:
                    wt += f"; x_wconf {round(w.confidence * 100)}"
                out.append(
                    f"      <span class='ocrx_word' id='{nid('word')}' title='{wt}'>"
                    f"{_esc(w.text)}</span>"
                )
            out.append("     </span>")
        out.append("    </p>")
        out.append("   </div>")
    out.append("  </div>")
    return out


class _LineWord:
    __slots__ = ("text", "bbox", "confidence")

    def __init__(self, text: str, bbox: BBox | None, confidence: float | None) -> None:
        self.text, self.bbox, self.confidence = text, bbox, confidence


def render_hocr(results: list[ExtractionResult]) -> str:
    """hOCR 1.2 (XHTML): ocr_page > ocr_carea > ocr_par > ocr_line > ocrx_word."""
    langs = sorted({lang for r in results for p in r.document.pages for lang in p.languages})
    head = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<!DOCTYPE html PUBLIC "-//W3C//DTD XHTML 1.0 Transitional//EN"',
        '    "http://www.w3.org/TR/xhtml1/DTD/xhtml1-transitional.dtd">',
        '<html xmlns="http://www.w3.org/1999/xhtml" xml:lang="en" lang="en">',
        " <head>",
        f"  <title>{_esc(', '.join(r.document.name for r in results))}</title>",
        '  <meta http-equiv="Content-Type" content="text/html;charset=utf-8"/>',
        f"  <meta name='ocr-system' content='quarry {_QUARRY_VERSION}'/>",
        "  <meta name='ocr-capabilities' content='ocr_page ocr_carea ocr_par ocr_line "
        "ocrx_word ocrp_wconf'/>",
    ]
    if langs:
        head.append(f"  <meta name='ocr-langs' content='{_esc(' '.join(langs))}'/>")
    head += [" </head>", " <body>"]
    body: list[str] = []
    counters: dict[str, int] = {}
    for r in results:
        for p in r.document.pages:
            image = p.source_image or r.document.source_path
            body += _hocr_page(p, image, p.index, counters)
    return "\n".join(head + body + [" </body>", "</html>"]) + "\n"


def write_hocr(results: list[ExtractionResult], path: Path, ctx: Ctx) -> list[Path]:
    return [write_text_atomic(path, render_hocr(results))]
