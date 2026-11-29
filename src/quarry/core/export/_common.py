"""Shared export helpers: option schema, file naming, overwrite policy, atomic writes."""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from quarry.core.models import Document, ExtractionResult
from quarry.core.pipeline_types import ExportFormat
from quarry.core.platform import sanitize_filename

__all__ = [
    "OptionSpec",
    "COMMON_OPTIONS",
    "Ctx",
    "atomic_path",
    "write_text_atomic",
    "render_name",
    "doc_stem",
    "to_number",
    "clean_xml_text",
]


@dataclass(frozen=True, slots=True)
class OptionSpec:
    """One export option, described for building the UI export dialog."""

    key: str
    label: str
    type: str  # "bool" | "choice" | "int" | "str"
    default: Any
    choices: tuple[str, ...] = ()
    help: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "type": self.type,
            "default": self.default,
            "choices": list(self.choices),
            "help": self.help,
        }


COMMON_OPTIONS: tuple[OptionSpec, ...] = (
    OptionSpec(
        "merge", "Merge into one file", "bool", False,
        help="One output for the whole batch instead of one file per document.",
    ),
    OptionSpec(
        "name_template", "File name", "str", "{name}",
        help="Per-document name. Placeholders: {name} (input file stem), {date} "
        "(YYYY-MM-DD), {index} (1-based; {index:03d} pads), {format}.",
    ),
    OptionSpec(
        "merged_name", "Merged file name", "str", "quarry-export-{date}",
        help="Name of the merged file (same placeholders; {name} is the first document).",
    ),
    OptionSpec(
        "overwrite", "If the file exists", "choice", "overwrite",
        choices=("overwrite", "rename", "skip"),
        help="rename appends ' (1)', ' (2)'...; skip leaves the existing file untouched.",
    ),
)  # fmt: skip


def doc_stem(doc: Document) -> str:
    """Input file name without extension (``"scan.page1"`` for ``scan.page1.png``).

    Plain string handling, not ``PurePath(...).stem``: on Windows that would parse
    ``a:b.png`` as drive ``a:`` + ``b.png``. The result is sanitized by ``render_name``.
    """
    name = doc.name
    stem, dot, _ext = name.rpartition(".")
    return (stem if dot and stem else name) or "document"


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return "{" + key + "}"


def render_name(
    template: str, fmt: ExportFormat, *, name: str, index: int = 1, when: datetime | None = None
) -> str:
    """Render a file-name template and sanitize it, appending ``fmt.extension``."""
    when = when or datetime.now()
    values = _SafeDict(name=name, date=when.strftime("%Y-%m-%d"), index=index, format=fmt.value)
    try:
        rendered = template.format_map(values)
    except (ValueError, IndexError, KeyError, AttributeError):
        rendered = name
    rendered = rendered.strip() or name
    ext = fmt.extension
    if rendered.lower().endswith(ext):
        rendered = rendered[: -len(ext)]
    return sanitize_filename(rendered + ext)


def _renamed(path: Path) -> Path:
    i = 1
    while True:
        cand = path.with_name(f"{path.stem} ({i}){path.suffix}")
        if not cand.exists():
            return cand
        i += 1


@dataclass(slots=True)
class Ctx:
    """Per-call export context: options + overwrite policy + names already produced."""

    options: dict[str, Any]
    used: set[str] = field(default_factory=set)
    skipped: list[Path] = field(default_factory=list)

    def resolve(self, path: Path) -> Path | None:
        """Apply the overwrite policy (and in-batch de-duplication) to ``path``.

        Returns the path to write, or None when the file must be skipped.
        """
        path = path.with_name(sanitize_filename(path.name))
        key = os.path.normcase(str(path))
        if key in self.used:  # two inputs mapped to the same name in this batch
            i = 2
            while True:
                cand = path.with_name(f"{path.stem} ({i}){path.suffix}")
                if os.path.normcase(str(cand)) not in self.used and not cand.exists():
                    path = cand
                    break
                i += 1
        elif path.exists():
            policy = self.options.get("overwrite", "overwrite")
            if policy == "skip":
                self.skipped.append(path)
                return None
            if policy == "rename":
                path = _renamed(path)
        self.used.add(os.path.normcase(str(path)))
        return path


@contextmanager
def atomic_path(final: Path) -> Iterator[Path]:
    """Yield a temp path next to ``final``; on success it atomically replaces ``final``."""
    final.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".quarry-", suffix=final.suffix, dir=final.parent)
    os.close(fd)
    tmp_path = Path(tmp)
    try:
        yield tmp_path
        os.replace(tmp_path, final)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def write_text_atomic(final: Path, text: str, encoding: str = "utf-8") -> Path:
    """Write ``text`` verbatim (``\\n`` line endings, no translation) atomically."""
    with atomic_path(final) as tmp, open(tmp, "w", encoding=encoding, newline="") as fh:
        fh.write(text)
    return final


_NUM_RE = re.compile(
    r"^(?P<neg>[-−(])?\s*(?P<pre>[€$£¥]|EUR|USD|MAD|GBP|CHF)?\s*"
    r"(?P<num>\d{1,3}(?:[   ,.']\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)?)\s*"
    r"(?P<post>%|[€$£¥]|EUR|USD|MAD|DHS?|GBP|CHF)?\s*\)?$",
    re.IGNORECASE,
)


def to_number(text: str) -> tuple[float | int, str | None] | None:
    """Parse a cell string into ``(number, number_format)`` for spreadsheets, else None.

    Keeps strings with leading zeros (``007``, phone numbers) and long digit runs
    (> 15 digits, ids) as text. ``"42%"`` -> ``(0.42, "0%")``; ``"3.50"`` ->
    ``(3.5, "0.00")``; ``"1 234,56 €"`` -> ``(1234.56, '#,##0.00 "€"')``.
    """
    from quarry.core.extract.normalize import parse_number

    s = text.strip()
    m = _NUM_RE.match(s)
    if not m:
        return None
    num = m.group("num")
    digits = re.sub(r"\D", "", num)
    if len(digits) > 15 or (len(digits) > 1 and num[0] == "0" and not re.match(r"0[.,]", num)):
        return None
    v = parse_number(num)
    if v is None:
        return None
    if m.group("neg"):
        v = -v
    pre, post = m.group("pre"), m.group("post")
    if post == "%":
        decimals = len(re.split(r"[.,]", num)[-1]) if re.search(r"[.,]\d+$", num) else 0
        return v / 100, "0." + "0" * decimals + "%" if decimals else "0%"
    frac = re.search(r"[.,](\d+)$", num)
    decimals = 0
    if frac and (len(frac.group(1)) != 3 or v != int(v)):
        decimals = len(frac.group(1))
    cur = pre or post
    if cur:
        return v, '#,##0.00 "' + cur + '"'
    if decimals:
        return v, "0." + "0" * decimals
    return (int(v) if v == int(v) else v), None


_ILLEGAL_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")


def clean_xml_text(s: str) -> str:
    """Remove characters XML 1.0 cannot hold (form feeds, NUL...) for docx/xlsx/hocr."""
    return _ILLEGAL_XML.sub("", s)


Writer = Callable[[list[ExtractionResult], Path, Ctx], list[Path]]
