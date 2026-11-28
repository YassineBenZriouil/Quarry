"""Tabular/office writers: CSV, XLSX (openpyxl) and DOCX (python-docx).

Page numbers in these human-facing formats are 1-based.
"""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any

from quarry.core.corrections import corrected_blocks, corrections
from quarry.core.layout.render import layout_items
from quarry.core.models import Block, BlockKind, ExtractionResult, Table

from ._common import Ctx, atomic_path, clean_xml_text, doc_stem, to_number

__all__ = ["write_csv", "write_xlsx", "write_docx", "ENTITY_COLUMNS", "TEXT_COLUMNS"]

ENTITY_COLUMNS = [
    "source", "page", "kind", "key", "value", "normalized", "confidence", "x0", "y0", "x1", "y1",
]  # fmt: skip
TEXT_COLUMNS = ["source", "page", "block", "line", "text", "confidence"]

_DELIMS = {"comma": ",", "semicolon": ";", "tab": "\t", ",": ",", ";": ";", "\t": "\t"}


def _entity_rows(results: list[ExtractionResult]) -> list[list[Any]]:
    rows = []
    for r in results:
        for e in r.entities:
            b = e.bbox.to_list() if e.bbox else [None] * 4
            rows.append(
                [r.document.name, None if e.page is None else e.page + 1, e.kind.value,
                 e.key, e.value, e.normalized, e.confidence, *b]
            )  # fmt: skip
    return rows


def _text_rows(results: list[ExtractionResult]) -> list[list[Any]]:
    """One row per text line. A page the user corrected yields its corrected lines
    (paragraph = block, no confidence) instead of the recognized ones."""
    rows = []
    for r in results:
        fixed = corrections(r.document)
        for p in r.document.pages:
            if p.index in fixed:
                for bi, para in enumerate(corrected_blocks(fixed[p.index]), 1):
                    for li, text in enumerate(para, 1):
                        rows.append([r.document.name, p.index + 1, bi, li, text, None])
                continue
            for bi, b in enumerate(p.blocks, 1):
                lines = b.lines or []
                if not lines and b.text:
                    rows.append([r.document.name, p.index + 1, bi, 1, b.text, b.confidence])
                for li, ln in enumerate(lines, 1):
                    rows.append([r.document.name, p.index + 1, bi, li, ln.text, ln.confidence])
    return rows


def _tables(results: list[ExtractionResult]) -> list[tuple[ExtractionResult, int, int, Table]]:
    """(result, page index, table number within the document, table)."""
    out = []
    for r in results:
        k = 0
        for p in r.document.pages:
            for t in p.tables:
                k += 1
                out.append((r, p.index, k, t))
    return out


# --------------------------------------------------------------------------- csv


def _write_csv_file(path: Path, header: list[str] | None, rows: list[list[Any]], ctx: Ctx) -> Path:
    enc = "utf-8-sig" if ctx.options.get("bom", False) else "utf-8"
    delim = _DELIMS.get(ctx.options.get("delimiter", "comma"), ",")
    with atomic_path(path) as tmp, open(tmp, "w", encoding=enc, newline="") as fh:
        w = csv.writer(fh, delimiter=delim, lineterminator="\n")
        if header:
            w.writerow(header)
        w.writerows(["" if v is None else v for v in row] for row in rows)
    return path


def write_csv(results: list[ExtractionResult], path: Path, ctx: Ctx) -> list[Path]:
    """CSV export. ``content``: auto | tables | entities | text | all.

    ``tables_mode`` ``separate`` writes one CSV per table (``<stem>_p<page>_t<n>.csv``;
    just ``<stem>.csv`` when there is exactly one table); ``combined`` writes one CSV
    with ``source, page, table, row`` columns followed by the cells. Merged batches
    always use ``combined``. ``auto`` = tables when there are any, else entities.
    """
    opts = ctx.options
    content = opts.get("content", "auto")
    tables = _tables(results)
    if content == "auto":
        content = "tables" if tables else "entities"
    written: list[Path] = []

    def emit(p: Path, header: list[str] | None, rows: list[list[Any]]) -> None:
        target = ctx.resolve(p)
        if target is not None:
            written.append(_write_csv_file(target, header, rows, ctx))

    if content in ("tables", "all"):
        combined = opts.get("tables_mode", "separate") == "combined" or len(results) > 1
        if combined or not tables:
            n = max((t.n_cols for *_x, t in tables), default=0)
            header = ["source", "page", "table", "row", *[f"col_{i + 1}" for i in range(n)]]
            rows = [
                [r.document.name, pi + 1, k, ri + 1, *row]
                for r, pi, k, t in tables
                for ri, row in enumerate(t.grid())
            ]
            emit(path, header, rows)
        elif len(tables) == 1:
            emit(path, None, tables[0][3].grid())
        else:
            for _r, pi, k, t in tables:
                emit(path.with_name(f"{path.stem}_p{pi + 1}_t{k}{path.suffix}"), None, t.grid())
    if content == "entities":
        emit(path, ENTITY_COLUMNS, _entity_rows(results))
    elif content == "all":
        emit(path.with_name(f"{path.stem}_entities{path.suffix}"), ENTITY_COLUMNS,
             _entity_rows(results))  # fmt: skip
    if content == "text":
        emit(path, TEXT_COLUMNS, _text_rows(results))
    return written


