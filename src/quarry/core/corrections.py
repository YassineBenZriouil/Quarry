"""User text corrections: the effective text of a page once the user has edited it.

The viewer stores edits in ``Document.metadata["corrections"]`` as a mapping of the
0-based page index (a *string* key, so the metadata round-trips through JSON) to the full
corrected page text::

    {"corrections": {"0": "corrected text of page 1", "2": "..."}}

The recognized geometry (blocks, lines, words, tables) is never modified; corrections are
an overlay. Text-based exports, the library's full-text index and anything else that
shows "the text" of a document should go through :func:`page_text` /
:func:`document_text` so user edits win over OCR output. Geometry-bound outputs (hOCR,
the invisible layer of a searchable PDF, table cells) keep the recognized text.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from quarry.core.models import Document, Page

__all__ = [
    "CORRECTIONS_KEY",
    "corrections",
    "is_corrected",
    "page_text",
    "document_text",
    "corrected_blocks",
    "classic_text",
]

CORRECTIONS_KEY = "corrections"


def corrections(doc: Document) -> dict[int, str]:
    """Corrections of ``doc`` as ``{page_index: text}`` (invalid entries are ignored)."""
    raw: Any = (doc.metadata or {}).get(CORRECTIONS_KEY)
    if not isinstance(raw, Mapping):
        return {}
    out: dict[int, str] = {}
    for k, v in raw.items():
        try:
            idx = int(k)
        except (TypeError, ValueError):
            continue
        if isinstance(v, str):
            out[idx] = v
    return out


def _index(page: Page | int) -> int:
    return page if isinstance(page, int) else page.index


def is_corrected(doc: Document, page: Page | int) -> bool:
    """True when the user corrected the text of ``page`` (a :class:`Page` or an index)."""
    return _index(page) in corrections(doc)


def page_text(doc: Document, page: Page | int) -> str:
    """Effective text of one page: the user's correction if any, else ``Page.text``."""
    idx = _index(page)
    fixed = corrections(doc).get(idx)
    if fixed is not None:
        return fixed
    if isinstance(page, Page):
        return page.text
    for p in doc.pages:
        if p.index == idx:
            return p.text
    return ""


def document_text(doc: Document) -> str:
    """Effective text of the document, pages joined like :attr:`Document.text`."""
    fixed = corrections(doc)
    if not fixed:
        return doc.text
    return "\n\n\f".join(fixed.get(p.index, p.text) for p in doc.pages)


def corrected_blocks(text: str) -> list[list[str]]:
    """Split corrected page text into paragraphs (blank-line separated) of lines.

    Used by line/paragraph oriented writers (CSV/XLSX text rows, DOCX paragraphs) for a
    corrected page, whose text no longer maps onto the recognized blocks.
    """
    blocks: list[list[str]] = []
    current: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\f", "").split("\n"):
        if line.strip():
            current.append(line.rstrip())
        elif current:
            blocks.append(current)
            current = []
    if current:
        blocks.append(current)
    return blocks


def classic_text(doc: Document) -> str:
    """Effective text in the shape ``pytesseract.image_to_string`` returned it to the
    original ``Main.py``: every non-empty page ends with ``"\\n"``, pages are separated
    by a form feed. Used by the Classic ``extracted_text.txt`` writers."""
    fixed = corrections(doc)
    pages = []
    for p in doc.pages:
        t = fixed.get(p.index, p.text)
        pages.append(t if not t or t.endswith("\n") else t + "\n")
    return "\f".join(pages)
