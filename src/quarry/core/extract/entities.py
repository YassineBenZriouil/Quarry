"""Regex-based entity extraction with normalization and word-level geometry.

Kinds produced (``EntityKind`` + ``Entity.key`` for kinds the enum does not name):

========================  ==================  =========================================
what                      kind                key / normalized
========================  ==================  =========================================
e-mail                    EMAIL               lower-cased address
URL                       URL                 ``https://`` added to ``www.`` links
phone                     PHONE               ``+<digits>`` (E.164-like) or digits
date                      DATE                ISO ``YYYY-MM-DD``
money                     AMOUNT              ``"1234.56 EUR"`` (``"42.00"`` w/o currency)
IBAN (checksum-valid)     IBAN                compact upper-case IBAN
percentage                OTHER               key ``"percentage"``, ``"20.5%"``
EU VAT number             OTHER               key ``"vat_id"``, compact id
tax / company id          OTHER               key ``"tax_id"``, compact id (value has label)
invoice/order number      OTHER               key ``"invoice_number"``, the id
``Label: value``          KEY_VALUE           key = label; normalized date/amount/number
document type             OTHER               key ``"document_type"`` (see classify)
========================  ==================  =========================================
"""

from __future__ import annotations

import contextlib
import re
from dataclasses import dataclass
from datetime import datetime

from quarry.core.models import Document, Entity, EntityKind

from .normalize import (
    iban_is_valid,
    normalize_phone,
    parse_amount,
    parse_date,
    parse_number,
    strip_accents,
)
from .textindex import PageText, build_document_text

__all__ = ["entities", "find_entities", "OTHER_KEYS"]

OTHER_KEYS = ("percentage", "vat_id", "tax_id", "invoice_number", "document_type")

# --------------------------------------------------------------------------- patterns

_EMAIL = re.compile(
    r"(?<![\w.+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
)
_URL = re.compile(r"(?<![\w@])(?:https?://|www\.)[^\s<>\"'`]+", re.IGNORECASE)

_PHONE_INTL = re.compile(
    r"(?<![\w+])(?:\+|00)[1-9]\d{0,2}[ .\-]?(?:\(0\)[ .\-]?)?"
    r"(?:\(?\d{1,4}\)?[ .\-]?){1,5}\d{2,4}(?!\w)"
)
_PHONE_NAT = re.compile(r"(?<![\w.,])0[1-9](?:[ .\-]?\d{2}){4}(?![\w])")
_PHONE_NANP = re.compile(
    r"(?<![\w.])\(\d{3}\)[ ]?\d{3}[ .\-]\d{4}(?!\w)|(?<![\w.])\d{3}-\d{3}-\d{4}(?!\w)"
)

_MONTH_WORDS = sorted(
    {
        "january", "jan", "janvier", "janv", "february", "feb", "febr", "fevrier",
        "février", "fevr", "févr", "fev", "fév", "march", "mar", "mars", "april", "apr",
        "avril", "avr", "may", "mai", "june", "jun", "juin", "july", "jul", "juillet",
        "juil", "august", "aug", "aout", "août", "september", "sep", "sept", "septembre",
        "october", "oct", "octobre", "november", "nov", "novembre", "december", "dec",
        "decembre", "décembre", "déc",
    },
    key=len,
    reverse=True,
)  # fmt: skip
_MONTHS_RE = "|".join(_MONTH_WORDS)
_DATE_PATTERNS = [
    re.compile(
        r"(?<![\d\-])\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?(?:\.\d+)?"
        r"(?:Z|[+-]\d{2}:?\d{2})?)?(?![\d\-])"
    ),
    re.compile(r"(?<![\d/])\d{4}/\d{1,2}/\d{1,2}(?![\d/])"),
    re.compile(r"(?<![\d.,/\-])\d{1,2}([./\-])\d{1,2}\1(?:\d{4}|\d{2})(?![\d/\-]|[.,]\d)"),
    re.compile(
        rf"(?<!\w)\d{{1,2}}(?:er|st|nd|rd|th)?\.?[ \t]+(?:{_MONTHS_RE})\.?,?[ \t]+\d{{4}}(?!\d)",
        re.IGNORECASE,
    ),
    re.compile(
        rf"(?<!\w)(?:{_MONTHS_RE})\.?[ \t]+\d{{1,2}}(?:st|nd|rd|th)?,?[ \t]+\d{{4}}(?!\d)",
        re.IGNORECASE,
    ),
]