# --------------------------------------------------------------------------- xlsx

_SHEET_BAD = re.compile(r"[\[\]:*?/\\]")


def _sheet_title(wb: Any, base: str) -> str:
    base = _SHEET_BAD.sub("_", base).strip("'") or "Sheet"
    title = base[:31]
    existing = {ws.title.lower() for ws in wb.worksheets}
    i = 2
    while title.lower() in existing:
        suffix = f" ({i})"
        title = base[: 31 - len(suffix)] + suffix
        i += 1
    return title


def _xl_value(v: Any, numbers: bool) -> tuple[Any, str | None]:
    if isinstance(v, str):
        v = clean_xml_text(v)
        if numbers:
            parsed = to_number(v)
            if parsed is not None:
                return parsed
    return v, None


def _style_sheet(ws: Any, header_rows: int = 1, max_width: int = 60) -> None:
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    if header_rows:
        fill = PatternFill("solid", start_color="FFE8EEF4", end_color="FFE8EEF4")
        for row in ws.iter_rows(min_row=1, max_row=header_rows):
            for c in row:
                c.font = Font(bold=True)
                c.fill = fill
                c.alignment = Alignment(vertical="center")
        ws.freeze_panes = ws.cell(row=header_rows + 1, column=1)
    widths: dict[int, int] = {}
    for row in ws.iter_rows():
        for c in row:
            if c.value is None:
                continue
            n = max((len(s) for s in str(c.value).splitlines()), default=0)
            widths[c.column] = max(widths.get(c.column, 0), n)
    for col, n in widths.items():
        ws.column_dimensions[get_column_letter(col)].width = min(max_width, max(8, n + 2))


def _append(ws: Any, values: list[Any], numbers: bool) -> None:
    ws.append([_xl_value(v, numbers)[0] for v in values])
    if numbers:
        r = ws.max_row
        for i, v in enumerate(values, 1):
            fmt = _xl_value(v, numbers)[1]
            if fmt:
                ws.cell(row=r, column=i).number_format = fmt


def write_xlsx(results: list[ExtractionResult], path: Path, ctx: Ctx) -> list[Path]:
    """Workbook: Summary, one sheet per table, Entities, Text.

    Header rows are bold/filled and frozen, columns auto-sized; numeric strings become
    numbers (with a matching number format) when ``numbers_as_numbers`` is on.
    Spanning table cells are merged.
    """
    from openpyxl import Workbook

    opts = ctx.options
    numbers = bool(opts.get("numbers_as_numbers", True))
    wb = Workbook()
    summary = wb.active
    summary.title = "Summary"
    tables = _tables(results)
    if opts.get("include_summary", True):
        summary.append(
            ["File", "Path", "Pages", "Engine", "Mean confidence", "Tables", "Entities",
             "Document type", "Created"]
        )  # fmt: skip
        for r in results:
            d = r.document
            confs = [p.mean_confidence for p in d.pages if p.mean_confidence is not None]
            doc_type = next((e.value for e in r.entities if e.key == "document_type"), None)
            summary.append(
                [d.name, d.source_path, d.page_count,
                 ", ".join(sorted({p.engine for p in d.pages if p.engine})),
                 round(sum(confs) / len(confs), 4) if confs else None,
                 sum(len(p.tables) for p in d.pages), len(r.entities), doc_type,
                 d.created_at.strftime("%Y-%m-%d %H:%M:%S")]
            )  # fmt: skip
        for row in summary.iter_rows(min_row=2, min_col=5, max_col=5):
            for c in row:
                c.number_format = "0.0%"
        _style_sheet(summary)
    else:
        wb.remove(summary)

    multi = len(results) > 1
    for r, pi, k, t in tables:
        base = f"{doc_stem(r.document)} T{k}" if multi else f"Table {k} (p{pi + 1})"
        ws = wb.create_sheet(_sheet_title(wb, base))
        for row in t.grid():
            _append(ws, row, numbers)
        for c in t.cells:
            if c.row_span > 1 or c.col_span > 1:
                ws.merge_cells(
                    start_row=c.row + 1, start_column=c.col + 1,
                    end_row=c.row + c.row_span, end_column=c.col + c.col_span,
                )  # fmt: skip
        n_header = len(t.header_rows) if t.header_rows == list(range(len(t.header_rows))) else 0
        _style_sheet(ws, header_rows=n_header)

    if opts.get("include_entities", True):
        ws = wb.create_sheet(_sheet_title(wb, "Entities"))
        ws.append([c.capitalize() if len(c) > 2 else c for c in ENTITY_COLUMNS])
        for row in _entity_rows(results):
            ws.append([clean_xml_text(v) if isinstance(v, str) else v for v in row])
        _style_sheet(ws)
    if opts.get("include_text", True):
        ws = wb.create_sheet(_sheet_title(wb, "Text"))
        ws.append([c.capitalize() for c in TEXT_COLUMNS])
        for row in _text_rows(results):
            ws.append([clean_xml_text(v) if isinstance(v, str) else v for v in row])
        _style_sheet(ws, max_width=100)
    if not wb.worksheets:
        wb.create_sheet("Empty")
    with atomic_path(path) as tmp:
        wb.save(str(tmp))
    return [path]


