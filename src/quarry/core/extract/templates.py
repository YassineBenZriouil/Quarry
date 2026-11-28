"""User-defined field templates: extract custom fields (e.g. "Invoice Total") across a batch.

A template is JSON (UTF-8)::

    {
      "name": "Supplier invoices",          # required
      "description": "optional text",
      "version": 1,
      "fields": [                            # required, >= 1
        {
          "name": "Invoice Total",           # required, unique within the template
          "anchor": ["Total TTC", "Total"],  # label(s) to look for (string or list) ...
          "direction": "auto",               # "right" | "below" | "auto" (right, then below)
          "type": "amount",                  # value type, see VALUE_TYPES
          "value_regex": null,               # optional: custom regex for the value
          "pages": "all",                    # "all" | "first" | "last" | [0, 2] (0-based)
          "occurrence": "first",             # "first" | "last" | "all"
          "required": false,
          "default": null
        },
        {
          "name": "Order",
          "regex": "Order\\\\s*#\\\\s*(\\\\d+)", # ... or a regex over the page text
          "group": 1,                         # capture group (int or name); default 1 if
                                              # the pattern has groups, else 0
          "flags": "i",                       # any of "i", "m", "s"
          "type": "text"
        }
      ]
    }

Each field has exactly one of ``anchor`` or ``regex``. Anchors match case-, accent- and
whitespace-insensitively; earlier anchors in the list win. Results are KEY_VALUE
entities whose ``key`` is the field name and ``normalized`` the typed value.
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from quarry.core.models import Document, Entity, EntityKind, ExtractionResult

from .entities import _AMOUNT_POST, _AMOUNT_PRE, _DATE_PATTERNS, _EMAIL, _IBAN, _PERCENT
from .normalize import iban_is_valid, normalize_phone, parse_amount, parse_date, parse_number
from .textindex import PageText, build_document_text

__all__ = [
    "VALUE_TYPES",
    "FieldRule",
    "Template",
    "TemplateError",
    "validate_template",
    "load_template",
    "save_template",
    "extract_fields",
    "apply_template",
    "apply_template_batch",
]

VALUE_TYPES = ("text", "amount", "number", "date", "email", "phone", "iban", "percentage", "id")
_DIRECTIONS = ("right", "below", "auto")
_OCCURRENCES = ("first", "last", "all")


class TemplateError(ValueError):
    """Raised for an invalid template (message lists every problem)."""


@dataclass(slots=True)
class FieldRule:
    """One template field: an anchor rule or a regex rule plus a value type."""

    name: str
    anchor: list[str] = field(default_factory=list)
    regex: str | None = None
    group: int | str | None = None
    flags: str = ""
    direction: str = "auto"
    type: str = "text"
    value_regex: str | None = None
    pages: str | list[int] = "all"
    occurrence: str = "first"
    required: bool = False
    default: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {"name": self.name, "type": self.type}
        if self.regex is not None:
            d.update(regex=self.regex, group=self.group, flags=self.flags)
        else:
            d.update(anchor=list(self.anchor), direction=self.direction)
            if self.value_regex:
                d["value_regex"] = self.value_regex
        d.update(pages=self.pages, occurrence=self.occurrence, required=self.required)
        if self.default is not None:
            d["default"] = self.default
        return d


@dataclass(slots=True)
class Template:
    """A named set of :class:`FieldRule`."""

    name: str
    fields: list[FieldRule] = field(default_factory=list)
    description: str = ""
    version: int = 1

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "fields": [f.to_dict() for f in self.fields],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Template:
        """Build and validate a template; raises :class:`TemplateError` when invalid."""
        errors = validate_template(d)
        if errors:
            raise TemplateError("; ".join(errors))
        rules = []
        for f in d["fields"]:
            anchor = f.get("anchor") or []
            rules.append(
                FieldRule(
                    name=f["name"],
                    anchor=[anchor] if isinstance(anchor, str) else list(anchor),
                    regex=f.get("regex"),
                    group=f.get("group"),
                    flags=f.get("flags", "") or "",
                    direction=f.get("direction", "auto"),
                    type=f.get("type", "text"),
                    value_regex=f.get("value_regex"),
                    pages=f.get("pages", "all"),
                    occurrence=f.get("occurrence", "first"),
                    required=bool(f.get("required", False)),
                    default=f.get("default"),
                )
            )
        return cls(
            name=d["name"],
            fields=rules,
            description=d.get("description", "") or "",
            version=int(d.get("version", 1)),
        )


def validate_template(d: Any) -> list[str]:
    """Return a list of human-readable problems (empty when the template is valid)."""
    errs: list[str] = []
    if not isinstance(d, dict):
        return ["template must be a JSON object"]
    if not isinstance(d.get("name"), str) or not d["name"].strip():
        errs.append("'name' must be a non-empty string")
    fields = d.get("fields")
    if not isinstance(fields, list) or not fields:
        return [*errs, "'fields' must be a non-empty list"]
    seen: set[str] = set()
    for i, f in enumerate(fields):
        where = f"fields[{i}]"
        if not isinstance(f, dict):
            errs.append(f"{where} must be an object")
            continue
        name = f.get("name")
        if not isinstance(name, str) or not name.strip():
            errs.append(f"{where}.name must be a non-empty string")
        elif name in seen:
            errs.append(f"{where}.name '{name}' is duplicated")
        else:
            seen.add(name)
        has_regex, has_anchor = f.get("regex") is not None, bool(f.get("anchor"))
        if has_regex == has_anchor:
            errs.append(f"{where} needs exactly one of 'regex' or 'anchor'")
        if has_regex:
            try:
                rx = re.compile(f["regex"], _flags(f.get("flags", "")))
                g = f.get("group")
                if isinstance(g, int) and g > rx.groups:
                    errs.append(f"{where}.group {g} > number of groups ({rx.groups})")
                if isinstance(g, str) and g not in rx.groupindex:
                    errs.append(f"{where}.group '{g}' is not a named group")
            except (re.error, TypeError, ValueError) as exc:
                errs.append(f"{where}.regex is invalid: {exc}")
        if has_anchor:
            a = f["anchor"]
            if not (
                isinstance(a, str) or (isinstance(a, list) and all(isinstance(x, str) for x in a))
            ):
                errs.append(f"{where}.anchor must be a string or list of strings")
        if f.get("value_regex") is not None:
            try:
                re.compile(f["value_regex"])
            except (re.error, TypeError) as exc:
                errs.append(f"{where}.value_regex is invalid: {exc}")
        if f.get("type", "text") not in VALUE_TYPES:
            errs.append(f"{where}.type must be one of {', '.join(VALUE_TYPES)}")
        if f.get("direction", "auto") not in _DIRECTIONS:
            errs.append(f"{where}.direction must be one of {', '.join(_DIRECTIONS)}")
        if f.get("occurrence", "first") not in _OCCURRENCES:
            errs.append(f"{where}.occurrence must be one of {', '.join(_OCCURRENCES)}")
        pages = f.get("pages", "all")
        if not (pages in ("all", "first", "last") or (
            isinstance(pages, list) and all(isinstance(p, int) and p >= 0 for p in pages)
        )):  # fmt: skip
            errs.append(f"{where}.pages must be 'all', 'first', 'last' or a list of indices")
    return errs


def load_template(path: Path) -> Template:
    """Read and validate a template JSON file (UTF-8)."""
    return Template.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def save_template(template: Template, path: Path) -> Path:
    """Write ``template`` as pretty UTF-8 JSON; returns the path."""
    p = Path(path)
    p.write_text(
        json.dumps(template.to_dict(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return p


# --------------------------------------------------------------------------- matching


def _flags(s: str) -> int:
    out = 0
    for ch in s or "":
        out |= {"i": re.IGNORECASE, "m": re.MULTILINE, "s": re.DOTALL}.get(ch.lower(), 0)
    return out


def _fold(s: str) -> tuple[str, list[int]]:
    """Lower-case, accent-free copy of ``s`` + map folded index -> original index."""
    out: list[str] = []
    idx: list[int] = []
    for i, ch in enumerate(s):
        f = "".join(
            c for c in unicodedata.normalize("NFKD", ch) if not unicodedata.combining(c)
        ).lower()
        for c in f:
            out.append(c)
            idx.append(i)
    return "".join(out), idx


def _anchor_rx(anchor: str) -> re.Pattern[str]:
    folded, _ = _fold(anchor.strip())
    parts = [re.escape(p) for p in folded.split()]
    return re.compile(r"(?<!\w)" + r"\s*".join(parts) + r"(?!\w)")


_NUMBER_RX = re.compile(r"[-+]?\d[\d  .,]*\d|\d")
_ID_RX = re.compile(r"[A-Za-z0-9][A-Za-z0-9/_.\-]*\d[A-Za-z0-9/_\-]*|\d+")
_PHONE_RX = re.compile(r"(?:\+|00)?\(?\d[\d ().\-]{5,}\d")


def _typed_value(s: str, typ: str, value_regex: str | None) -> tuple[int, int, str | None] | None:
    """Find a value of ``typ`` in ``s``: (start, end, normalized) or None."""
    if value_regex:
        m = re.search(value_regex, s)
        if not m:
            return None
        g = 1 if m.re.groups else 0
        return m.start(g), m.end(g), _normalize(m.group(g), typ)
    if typ == "text":
        stripped = s.lstrip(" \t:：#-–—=").rstrip()
        if not stripped:
            return None
        start = len(s) - len(s.lstrip(" \t:：#-–—="))
        return start, start + len(stripped), " ".join(stripped.split())
    if typ == "amount":
        best = None
        for rx in (_AMOUNT_PRE, _AMOUNT_POST):
            m = rx.search(s)
            if m and (best is None or m.start() < best.start()):
                best = m
        if best:
            return best.start(), best.end(), parse_amount(best.group("num"), best.group("cur"))
        m = _NUMBER_RX.search(s)
        if m:
            norm = parse_amount(m.group(0), None)
            return (m.start(), m.end(), norm) if norm else None
        return None
    if typ == "date":
        found = []
        for rx in _DATE_PATTERNS:
            for m in rx.finditer(s):
                iso = parse_date(m.group(0))
                if iso:
                    found.append((m.start(), m.end(), iso))
        return min(found) if found else None
    rx_map = {
        "number": _NUMBER_RX,
        "email": _EMAIL,
        "iban": _IBAN,
        "percentage": _PERCENT,
        "id": _ID_RX,
        "phone": _PHONE_RX,
    }
    for m in rx_map[typ].finditer(s):
        norm = _normalize(m.group(0), typ)
        if norm is not None:
            return m.start(), m.end(), norm
    return None


def _normalize(v: str, typ: str) -> str | None:
    v = v.strip()
    if typ == "amount":
        for rx in (_AMOUNT_PRE, _AMOUNT_POST):
            m = rx.search(v)
            if m:
                return parse_amount(m.group("num"), m.group("cur"))
        return parse_amount(v, None)
    if typ == "number":
        n = parse_number(v)
        return None if n is None else f"{n:.10g}"
    if typ == "date":
        return parse_date(v)
    if typ == "email":
        return v.lower()
    if typ == "phone":
        return normalize_phone(v)
    if typ == "iban":
        compact = re.sub(r"\s", "", v).upper()
        return compact if iban_is_valid(compact) else None
    if typ == "percentage":
        n = parse_number(v.replace("%", "").replace(",", "."))
        return None if n is None else f"{n:g}%"
    return " ".join(v.split())


def _select_pages(pages: list[PageText], spec: str | list[int]) -> list[PageText]:
    if spec == "first":
        return pages[:1]
    if spec == "last":
        return pages[-1:]
    if isinstance(spec, list):
        return [p for p in pages if p.page in spec]
    return pages


def _entity(rule: FieldRule, pt: PageText, s: int, e: int, norm: str | None) -> Entity:
    bbox, wconf = pt.locate(s, e)
    conf = 0.8 * (wconf if wconf is not None else 1.0) * (1.0 if norm is not None else 0.6)
    return Entity(
        kind=EntityKind.KEY_VALUE,
        value=pt.text[s:e],
        normalized=norm,
        page=pt.page,
        bbox=bbox,
        confidence=round(conf, 3),
        key=rule.name,
    )


def _regex_matches(rule: FieldRule, pages: list[PageText]) -> list[Entity]:
    rx = re.compile(rule.regex or "", _flags(rule.flags))
    group = rule.group if rule.group is not None else (1 if rx.groups else 0)
    out = []
    for pt in pages:
        for m in rx.finditer(pt.text):
            if m.group(group) is None:
                continue
            s, e = m.span(group)
            out.append(_entity(rule, pt, s, e, _normalize(m.group(group), rule.type)))
    return out


def _below_line(pt: PageText, li: int, a_start: int, a_end: int) -> tuple[int, int] | None:
    """Text span of the line visually below the anchor (or the next line in text order)."""
    _s, _e, line = pt.lines[li]
    abox, _ = pt.locate(a_start, a_end)
    if abox is not None and line.bbox is not None:
        best = None
        for j, (s2, e2, ln2) in enumerate(pt.lines):
            if j == li or ln2.bbox is None:
                continue
            b = ln2.bbox
            dy = b.y0 - line.bbox.y0
            overlap = min(b.x1, abox.x1 + abox.width) - max(b.x0, abox.x0 - abox.width)
            near = 0.5 * line.bbox.height < dy < 4 * max(1.0, line.bbox.height)
            if near and overlap > 0 and (best is None or dy < best[0]):
                best = (dy, s2, e2)
        if best:
            return best[1], best[2]
    if li + 1 < len(pt.lines):
        return pt.lines[li + 1][0], pt.lines[li + 1][1]
    return None


def _right_lines(pt: PageText, li: int) -> list[tuple[int, int]]:
    """Lines in other blocks on the same visual row, to the right of line ``li``."""
    line = pt.lines[li][2]
    if line.bbox is None:
        return []
    out = []
    for j, (s2, e2, ln2) in enumerate(pt.lines):
        b = ln2.bbox
        if j == li or b is None or b.x0 < line.bbox.x1 - 2:
            continue
        overlap = min(b.y1, line.bbox.y1) - max(b.y0, line.bbox.y0)
        if overlap > 0.5 * min(b.height, line.bbox.height):
            out.append((b.x0, s2, e2))
    return [(s, e) for _x, s, e in sorted(out)]


def _anchor_matches(rule: FieldRule, pages: list[PageText]) -> list[Entity]:
    out: list[Entity] = []
    for anchor in rule.anchor:
        rx = _anchor_rx(anchor)
        for pt in pages:
            for li, (ls, le, _ln) in enumerate(pt.lines):
                folded, idx = _fold(pt.text[ls:le])
                for m in rx.finditer(folded):
                    a_start = ls + idx[m.start()]
                    a_end = ls + idx[m.end() - 1] + 1
                    spans: list[tuple[int, int]] = []
                    if rule.direction in ("right", "auto"):
                        spans.append((a_end, le))
                        spans.extend(_right_lines(pt, li))
                    if rule.direction in ("below", "auto"):
                        below = _below_line(pt, li, a_start, a_end)
                        if below:
                            spans.append(below)
                    for s, e in spans:
                        hit = _typed_value(pt.text[s:e], rule.type, rule.value_regex)
                        if hit:
                            out.append(_entity(rule, pt, s + hit[0], s + hit[1], hit[2]))
                            break
        if out:  # earlier anchors win
            break
    return out


def extract_fields(
    document: Document, template: Template, *, pages: list[PageText] | None = None
) -> dict[str, list[Entity]]:
    """All matches of every template field: ``{field name: [Entity, ...]}``.

    ``occurrence`` is applied (``first``/``last`` keep one match). Missing fields with
    a ``default`` yield one entity with that value, ``page=None`` and confidence 0.
    """
    all_pages = pages if pages is not None else build_document_text(document)
    out: dict[str, list[Entity]] = {}
    for rule in template.fields:
        sel = _select_pages(all_pages, rule.pages)
        found = _regex_matches(rule, sel) if rule.regex is not None else _anchor_matches(rule, sel)
        if rule.regex is None:
            found.sort(key=lambda e: (e.page or 0, e.bbox.y0 if e.bbox else 0))
        if found and rule.occurrence == "first":
            found = found[:1]
        elif found and rule.occurrence == "last":
            found = found[-1:]
        if not found and rule.default is not None:
            found = [
                Entity(kind=EntityKind.KEY_VALUE, value=rule.default,
                       normalized=_normalize(rule.default, rule.type), confidence=0.0,
                       key=rule.name)
            ]  # fmt: skip
        out[rule.name] = found
    return out


def apply_template(
    document: Document, template: Template, *, pages: list[PageText] | None = None
) -> dict[str, Entity | None]:
    """First (or only) match per field: ``{field name: Entity | None}``."""
    return {
        k: (v[0] if v else None) for k, v in extract_fields(document, template, pages=pages).items()
    }


def apply_template_batch(
    items: list[Document] | list[ExtractionResult], template: Template
) -> list[dict[str, Any]]:
    """Run ``template`` over many documents; one flat row per document.

    Row keys: ``"source"`` (path), ``"name"`` (file name), one key per field (normalized
    value, falling back to the raw value; ``None`` when not found; ``"; "``-joined for
    ``occurrence: "all"``) and ``"_missing"`` (names of required fields not found).
    Suitable for a CSV/XLSX "fields" export.
    """
    rows: list[dict[str, Any]] = []
    for it in items:
        doc = it.document if isinstance(it, ExtractionResult) else it
        found = extract_fields(doc, template)
        row: dict[str, Any] = {"source": doc.source_path, "name": doc.name}
        missing = []
        for rule in template.fields:
            ents = found.get(rule.name, [])
            vals = [e.normalized if e.normalized is not None else e.value for e in ents]
            row[rule.name] = "; ".join(vals) if vals else None
            if rule.required and not ents:
                missing.append(rule.name)
        row["_missing"] = missing
        rows.append(row)
    return rows