_NUM = r"\d{1,3}(?:[ \u00a0\u202f'’.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?"
_CUR_CODES = r"(?:EUR|USD|GBP|MAD|CHF|CAD|AUD|JPY|CNY|XOF|TND|DZD|DHS?|Dhs?|dhs?)\b"
_AMOUNT_PRE = re.compile(
    rf"(?P<cur>US\$|[€$£¥₹]|{_CUR_CODES})[ \t\u00a0]?(?P<num>-?(?:{_NUM}))(?![\d])"
)
_AMOUNT_POST = re.compile(
    rf"(?<![\d.,])(?P<num>-?(?:{_NUM}))[ \t\u00a0]?(?P<cur>[€$£¥₹]|{_CUR_CODES})"
)
_PERCENT = re.compile(r"(?<![\w.,])[-+]?\d{1,3}(?:[.,]\d{1,3})?[ \t\u00a0]?%")

_IBAN = re.compile(r"(?<![A-Z0-9])[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]){11,30}")

_VAT_EU = re.compile(
    r"(?<![A-Z0-9])(?:ATU\d{8}|BE[01]\d{9}|BG\d{9,10}|CY\d{8}[A-Z]|CZ\d{8,10}|DE\d{9}|"
    r"DK\d{8}|EE\d{9}|EL\d{9}|ES[A-Z0-9]\d{7}[A-Z0-9]|FI\d{8}|FR[A-HJ-NP-Z0-9]{2}\d{9}|"
    r"HR\d{11}|HU\d{8}|IE\d{7}[A-W][A-I]?|IT\d{11}|LT(?:\d{12}|\d{9})|LU\d{8}|LV\d{11}|"
    r"MT\d{8}|NL\d{9}B\d{2}|PL\d{10}|PT\d{9}|RO\d{2,10}|SE\d{12}|SI\d{8}|SK\d{10}|"
    r"GB(?:\d{12}|\d{9})|CHE[-.]?\d{3}\.?\d{3}\.?\d{3})(?![A-Z0-9])"
)
_TAX_VALUE = r"(?P<id>(?:[A-Z]{2,3}[ ]?)?\d[\dA-Z .\-/]{3,24}[\dA-Z])"
_TAX_LABEL_CI = re.compile(
    r"(?i:\b(?:N[°º]\s*)?(?:VAT(?:[ \t]*(?:Reg(?:istration)?|ID))?|TVA(?:[ \t]*intra"
    r"(?:communautaire)?)?|Tax[ \t]*ID|USt-?IdNr\.?|Steuer-?Nr\.?)\b)\.?[ \t]*"
    r"(?:(?i:No|Nr|Number|N[°º])\.?)?[ \t]*[:#]?[ \t]*" + _TAX_VALUE
)
_TAX_LABEL_CS = re.compile(
    r"\b(?:ICE|IF|RC|SIRET|SIREN|TIN|EIN|NIF|CIF|RFC|ABN|GSTIN|GST|TVA|NIPT|NINEA|CNSS)\b\.?"
    r"[ \t]*(?:(?:No|N[°º]|Nr)\.?)?[ \t]*[:#]?[ \t]*" + _TAX_VALUE
)
_INVOICE = re.compile(
    r"(?i:\b(?:invoice|facture|inv|bill|receipt|re[çc]u|order|commande|devis|quote|"
    r"quotation|avoir|credit[ \t]note|bon[ \t]de[ \t]commande|ticket)\b)\.?[ \t]*"
    r"(?:(?i:no|n[°ºo]|nr|number|num(?:[ée]ro)?|ref(?:erence)?|#)\.?)?[ \t]*[:#]?[ \t]*"
    r"(?P<id>[A-Za-z0-9][A-Za-z0-9/_.\-]*\d[A-Za-z0-9/_\-]*)"
)

_KV = re.compile(
    r"^[ \t]*(?P<key>[^\W\d_][^:：\n]{0,40}?)[ \t]*[:：][ \t]*(?P<val>\S[^\n]*?)[ \t]*$"
)
_MONEY_KEYS = (
    r"sous[- ]?total|sub[- ]?total|total(?:[ \t]+(?:ttc|ht|tva|due|amount|net|general|"
    r"g[ée]n[ée]ral|[àa][ \t]+payer))?|montant(?:[ \t]+\w+)?|amount(?:[ \t]+due)?|"
    r"balance(?:[ \t]+due)?|net[ \t]+[àa][ \t]+payer|tva|vat|tax|ttc|ht|grand[ \t]+total"
)
_KV_NOCOLON = re.compile(
    rf"^[ \t]*(?P<key>(?i:{_MONEY_KEYS}))[ \t]+(?P<val>[-+]?(?:US\$|[€$£])?[ \t]?\d[\d \u00a0.,]*"
    rf"(?:[ \t]?(?:[€$£]|{_CUR_CODES}))?)[ \t]*$"
)
_MONEY_KEY_RE = re.compile(rf"^(?i:{_MONEY_KEYS})$")

_BASE_CONF = {
    "email": 0.95,
    "url": 0.9,
    "iban": 1.0,
    "vat_id": 0.85,
    "tax_id": 0.75,
    "invoice_number": 0.8,
    "date": 0.9,
    "phone": 0.75,
    "amount": 0.85,
    "percentage": 0.9,
    "key_value": 0.7,
}


