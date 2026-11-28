"""Field-template results (``extract.apply_template_batch`` rows) as CSV, XLSX or JSON."""

from __future__ import annotations

import csv
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from quarry.core.platform import sanitize_filename

from ._common import atomic_path, clean_xml_text, to_number, write_text_atomic

__all__ = ["TEMPLATE_ROW_FORMATS", "template_columns", "write_template_rows"]

TEMPLATE_ROW_FORMATS = ("csv", "xlsx", "json")
_FIXED = ("source", "name")
_MISSING = "_missing"


def template_columns(
    rows: Sequence[dict[str, Any]], fields: Sequence[str] | None = None
) -> list[str]:
    """Column order: ``source``, ``name``, the template fields, then ``_missing``.

    ``fields`` (the template's field names, in template order) wins; otherwise columns
    are collected from the rows in first-seen order.
    """
    cols: list[str] = list(_FIXED)
    names = (
        list(fields)
        if fields is not None
        else [k for r in rows for k in r if k not in _FIXED and k != _MISSING]
    )
    for k in names:
        if k not in cols:
            cols.append(k)
    cols.append(_MISSING)
    return cols


def _cell(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, list | tuple):
        return "; ".join(str(x) for x in v)
    return v


def write_template_rows(
    rows: Sequence[dict[str, Any]],
    path: Path,
    fmt: str | None = None,
    *,
    fields: Sequence[str] | None = None,
    template_name: str | None = None,
    bom: bool = False,
) -> Path:
    """Write one row per document (``apply_template_batch`` output) to ``path``.

    Args:
        rows: dicts with ``source``, ``name``, one key per field and ``_missing``.
        path: output file. A directory gets ``fields.<fmt>``.
        fmt: ``csv`` | ``xlsx`` | ``json``; default from the file suffix (else ``csv``).
        fields: template field names, to fix the column order (and keep columns for
            fields that matched nowhere).
        template_name: stored in the JSON payload / XLSX sheet title.
        bom: CSV with a UTF-8 BOM (Excel on Windows).

    Returns:
        The path written. Values are normalized strings; XLSX stores numeric-looking
        values as numbers.
    """
    path = Path(path)
    if fmt is None:
        fmt = path.suffix.lower().lstrip(".") or "csv"
    fmt = fmt.lower()
    if fmt not in TEMPLATE_ROW_FORMATS:
        raise ValueError(f"unsupported template export format {fmt!r} (use csv, xlsx or json)")
    if path.is_dir() or not path.suffix:
        path = path / f"fields.{fmt}"
    path = path.with_name(sanitize_filename(path.name))
    cols = template_columns(rows, fields)

    if fmt == "json":
        payload = {
            "template": template_name,
            "columns": cols,
            "rows": [{c: r.get(c, [] if c == _MISSING else None) for c in cols} for r in rows],
        }
        return write_text_atomic(path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    if fmt == "csv":
        with (
            atomic_path(path) as tmp,
            open(tmp, "w", encoding="utf-8-sig" if bom else "utf-8", newline="") as fh,
        ):
            w = csv.writer(fh, lineterminator="\n")
            w.writerow(cols)
            for r in rows:
                w.writerow([_cell(r.get(c)) for c in cols])
        return path

    import openpyxl
    from openpyxl.styles import Font

    wb = openpyxl.Workbook()
    ws = wb.active
    title = clean_xml_text(template_name or "Fields")
    for ch in "[]:*?/\\":
        title = title.replace(ch, " ")
    ws.title = title.strip()[:31] or "Fields"
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        values: list[Any] = []
        formats: list[str | None] = []
        for c in cols:
            v, nf = _cell(r.get(c)), None
            if isinstance(v, str):
                v = clean_xml_text(v)
                num = to_number(v) if c not in _FIXED else None
                if num is not None:
                    v, nf = num
            values.append(v)
            formats.append(nf)
        ws.append(values)
        for cell, nf in zip(ws[ws.max_row], formats, strict=True):
            if nf:
                cell.number_format = nf
    ws.freeze_panes = "A2"
    for i, c in enumerate(cols, 1):
        width = max([len(str(c))] + [len(str(_cell(r.get(c)))) for r in rows[:200]])
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = min(60, width + 2)
    with atomic_path(path) as tmp:
        wb.save(str(tmp))
    return path
