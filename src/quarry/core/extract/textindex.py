"""Page text with character-offset -> word geometry mapping.

Regexes run on :attr:`PageText.text`; :meth:`PageText.locate` turns a match span back
into the bbox (union of the words it touches) and mean word confidence, so every entity
can be highlighted on the page.
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field

from quarry.core.models import BBox, Document, Line, Page

__all__ = ["PageText", "build_page_text", "build_document_text"]


@dataclass(slots=True)
class PageText:
    """Text of one page (lines joined by ``\\n``, blocks by ``\\n\\n``) plus geometry."""

    page: int
    text: str = ""
    starts: list[int] = field(default_factory=list)  # span start offsets (sorted)
    ends: list[int] = field(default_factory=list)
    boxes: list[BBox | None] = field(default_factory=list)
    confs: list[float | None] = field(default_factory=list)
    lines: list[tuple[int, int, Line]] = field(default_factory=list)  # (start, end, line)

    def locate(self, start: int, end: int) -> tuple[BBox | None, float | None]:
        """Union bbox and mean confidence of the spans overlapping ``[start, end)``."""
        i = max(0, bisect_right(self.starts, start) - 1)
        boxes: list[BBox | None] = []
        confs: list[float] = []
        while i < len(self.starts) and self.starts[i] < end:
            if self.ends[i] > start:
                boxes.append(self.boxes[i])
                c = self.confs[i]
                if c is not None:
                    confs.append(c)
            i += 1
        return BBox.union_all(boxes), (sum(confs) / len(confs) if confs else None)

    def line_at(self, offset: int) -> tuple[int, int, Line] | None:
        """The (start, end, Line) containing ``offset``, if any."""
        for s, e, ln in self.lines:
            if s <= offset <= e:
                return s, e, ln
        return None


def build_page_text(page: Page) -> PageText:
    """Flatten a page into text + spans, word-level when words have geometry."""
    pt = PageText(page=page.index)
    parts: list[str] = []
    pos = 0

    def add(text: str, bbox: BBox | None, conf: float | None) -> None:
        nonlocal pos
        pt.starts.append(pos)
        pt.ends.append(pos + len(text))
        pt.boxes.append(bbox)
        pt.confs.append(conf)
        parts.append(text)
        pos += len(text)

    def sep(s: str) -> None:
        nonlocal pos
        parts.append(s)
        pos += len(s)

    first_block = True
    for b in page.blocks:
        lines = b.lines or [Line(text=t, bbox=b.bbox, confidence=b.confidence) for t in [b.text]]
        if not any(ln.text.strip() for ln in lines):
            continue
        if not first_block:
            sep("\n\n")
        first_block = False
        for li, ln in enumerate(lines):
            if li:
                sep("\n")
            line_start = pos
            words = [w for w in ln.words if w.text]
            if words:
                for wi, w in enumerate(words):
                    if wi:
                        sep(" ")
                    add(w.text, w.bbox or ln.bbox, w.confidence)
            else:
                add(ln.text, ln.bbox, ln.confidence)
            pt.lines.append((line_start, pos, ln))
    pt.text = "".join(parts)
    return pt


def build_document_text(document: Document) -> list[PageText]:
    """One :class:`PageText` per page, in page order."""
    return [build_page_text(p) for p in document.pages]