@dataclass(slots=True)
class _Cand:
    start: int
    end: int
    kind: EntityKind
    value: str
    normalized: str | None
    tag: str  # base-confidence key / OTHER key
    key: str | None = None


def _trim_url(s: str) -> str:
    s = s.rstrip(".,;:!?'\"")
    while s and s[-1] in ")]}" and s.count(s[-1]) > s.count({")": "(", "]": "[", "}": "{"}[s[-1]]):
        s = s[:-1].rstrip(".,;:!?")
    return s


def _iban_candidates(text: str) -> list[_Cand]:
    out = []
    for m in _IBAN.finditer(text):
        raw = m.group(0)
        best: int | None = None
        compact = 0
        for i, ch in enumerate(raw):
            if ch != " ":
                compact += 1
                if compact >= 15 and iban_is_valid(raw[: i + 1]):
                    best = i + 1
        if best is not None:
            val = raw[:best]
            out.append(
                _Cand(m.start(), m.start() + best, EntityKind.IBAN, val,
                      val.replace(" ", "").upper(), "iban")
            )  # fmt: skip
    return out


def _compact_id(s: str) -> str:
    return re.sub(r"[\s.\-/]", "", s).upper()


def _candidates(text: str, *, dayfirst: bool, cc: str | None) -> list[_Cand]:
    """All typed candidates in priority order (earlier wins on overlap)."""
    c: list[_Cand] = []
    for m in _EMAIL.finditer(text):
        v = m.group(0).rstrip(".")
        c.append(_Cand(m.start(), m.start() + len(v), EntityKind.EMAIL, v, v.lower(), "email"))
    for m in _URL.finditer(text):
        v = _trim_url(m.group(0))
        if len(v) < 5:
            continue
        norm = v if v.lower().startswith("http") else "https://" + v
        c.append(_Cand(m.start(), m.start() + len(v), EntityKind.URL, v, norm, "url"))
    c.extend(_iban_candidates(text))
    for m in _VAT_EU.finditer(text):
        v = m.group(0)
        c.append(_Cand(m.start(), m.end(), EntityKind.OTHER, v, _compact_id(v), "vat_id", "vat_id"))
    for rx in (_TAX_LABEL_CI, _TAX_LABEL_CS):
        for m in rx.finditer(text):
            ident = m.group("id").strip()
            if sum(ch.isdigit() for ch in ident) < 4 or parse_date(ident) is not None:
                continue
            end = m.start("id") + len(m.group("id").rstrip())
            c.append(_Cand(m.start(), end, EntityKind.OTHER, text[m.start() : end],
                           _compact_id(ident), "tax_id", "tax_id"))  # fmt: skip
    for m in _INVOICE.finditer(text):
        ident = m.group("id").rstrip(".-/")
        if len(ident) < 3 or parse_date(ident) is not None:
            continue
        s = m.start("id")
        c.append(_Cand(s, s + len(ident), EntityKind.OTHER, ident, ident, "invoice_number",
                       "invoice_number"))  # fmt: skip
    for rx in _DATE_PATTERNS:
        for m in rx.finditer(text):
            iso = parse_date(m.group(0), dayfirst=dayfirst)
            if iso and rx is _DATE_PATTERNS[0] and len(m.group(0)) > 10:
                with contextlib.suppress(ValueError):
                    iso = datetime.fromisoformat(m.group(0).replace(" ", "T")).isoformat()
            if iso:
                c.append(_Cand(m.start(), m.end(), EntityKind.DATE, m.group(0), iso, "date"))
    for rx in (_PHONE_INTL, _PHONE_NANP, _PHONE_NAT):
        for m in rx.finditer(text):
            raw = m.group(0).strip(" .-")
            norm = normalize_phone(raw.replace("(0)", ""), cc)
            if norm:
                s = m.start() + m.group(0).index(raw)
                c.append(_Cand(s, s + len(raw), EntityKind.PHONE, raw, norm, "phone"))
    for rx in (_AMOUNT_PRE, _AMOUNT_POST):
        for m in rx.finditer(text):
            norm = parse_amount(m.group("num"), m.group("cur"))
            if norm:
                c.append(_Cand(m.start(), m.end(), EntityKind.AMOUNT, m.group(0), norm, "amount"))
    for m in _PERCENT.finditer(text):
        v = parse_number(re.sub(r"[%\s\u00a0]", "", m.group(0)).replace(",", "."))
        if v is not None:
            c.append(_Cand(m.start(), m.end(), EntityKind.OTHER, m.group(0), f"{v:g}%",
                           "percentage", "percentage"))  # fmt: skip
    return c


