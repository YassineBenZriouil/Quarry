"""Parsers/normalizers for dates, money, numbers, phones, IBANs and percentages.

Every ``parse_*`` function takes the raw matched text and returns the normalized string
(or a value) or ``None`` when the text is not valid.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import date

__all__ = [
    "MONTHS",
    "CURRENCY_SYMBOLS",
    "CURRENCY_CODES",
    "strip_accents",
    "parse_number",
    "parse_date",
    "parse_amount",
    "normalize_phone",
    "iban_is_valid",
    "IBAN_LENGTHS",
]


def strip_accents(s: str) -> str:
    """``"Février"`` -> ``"Fevrier"`` (NFKD, combining marks removed)."""
    return "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))


# Month names/abbreviations (accent-stripped, lower-case) -> month number.
MONTHS: dict[str, int] = {}
_MONTH_NAMES = {
    1: ["january", "jan", "janvier", "janv"],
    2: ["february", "feb", "febr", "fevrier", "fevr", "fev"],
    3: ["march", "mar", "mars"],
    4: ["april", "apr", "avril", "avr"],
    5: ["may", "mai"],
    6: ["june", "jun", "juin"],
    7: ["july", "jul", "juillet", "juil"],
    8: ["august", "aug", "aout"],
    9: ["september", "sep", "sept", "septembre"],
    10: ["october", "oct", "octobre"],
    11: ["november", "nov", "novembre"],
    12: ["december", "dec", "decembre"],
}
for _num, _names in _MONTH_NAMES.items():
    for _n in _names:
        MONTHS[_n] = _num

CURRENCY_SYMBOLS: dict[str, str] = {
    "€": "EUR",
    "$": "USD",
    "US$": "USD",
    "£": "GBP",
    "¥": "JPY",
    "₹": "INR",
    "CHF": "CHF",
    "DH": "MAD",
    "DHS": "MAD",
    "MAD": "MAD",
}
CURRENCY_CODES = frozenset(
    {"EUR", "USD", "GBP", "MAD", "CHF", "CAD", "AUD", "JPY", "CNY", "INR", "XOF", "TND", "DZD"}
)

_SPACES = "    '’"


def parse_number(text: str) -> float | None:
    """Parse a human-formatted number: ``1 234,56`` / ``1,234.56`` / ``1.234,56`` / ``42``.

    The right-most of ``,``/``.`` is the decimal separator when both appear. A single
    separator followed by exactly 3 digits (``1.234``, ``12,500``) is a thousands
    separator; otherwise it is decimal. Returns None when not a number.
    """
    s = text.strip().replace("−", "-")
    neg = s.startswith("-") or (s.startswith("(") and s.endswith(")"))
    s = s.strip("()+-")
    for ch in _SPACES:
        s = s.replace(ch, "")
    if not s or not re.fullmatch(r"[\d.,]+", s) or not s[0].isdigit():
        return None
    has_c, has_d = "," in s, "." in s
    if has_c and has_d:
        dec = "," if s.rfind(",") > s.rfind(".") else "."
        thou = "." if dec == "," else ","
        s = s.replace(thou, "").replace(dec, ".")
    elif has_c or has_d:
        sep = "," if has_c else "."
        parts = s.split(sep)
        if len(parts) > 2 or (len(parts[-1]) == 3 and len(parts[0]) <= 3 and parts[0] != "0"):
            if not all(len(p) == 3 for p in parts[1:]):
                return None
            s = s.replace(sep, "")
        else:
            s = s.replace(sep, ".")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def _mk_date(y: int, m: int, d: int) -> str | None:
    if y < 100:
        y += 2000 if y < 70 else 1900
    try:
        return date(y, m, d).isoformat()
    except ValueError:
        return None


_NUMERIC_DATE = re.compile(r"^(\d{1,4})[./\-](\d{1,2})[./\-](\d{1,4})$")
_WORD_DATE_DMY = re.compile(r"^(\d{1,2})(?:er|st|nd|rd|th)?\.?\s+([^\W\d_]+)\.?,?\s+(\d{2,4})$")
_WORD_DATE_MDY = re.compile(r"^([^\W\d_]+)\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?\s+(\d{4})$")


def parse_date(text: str, *, dayfirst: bool = True) -> str | None:
    """Parse a date in many formats and return ISO ``YYYY-MM-DD`` (or None).

    Supported: ISO ``2025-02-11`` (optionally with a time part), ``11/02/2025``,
    ``11-02-25``, ``11.02.2025``, ``2025/02/11``, ``11 Feb 2025``, ``11 février 2025``,
    ``1er mars 2024``, ``February 11, 2025``. Ambiguous ``a/b/yyyy`` uses ``dayfirst``
    unless one part is > 12.
    """
    s = " ".join(text.strip().split())
    s = re.split(r"[T ]\d{1,2}:\d{2}", s)[0].strip() if re.search(r"\d{4}-\d", s) else s
    m = _NUMERIC_DATE.match(s)
    if m:
        a, b, c = m.groups()
        if len(a) == 4:  # Y-M-D
            return _mk_date(int(a), int(b), int(c))
        if len(c) not in (2, 4):
            return None
        x, y, yr = int(a), int(b), int(c)
        if x > 12 and y <= 12:
            return _mk_date(yr, y, x)
        if y > 12 and x <= 12:
            return _mk_date(yr, x, y)
        return _mk_date(yr, y, x) if dayfirst else _mk_date(yr, x, y)
    plain = strip_accents(s).lower()
    plain = re.sub(
        r"^(?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|monday|tuesday|wednesday|"
        r"thursday|friday|saturday|sunday|mon|tue|wed|thu|fri|sat|sun)\.?,?\s+",
        "",
        plain,
    )
    m = _WORD_DATE_DMY.match(plain)
    if m and m.group(2) in MONTHS:
        yr = m.group(3)
        if len(yr) == 3:
            return None
        return _mk_date(int(yr), MONTHS[m.group(2)], int(m.group(1)))
    m = _WORD_DATE_MDY.match(plain)
    if m and m.group(1) in MONTHS:
        return _mk_date(int(m.group(3)), MONTHS[m.group(1)], int(m.group(2)))
    return None


def currency_code(token: str) -> str | None:
    """Map a currency symbol or code (``€``, ``$``, ``EUR``, ``Dhs``) to ISO 4217."""
    t = token.strip().rstrip(".").upper()
    if t in CURRENCY_SYMBOLS:
        return CURRENCY_SYMBOLS[t]
    if t in CURRENCY_CODES:
        return t
    return CURRENCY_SYMBOLS.get(token.strip())


def parse_amount(number: str, currency: str | None) -> str | None:
    """``("1 234,56", "€")`` -> ``"1234.56 EUR"``; without a currency -> ``"1234.56"``."""
    v = parse_number(number)
    if v is None:
        return None
    code = currency_code(currency) if currency else None
    return f"{v:.2f} {code}" if code else f"{v:.2f}"


def normalize_phone(text: str, default_country_code: str | None = None) -> str | None:
    """Normalize a phone number to an E.164-like ``+<digits>`` string when possible.

    ``+33 6 12 34 56 78`` / ``0033 6...`` -> ``+33612345678``. A national number
    (``06 12 34 56 78``) becomes ``+<cc>612345678`` when ``default_country_code`` is
    given (``"33"``, ``"212"``, ``"1"``), else its bare digits. Returns None when the
    digit count is implausible (< 7 or > 15).
    """
    s = text.strip()
    digits = re.sub(r"\D", "", s)
    if s.startswith("+"):
        out = "+" + digits
    elif digits.startswith("00"):
        out = "+" + digits[2:]
    elif default_country_code:
        cc = default_country_code.lstrip("+")
        national = digits[1:] if digits.startswith("0") else digits
        if cc == "1" and len(digits) == 10:
            national = digits
        out = f"+{cc}{national}"
    else:
        out = digits
    n = len(out.lstrip("+"))
    return out if 7 <= n <= 15 else None


# Official IBAN lengths per country (subset covering Europe, Maghreb and common others).
IBAN_LENGTHS: dict[str, int] = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22,
    "BH": 22, "BR": 29, "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DK": 18,
    "DO": 28, "DZ": 26, "EE": 20, "EG": 29, "ES": 24, "FI": 18, "FO": 18, "FR": 27,
    "GB": 22, "GE": 22, "GI": 23, "GL": 18, "GR": 27, "GT": 28, "HR": 21, "HU": 28,
    "IE": 22, "IL": 23, "IQ": 23, "IS": 26, "IT": 27, "JO": 30, "KW": 30, "KZ": 20,
    "LB": 28, "LI": 21, "LT": 20, "LU": 20, "LV": 21, "MA": 28, "MC": 27, "MD": 24,
    "ME": 22, "MK": 19, "MR": 27, "MT": 31, "MU": 30, "NL": 18, "NO": 15, "PK": 24,
    "PL": 28, "PS": 29, "PT": 25, "QA": 29, "RO": 24, "RS": 22, "SA": 24, "SE": 24,
    "SI": 19, "SK": 24, "SM": 27, "SN": 28, "TN": 24, "TR": 26, "UA": 29, "VA": 22,
    "VG": 24, "XK": 20,
}  # fmt: skip


def iban_is_valid(iban: str) -> bool:
    """Validate an IBAN (spaces allowed): country length (when known) + ISO 7064 mod 97."""
    s = re.sub(r"\s", "", iban).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", s):
        return False
    expected = IBAN_LENGTHS.get(s[:2])
    if expected is not None and len(s) != expected:
        return False
    rearranged = s[4:] + s[:4]
    num = "".join(str(int(ch, 36)) for ch in rearranged)
    return int(num) % 97 == 1
