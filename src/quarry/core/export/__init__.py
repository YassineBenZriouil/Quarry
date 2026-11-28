"""Export: write ExtractionResults to txt, md, json, csv, xlsx, docx, searchable PDF, hOCR.

Contract (architecture §5)::

    FORMATS: tuple[ExportFormat, ...]
    write(result_or_results, fmt, path, options=None) -> list[Path]
    write_many(results, target: ExportTarget) -> list[Path]
    available_formats() -> list[FormatInfo]      # for the UI export dialog
    write_template_rows(rows, path, fmt)         # field-template rows -> csv|xlsx|json

Path semantics for :func:`write`:

* one result and ``path`` is a file path (has a suffix, not an existing directory):
  write exactly there (subject to the ``overwrite`` policy);
* ``path`` is a directory (exists as one, or has no suffix): file names come from
  ``name_template`` (per document) or ``merged_name`` (when ``merge`` is on);
* several results, ``merge`` off: one file per document in the directory (``path``'s
  parent when ``path`` looks like a file); ``merge`` on: one file at ``path``.

:func:`write_many` follows :class:`ExportTarget`: ``path`` is a directory unless
``options["single_file"]`` (alias of ``merge``) is true, in which case it is the file.
All names go through ``platform.sanitize_filename``; files are written atomically
(temp file + ``os.replace``) as UTF-8 with ``\\n`` line endings.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from quarry.core.models import ExtractionResult
from quarry.core.pipeline_types import ExportFormat, ExportTarget

from ._common import COMMON_OPTIONS, Ctx, OptionSpec, doc_stem, render_name
from .office_formats import write_csv, write_docx, write_xlsx
from .pdf_formats import write_searchable_pdf
from .template_rows import TEMPLATE_ROW_FORMATS, template_columns, write_template_rows
from .text_formats import classic_text, write_hocr, write_json, write_md, write_txt

__all__ = [
    "FORMATS",
    "FormatInfo",
    "OptionSpec",
    "COMMON_OPTIONS",
    "available_formats",
    "format_info",
    "default_options",
    "write",
    "write_many",
    "classic_text",
    "write_template_rows",
    "template_columns",
    "TEMPLATE_ROW_FORMATS",
]

FORMATS: tuple[ExportFormat, ...] = tuple(ExportFormat)

_WRITERS: dict[ExportFormat, Callable[[list[ExtractionResult], Path, Ctx], list[Path]]] = {
    ExportFormat.TXT: write_txt,
    ExportFormat.MD: write_md,
    ExportFormat.JSON: write_json,
    ExportFormat.CSV: write_csv,
    ExportFormat.XLSX: write_xlsx,
    ExportFormat.DOCX: write_docx,
    ExportFormat.SEARCHABLE_PDF: write_searchable_pdf,
    ExportFormat.HOCR: write_hocr,
}
# Writers that derive several file names themselves (they call Ctx.resolve per file).
_SELF_RESOLVING = {ExportFormat.CSV}


@dataclass(frozen=True, slots=True)
class FormatInfo:
    """Description of one export format for the UI."""

    format: ExportFormat
    display_name: str
    description: str
    extension: str
    options: tuple[OptionSpec, ...]  # format-specific options (COMMON_OPTIONS apply too)
    multi_file: bool = False  # may write several files per document

    def to_dict(self) -> dict[str, Any]:
        return {
            "format": self.format.value,
            "display_name": self.display_name,
            "description": self.description,
            "extension": self.extension,
            "multi_file": self.multi_file,
            "options": [o.to_dict() for o in self.options],
            "common_options": [o.to_dict() for o in COMMON_OPTIONS],
        }


_O = OptionSpec
_INFOS: dict[ExportFormat, FormatInfo] = {
    ExportFormat.TXT: FormatInfo(
        ExportFormat.TXT, "Plain text",
        "Recognized text. 'Classic' reproduces the original app's extracted_text.txt "
        "(--- name --- headers, all files in one file).",
        ".txt",
        (
            _O("preset", "Style", "choice", "plain", ("plain", "classic", "layout"),
               "plain: text in reading order; classic: legacy format, merged by default; "
               "layout: tables rendered as aligned columns."),
            _O("page_separator", "Page separator", "choice", "formfeed",
               ("formfeed", "blank", "marker"),
               "Between pages: form feed (\\f), a blank line, or a '--- Page N ---' marker."),
        ),
    ),
    ExportFormat.MD: FormatInfo(
        ExportFormat.MD, "Markdown",
        "Headings per file and page, tables as GitHub-flavoured Markdown tables.", ".md",
        (
            _O("layout", "Place tables in reading order", "bool", True),
            _O("page_headings", "Page headings", "bool", True),
            _O("include_metadata", "Include metadata line", "bool", True),
            _O("include_entities", "Include entities table", "bool", True),
        ),
    ),
    ExportFormat.JSON: FormatInfo(
        ExportFormat.JSON, "JSON",
        "Full structured result (pages, blocks, lines, words, tables, entities); "
        "re-importable with ExtractionResult.from_dict.", ".json",
        (
            _O("indent", "Indent", "int", 2, help="0 for compact output."),
            _O("include_words", "Include word boxes", "bool", True),
        ),
    ),
    ExportFormat.CSV: FormatInfo(
        ExportFormat.CSV, "CSV",
        "Tables (one CSV per table or combined), entities or text lines.", ".csv",
        (
            _O("content", "Content", "choice", "auto",
               ("auto", "tables", "entities", "text", "all"),
               "auto: tables if any were detected, otherwise entities."),
            _O("tables_mode", "Tables", "choice", "separate", ("separate", "combined"),
               "separate: one file per table; combined: one file with source columns."),
            _O("delimiter", "Delimiter", "choice", "comma", ("comma", "semicolon", "tab")),
            _O("bom", "Excel-compatible (UTF-8 BOM)", "bool", False,
               "Write utf-8-sig so Excel on Windows detects UTF-8."),
        ),
        multi_file=True,
    ),
    ExportFormat.XLSX: FormatInfo(
        ExportFormat.XLSX, "Excel workbook",
        "Summary sheet, one sheet per table, Entities and Text sheets; numbers typed.",
        ".xlsx",
        (
            _O("numbers_as_numbers", "Store numbers as numbers", "bool", True),
            _O("include_summary", "Summary sheet", "bool", True),
            _O("include_entities", "Entities sheet", "bool", True),
            _O("include_text", "Text sheet", "bool", True),
        ),
    ),
    ExportFormat.DOCX: FormatInfo(
        ExportFormat.DOCX, "Word document",
        "Headings, paragraphs and real Word tables.", ".docx",
        (
            _O("page_breaks", "Page breaks between pages", "bool", True),
            _O("reflow_paragraphs", "Reflow paragraphs", "bool", False,
               "Join lines into flowing paragraphs instead of keeping line breaks."),
            _O("include_metadata", "Include metadata line", "bool", True),
            _O("include_entities", "Include entities table", "bool", True),
        ),
    ),
    ExportFormat.SEARCHABLE_PDF: FormatInfo(
        ExportFormat.SEARCHABLE_PDF, "Searchable PDF",
        "Original page images with an invisible, selectable text layer. PDFs that "
        "already had text are copied as-is.", ".pdf", (),
    ),
    ExportFormat.HOCR: FormatInfo(
        ExportFormat.HOCR, "hOCR",
        "Standard hOCR (XHTML) with page/block/line/word boxes and confidences.", ".hocr", (),
    ),
}  # fmt: skip


def available_formats() -> list[FormatInfo]:
    """All export formats with display names, descriptions and option specs."""
    return [_INFOS[f] for f in FORMATS]


def format_info(fmt: ExportFormat | str) -> FormatInfo:
    """:class:`FormatInfo` for one format."""
    return _INFOS[ExportFormat(fmt)]


def default_options(fmt: ExportFormat | str) -> dict[str, Any]:
    """Default option values (common + format-specific) for ``fmt``."""
    info = format_info(fmt)
    return {o.key: o.default for o in (*COMMON_OPTIONS, *info.options)}


def _resolve_options(fmt: ExportFormat, options: dict[str, Any] | None) -> dict[str, Any]:
    given = dict(options or {})
    opts = default_options(fmt)
    if "single_file" in given and "merge" not in given:
        given["merge"] = bool(given["single_file"])
    if fmt == ExportFormat.TXT and given.get("preset") == "classic":
        opts["merge"] = True
        opts["merged_name"] = "extracted_text"
    opts.update(given)
    opts["merge"] = bool(opts.get("merge"))
    return opts


def _looks_like_dir(path: Path) -> bool:
    return path.is_dir() or not path.suffix


def _run(
    fmt: ExportFormat, groups: list[tuple[list[ExtractionResult], Path]], ctx: Ctx
) -> list[Path]:
    writer = _WRITERS[fmt]
    out: list[Path] = []
    for results, target in groups:
        if fmt in _SELF_RESOLVING:
            out.extend(writer(results, target, ctx))
            continue
        final = ctx.resolve(target)
        if final is not None:
            out.extend(writer(results, final, ctx))
    return out


def _plan(
    results: list[ExtractionResult],
    fmt: ExportFormat,
    path: Path,
    opts: dict[str, Any],
    force_dir: bool | None,
) -> list[tuple[list[ExtractionResult], Path]]:
    as_dir = _looks_like_dir(path) if force_dir is None else force_dir
    first = doc_stem(results[0].document) if results else "export"
    if opts["merge"] or (len(results) == 1 and not as_dir):
        if as_dir:
            name = render_name(str(opts.get("merged_name") or "{name}"), fmt, name=first)
            return [(results, path / name)]
        return [(results, path)]
    directory = path if as_dir else path.parent
    template = str(opts.get("name_template") or "{name}")
    return [
        ([r], directory / render_name(template, fmt, name=doc_stem(r.document), index=i))
        for i, r in enumerate(results, 1)
    ]


def write(
    result: ExtractionResult | Sequence[ExtractionResult],
    fmt: ExportFormat | str,
    path: Path,
    options: dict[str, Any] | None = None,
    *,
    _force_dir: bool | None = None,
) -> list[Path]:
    """Export one result (or a batch) in ``fmt``; returns the files written.

    Args:
        result: one :class:`ExtractionResult` or a sequence of them.
        fmt: an :class:`ExportFormat` (or its string value, e.g. ``"searchable-pdf"``).
        path: output file or directory (see module docstring).
        options: common options (``merge``, ``name_template``, ``merged_name``,
            ``overwrite``) plus format options — see :func:`available_formats`. Unknown
            keys are ignored. The caller's dict is never modified.

    Returns:
        Paths written, in order. Skipped files (``overwrite="skip"``) are omitted.
    """
    fmt = ExportFormat(fmt)
    results = [result] if isinstance(result, ExtractionResult) else list(result)
    if not results:
        return []
    opts = _resolve_options(fmt, options)
    ctx = Ctx(options=opts)
    return _run(fmt, _plan(results, fmt, Path(path), opts, _force_dir), ctx)


def write_many(results: list[ExtractionResult], target: ExportTarget) -> list[Path]:
    """Export ``results`` to ``target`` (directory unless ``options['single_file']``)."""
    opts = dict(target.options)
    if "single_file" in opts or "merge" in opts:
        single = bool(opts.get("single_file", opts.get("merge")))
        opts["merge"] = single
        return write(results, target.format, target.path, opts, _force_dir=not single)
    # Directory target; the format's default decides merging (TXT "classic" merges).
    return write(results, target.format, target.path, opts, _force_dir=True)