def _normalize_value(val: str, *, dayfirst: bool) -> str:
    iso = parse_date(val, dayfirst=dayfirst)
    if iso:
        return iso
    for rx in (_AMOUNT_PRE, _AMOUNT_POST):
        m = rx.fullmatch(val.strip())
        if m:
            norm = parse_amount(m.group("num"), m.group("cur"))
            if norm:
                return norm
    n = parse_number(val)
    if n is not None and not re.match(r"^0\d", val.strip()):
        return f"{n:.10g}"
    return " ".join(val.split())


def _key_values(pt: PageText, *, dayfirst: bool) -> list[_Cand]:
    out: list[_Cand] = []
    for start, end, _ln in pt.lines:
        line = pt.text[start:end]
        m = _KV.match(line) or _KV_NOCOLON.match(line)
        if not m:
            continue
        key = " ".join(m.group("key").split())
        val = m.group("val")
        if len(key.split()) > 6 or key.lower().rstrip("s") in ("http", "https", "ftp"):
            continue
        vs = start + m.start("val")
        out.append(_Cand(vs, vs + len(val), EntityKind.KEY_VALUE, val,
                         _normalize_value(val, dayfirst=dayfirst), "key_value", key))  # fmt: skip
        if _MONEY_KEY_RE.match(strip_accents(key)) or _MONEY_KEY_RE.match(key):
            n = parse_number(re.sub(r"[^\d.,\s\u00a0\-]", "", val))
            if n is not None:
                out.append(_Cand(vs, vs + len(val), EntityKind.AMOUNT, val, f"{n:.2f}",
                                 "amount"))  # fmt: skip
    return out


def _resolve(cands: list[_Cand]) -> list[_Cand]:
    taken: list[tuple[int, int]] = []
    out = []
    for c in cands:
        if any(c.start < e and s < c.end for s, e in taken):
            continue
        taken.append((c.start, c.end))
        out.append(c)
    return out


def find_entities(
    pt: PageText, *, dayfirst: bool = True, default_country_code: str | None = None
) -> list[Entity]:
    """Entities on one page's text (see module docstring for kinds)."""
    typed = _resolve(_candidates(pt.text, dayfirst=dayfirst, cc=default_country_code))
    kvs = _key_values(pt, dayfirst=dayfirst)
    typed_spans = [(c.start, c.end, c.kind) for c in typed]
    # Money amounts inferred from "Total 42.00" only when no explicit amount covers them.
    kvs = [
        k
        for k in kvs
        if k.kind != EntityKind.AMOUNT
        or not any(
            k.start < e and s < k.end and kind == EntityKind.AMOUNT for s, e, kind in typed_spans
        )  # fmt: skip
    ]
    out: list[Entity] = []
    for c in sorted(typed + kvs, key=lambda c: (c.start, c.kind != EntityKind.KEY_VALUE)):
        bbox, wconf = pt.locate(c.start, c.end)
        base = _BASE_CONF.get(c.tag, 0.7)
        conf = round(base * (wconf if wconf is not None else 1.0), 3)
        out.append(
            Entity(kind=c.kind, value=c.value, normalized=c.normalized, page=pt.page,
                   bbox=bbox, confidence=conf, key=c.key)
        )  # fmt: skip
    return out


def entities(
    document: Document,
    *,
    templates: list | None = None,
    dayfirst: bool = True,
    default_country_code: str | None = None,
    classify: bool = True,
) -> list[Entity]:
    """Extract structured entities from every page of ``document``.

    Args:
        document: the OCR'd document (word geometry is used for bboxes when present).
        templates: optional :class:`~quarry.core.extract.templates.Template` objects (or
            template dicts); their fields are appended as KEY_VALUE entities whose key is
            the field name.
        dayfirst: interpret ambiguous ``01/02/2025`` as 1 February (True) or January 2.
        default_country_code: country calling code (``"33"``, ``"212"``) used to turn
            national phone numbers into ``+<cc>...``.
        classify: append one ``OTHER`` entity with key ``"document_type"`` (value = the
            label, normalized = the label, confidence = classifier score).

    Returns:
        Entities ordered by page, then position in the page text.
    """
    pages = build_document_text(document)
    out: list[Entity] = []
    for pt in pages:
        out.extend(find_entities(pt, dayfirst=dayfirst, default_country_code=default_country_code))
    if templates:
        from .templates import Template, extract_fields

        for t in templates:
            tpl = t if isinstance(t, Template) else Template.from_dict(t)
            for found in extract_fields(document, tpl, pages=pages).values():
                out.extend(found)
    if classify:
        from .classify import classify as _classify

        res = _classify(document, entities=out)
        out.append(
            Entity(kind=EntityKind.OTHER, value=res.label, normalized=res.label,
                   confidence=round(res.score, 3), key="document_type")
        )  # fmt: skip
    return out