# --------------------------------------------------------------------------- docx


def _docx_table(doc: Any, t: Table) -> None:
    grid = t.grid()
    if not grid or t.n_cols == 0:
        return
    table = doc.add_table(rows=t.n_rows, cols=t.n_cols)
    table.style = "Table Grid"
    for c in t.cells:
        if c.row_span > 1 or c.col_span > 1:
            end_r = min(t.n_rows, c.row + c.row_span) - 1
            end_c = min(t.n_cols, c.col + c.col_span) - 1
            table.cell(c.row, c.col).merge(table.cell(end_r, end_c))
    headers = set(t.header_rows)
    for c in t.cells:
        if not (0 <= c.row < t.n_rows and 0 <= c.col < t.n_cols):
            continue
        cell = table.cell(c.row, c.col)
        run = cell.paragraphs[0].add_run(clean_xml_text(c.text))
        if c.row in headers or c.is_header:
            run.bold = True


def _docx_block(doc: Any, b: Block, reflow: bool) -> None:
    text = clean_xml_text(b.text).strip()
    if not text:
        return
    if b.kind == BlockKind.TITLE:
        doc.add_heading(" ".join(text.split()), level=3)
        return
    if b.kind == BlockKind.LIST:
        for ln in text.splitlines():
            if ln.strip():
                doc.add_paragraph(ln.strip().lstrip("-*• ").strip(), style="List Bullet")
        return
    _docx_lines(doc, [ln.strip() for ln in text.splitlines() if ln.strip()], reflow)


def _docx_lines(doc: Any, lines: list[str], reflow: bool) -> None:
    lines = [ln for ln in lines if ln]
    if not lines:
        return
    para = doc.add_paragraph()
    if reflow:
        joined = ""
        for ln in lines:
            if joined.endswith("-") and ln[:1].islower():
                joined = joined[:-1] + ln
            else:
                joined = f"{joined} {ln}" if joined else ln
        para.add_run(joined)
        return
    for i, ln in enumerate(lines):
        run = para.add_run(ln)
        if i < len(lines) - 1:
            run.add_break()


def write_docx(results: list[ExtractionResult], path: Path, ctx: Ctx) -> list[Path]:
    """Word document: heading per file and page, paragraphs, real Word tables."""
    import docx
    from docx.enum.text import WD_BREAK

    opts = ctx.options
    reflow = bool(opts.get("reflow_paragraphs", False))
    d = docx.Document()
    d.core_properties.title = ", ".join(r.document.name for r in results)[:250]
    d.core_properties.author = "Quarry"
    for ri, r in enumerate(results):
        doc = r.document
        if ri and opts.get("page_breaks", True):
            d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        d.add_heading(clean_xml_text(doc.name), level=1)
        if opts.get("include_metadata", True):
            engines = ", ".join(sorted({p.engine for p in doc.pages if p.engine}))
            meta = f"{doc.page_count} page(s)" + (f" · engine: {engines}" if engines else "")
            d.add_paragraph().add_run(meta).italic = True
        fixed = corrections(doc)
        for pi, p in enumerate(doc.pages):
            if pi and opts.get("page_breaks", True):
                d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
            if doc.page_count > 1:
                d.add_heading(f"Page {p.index + 1}", level=2)
            if p.index in fixed:  # user-corrected text replaces the recognized layout
                for para in corrected_blocks(fixed[p.index]):
                    _docx_lines(d, [clean_xml_text(ln).strip() for ln in para], reflow)
                continue
            for it in layout_items(p):
                if isinstance(it, Table):
                    _docx_table(d, it)
                    d.add_paragraph()
                else:
                    _docx_block(d, it, reflow)
        if opts.get("include_entities", True) and r.entities:
            d.add_heading("Entities", level=2)
            t = d.add_table(rows=1, cols=5)
            t.style = "Table Grid"
            for cell, h in zip(t.rows[0].cells, ["Kind", "Key", "Value", "Normalized", "Page"],
                               strict=True):  # fmt: skip
                cell.paragraphs[0].add_run(h).bold = True
            for e in r.entities:
                row = t.add_row().cells
                vals = [e.kind.value, e.key or "", e.value, e.normalized or "",
                        "" if e.page is None else str(e.page + 1)]  # fmt: skip
                for cell, v in zip(row, vals, strict=True):
                    cell.text = clean_xml_text(v)
    with atomic_path(path) as tmp:
        d.save(str(tmp))
    return [path]
