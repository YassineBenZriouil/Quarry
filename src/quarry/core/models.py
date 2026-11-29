"""Quarry's data model — the contract every core module, the CLI and the UI share.

Conventions (binding for all modules):

* **Coordinates** are pixels in the page image that OCR ran on (or, for PDF text
  layers, pixels of the page rendered at ``Page.dpi``). Origin is top-left,
  ``x`` grows right, ``y`` grows down. ``BBox`` is ``(x0, y0, x1, y1)`` with
  ``x0 <= x1`` and ``y0 <= y1``.
* **Confidence** is a float in ``0.0 .. 1.0`` or ``None`` when the source does not
  provide one (e.g. a PDF text layer). Engines that report 0..100 must divide by 100.
* **Page indices** are 0-based everywhere. Present them 1-based only in UI text.
* The model is pure data: no Qt, no I/O, no OCR imports. Only :class:`PageImage`
  carries a numpy array and it is never serialized.
* ``to_dict()`` output is JSON-safe (str/int/float/bool/None/list/dict only) and
  ``from_dict(to_dict(x)) == x``. ``SCHEMA_VERSION`` is written into top-level
  dicts; bump it when making incompatible changes and keep ``from_dict`` tolerant.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:  # numpy is only needed for type hints here
    import numpy as np

SCHEMA_VERSION = 1

__all__ = [
    "SCHEMA_VERSION",
    "BBox",
    "Word",
    "Line",
    "Block",
    "BlockKind",
    "TableCell",
    "Table",
    "Page",
    "DocumentKind",
    "Document",
    "EntityKind",
    "Entity",
    "ExtractionResult",
    "PageImage",
    "new_id",
    "utcnow",
]


def new_id() -> str:
    """Return a new opaque document/job id (32 hex chars)."""
    return uuid.uuid4().hex


def utcnow() -> datetime:
    """Timezone-aware UTC now (all timestamps in the model are aware, UTC)."""
    return datetime.now(UTC)


def _bbox_or_none(data: Any) -> BBox | None:
    return None if data is None else BBox.from_list(data)


# --------------------------------------------------------------------------- geometry


@dataclass(frozen=True, slots=True)
class BBox:
    """Axis-aligned box in page-image pixels: ``(x0, y0)`` top-left, ``(x1, y1)`` bottom-right."""

    x0: float
    y0: float
    x1: float
    y1: float

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.height)

    @property
    def center(self) -> tuple[float, float]:
        return ((self.x0 + self.x1) / 2, (self.y0 + self.y1) / 2)

    def union(self, other: BBox) -> BBox:
        return BBox(
            min(self.x0, other.x0),
            min(self.y0, other.y0),
            max(self.x1, other.x1),
            max(self.y1, other.y1),
        )

    def intersection(self, other: BBox) -> BBox | None:
        x0, y0 = max(self.x0, other.x0), max(self.y0, other.y0)
        x1, y1 = min(self.x1, other.x1), min(self.y1, other.y1)
        if x0 >= x1 or y0 >= y1:
            return None
        return BBox(x0, y0, x1, y1)

    def iou(self, other: BBox) -> float:
        inter = self.intersection(other)
        if inter is None:
            return 0.0
        union_area = self.area + other.area - inter.area
        return inter.area / union_area if union_area > 0 else 0.0

    def contains_point(self, x: float, y: float) -> bool:
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1

    def scaled(self, sx: float, sy: float | None = None) -> BBox:
        sy = sx if sy is None else sy
        return BBox(self.x0 * sx, self.y0 * sy, self.x1 * sx, self.y1 * sy)

    def translated(self, dx: float, dy: float) -> BBox:
        return BBox(self.x0 + dx, self.y0 + dy, self.x1 + dx, self.y1 + dy)

    @classmethod
    def from_xywh(cls, x: float, y: float, w: float, h: float) -> BBox:
        return cls(x, y, x + w, y + h)

    @classmethod
    def from_points(cls, points: Iterable[Iterable[float]]) -> BBox:
        """Bounding box of a polygon, e.g. RapidOCR's 4-point quads."""
        pts = [tuple(p) for p in points]
        if not pts:
            raise ValueError("from_points() needs at least one point")
        xs = [float(p[0]) for p in pts]
        ys = [float(p[1]) for p in pts]
        return cls(min(xs), min(ys), max(xs), max(ys))

    @classmethod
    def union_all(cls, boxes: Iterable[BBox | None]) -> BBox | None:
        out: BBox | None = None
        for b in boxes:
            if b is not None:
                out = b if out is None else out.union(b)
        return out

    def to_list(self) -> list[float]:
        return [self.x0, self.y0, self.x1, self.y1]

    @classmethod
    def from_list(cls, data: Iterable[float]) -> BBox:
        x0, y0, x1, y1 = (float(v) for v in data)
        return cls(x0, y0, x1, y1)


def _mean_conf(values: Iterable[float | None]) -> float | None:
    vals = [v for v in values if v is not None]
    return sum(vals) / len(vals) if vals else None


# --------------------------------------------------------------------------- text


@dataclass(slots=True)
class Word:
    text: str
    bbox: BBox | None = None
    confidence: float | None = None
    handwritten: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "bbox": self.bbox.to_list() if self.bbox else None,
            "confidence": self.confidence,
            "handwritten": self.handwritten,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Word:
        return cls(
            text=d.get("text", ""),
            bbox=_bbox_or_none(d.get("bbox")),
            confidence=d.get("confidence"),
            handwritten=bool(d.get("handwritten", False)),
        )


@dataclass(slots=True)
class Line:
    """One visual text line. ``words`` may be empty for line-level engines (RapidOCR, TrOCR)."""

    text: str
    bbox: BBox | None = None
    confidence: float | None = None
    words: list[Word] = field(default_factory=list)
    handwritten: bool = False

    @classmethod
    def from_words(cls, words: list[Word], sep: str = " ") -> Line:
        """Build a line whose text/bbox/confidence are derived from ``words``."""
        return cls(
            text=sep.join(w.text for w in words),
            bbox=BBox.union_all(w.bbox for w in words),
            confidence=_mean_conf(w.confidence for w in words),
            words=list(words),
            handwritten=bool(words) and all(w.handwritten for w in words),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "bbox": self.bbox.to_list() if self.bbox else None,
            "confidence": self.confidence,
            "handwritten": self.handwritten,
            "words": [w.to_dict() for w in self.words],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Line:
        return cls(
            text=d.get("text", ""),
            bbox=_bbox_or_none(d.get("bbox")),
            confidence=d.get("confidence"),
            words=[Word.from_dict(w) for w in d.get("words", [])],
            handwritten=bool(d.get("handwritten", False)),
        )


class BlockKind(StrEnum):
    TEXT = "text"
    TITLE = "title"
    LIST = "list"
    TABLE = "table"  # region whose structured content lives in Page.tables
    FIGURE = "figure"
    HEADER = "header"
    FOOTER = "footer"


@dataclass(slots=True)
class Block:
    """A paragraph-like region. ``text`` is the lines joined with ``\\n``."""

    text: str
    bbox: BBox | None = None
    confidence: float | None = None
    lines: list[Line] = field(default_factory=list)
    kind: BlockKind = BlockKind.TEXT
    handwritten: bool = False

    @classmethod
    def from_lines(cls, lines: list[Line], kind: BlockKind = BlockKind.TEXT) -> Block:
        """Build a block whose text/bbox/confidence are derived from ``lines``."""
        return cls(
            text="\n".join(ln.text for ln in lines),
            bbox=BBox.union_all(ln.bbox for ln in lines),
            confidence=_mean_conf(ln.confidence for ln in lines),
            lines=list(lines),
            kind=kind,
            handwritten=bool(lines) and all(ln.handwritten for ln in lines),
        )

    @property
    def words(self) -> list[Word]:
        return [w for ln in self.lines for w in ln.words]

    def to_dict(self) -> dict[str, Any]:
        return {
            "text": self.text,
            "bbox": self.bbox.to_list() if self.bbox else None,
            "confidence": self.confidence,
            "kind": self.kind.value,
            "handwritten": self.handwritten,
            "lines": [ln.to_dict() for ln in self.lines],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Block:
        try:
            kind = BlockKind(d.get("kind", "text"))
        except ValueError:
            kind = BlockKind.TEXT
        return cls(
            text=d.get("text", ""),
            bbox=_bbox_or_none(d.get("bbox")),
            confidence=d.get("confidence"),
            lines=[Line.from_dict(ln) for ln in d.get("lines", [])],
            kind=kind,
            handwritten=bool(d.get("handwritten", False)),
        )


# --------------------------------------------------------------------------- tables


@dataclass(slots=True)
class TableCell:
    row: int
    col: int
    text: str = ""
    bbox: BBox | None = None
    row_span: int = 1
    col_span: int = 1
    is_header: bool = False
    confidence: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "row": self.row,
            "col": self.col,
            "text": self.text,
            "bbox": self.bbox.to_list() if self.bbox else None,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "is_header": self.is_header,
            "confidence": self.confidence,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> TableCell:
        return cls(
            row=int(d["row"]),
            col=int(d["col"]),
            text=d.get("text", ""),
            bbox=_bbox_or_none(d.get("bbox")),
            row_span=int(d.get("row_span", 1)),
            col_span=int(d.get("col_span", 1)),
            is_header=bool(d.get("is_header", False)),
            confidence=d.get("confidence"),
        )


@dataclass(slots=True)
class Table:
    """A ``n_rows x n_cols`` grid. Spanning cells are stored once, at their top-left slot."""

    n_rows: int
    n_cols: int
    cells: list[TableCell] = field(default_factory=list)
    bbox: BBox | None = None
    confidence: float | None = None
    detector: str = ""  # e.g. "lines", "whitespace", "pdf"

    def cell(self, row: int, col: int) -> TableCell | None:
        for c in self.cells:
            if c.row == row and c.col == col:
                return c
        return None

    def grid(self) -> list[list[str]]:
        """Dense ``rows x cols`` text matrix (spanned slots are empty strings)."""
        out = [["" for _ in range(self.n_cols)] for _ in range(self.n_rows)]
        for c in self.cells:
            if 0 <= c.row < self.n_rows and 0 <= c.col < self.n_cols:
                out[c.row][c.col] = c.text
        return out

    @property
    def header_rows(self) -> list[int]:
        rows = {c.row for c in self.cells if c.is_header}
        return sorted(rows)

    def to_dict(self) -> dict[str, Any]:
        return {
            "n_rows": self.n_rows,
            "n_cols": self.n_cols,
            "bbox": self.bbox.to_list() if self.bbox else None,
            "confidence": self.confidence,
            "detector": self.detector,
            "cells": [c.to_dict() for c in self.cells],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Table:
        return cls(
            n_rows=int(d["n_rows"]),
            n_cols=int(d["n_cols"]),
            cells=[TableCell.from_dict(c) for c in d.get("cells", [])],
            bbox=_bbox_or_none(d.get("bbox")),
            confidence=d.get("confidence"),
            detector=d.get("detector", ""),
        )


# --------------------------------------------------------------------------- pages & docs


@dataclass(slots=True)
class Page:
    index: int
    width: int
    height: int
    dpi: int = 300
    source_image: str | None = None  # path of a saved/derived page image, if any
    blocks: list[Block] = field(default_factory=list)
    tables: list[Table] = field(default_factory=list)
    languages: list[str] = field(default_factory=list)
    engine: str = ""  # engine name, or "text-layer" when text_layer_used
    elapsed_ms: float = 0.0
    text_layer_used: bool = False
    rotation: int = 0  # degrees (0/90/180/270) applied by auto-rotate before OCR
    warnings: list[str] = field(default_factory=list)

    @property
    def text(self) -> str:
        """Plain text in reading order: blocks separated by a blank line."""
        return "\n\n".join(b.text for b in self.blocks if b.text)

    @property
    def lines(self) -> list[Line]:
        return [ln for b in self.blocks for ln in b.lines]

    @property
    def mean_confidence(self) -> float | None:
        return _mean_conf(b.confidence for b in self.blocks)

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "width": self.width,
            "height": self.height,
            "dpi": self.dpi,
            "source_image": self.source_image,
            "languages": list(self.languages),
            "engine": self.engine,
            "elapsed_ms": self.elapsed_ms,
            "text_layer_used": self.text_layer_used,
            "rotation": self.rotation,
            "warnings": list(self.warnings),
            "blocks": [b.to_dict() for b in self.blocks],
            "tables": [t.to_dict() for t in self.tables],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Page:
        return cls(
            index=int(d["index"]),
            width=int(d["width"]),
            height=int(d["height"]),
            dpi=int(d.get("dpi", 300)),
            source_image=d.get("source_image"),
            blocks=[Block.from_dict(b) for b in d.get("blocks", [])],
            tables=[Table.from_dict(t) for t in d.get("tables", [])],
            languages=list(d.get("languages", [])),
            engine=d.get("engine", ""),
            elapsed_ms=float(d.get("elapsed_ms", 0.0)),
            text_layer_used=bool(d.get("text_layer_used", False)),
            rotation=int(d.get("rotation", 0)),
            warnings=list(d.get("warnings", [])),
        )


class DocumentKind(StrEnum):
    IMAGE = "image"
    PDF = "pdf"
    TIFF = "tiff"  # multi-page TIFF


@dataclass(slots=True)
class Document:
    source_path: str
    kind: DocumentKind
    pages: list[Page] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)  # JSON-safe values only
    sha256: str = ""
    id: str = field(default_factory=new_id)
    created_at: datetime = field(default_factory=utcnow)

    @property
    def text(self) -> str:
        """All pages' text, separated by a blank line and a form feed (``\\f``)."""
        return "\n\n\f".join(p.text for p in self.pages)

    @property
    def page_count(self) -> int:
        return len(self.pages)

    @property
    def name(self) -> str:
        """Last component of ``source_path``, split on ``/`` and ``\\`` on every OS.

        Deliberately not ``PurePath(...).name``: that follows the *host's* rules, so on
        Windows ``"a:b.png"`` would lose its ``a:`` "drive", and a library written on
        Windows would show full paths on macOS. ``:`` is kept; output names go through
        ``platform.sanitize_filename``.
        """
        return re.split(r"[\\/]", self.source_path.rstrip("/\\"))[-1]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "id": self.id,
            "source_path": self.source_path,
            "kind": self.kind.value,
            "sha256": self.sha256,
            "created_at": self.created_at.isoformat(),
            "metadata": dict(self.metadata),
            "pages": [p.to_dict() for p in self.pages],
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Document:
        created = d.get("created_at")
        created_at = datetime.fromisoformat(created) if created else utcnow()
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=UTC)
        return cls(
            id=d.get("id") or new_id(),
            source_path=d["source_path"],
            kind=DocumentKind(d.get("kind", "image")),
            pages=[Page.from_dict(p) for p in d.get("pages", [])],
            metadata=dict(d.get("metadata", {})),
            sha256=d.get("sha256", ""),
            created_at=created_at,
        )


# --------------------------------------------------------------------------- extraction


class EntityKind(StrEnum):
    EMAIL = "email"
    PHONE = "phone"
    DATE = "date"
    AMOUNT = "amount"  # money; normalized like "1234.50 EUR"
    URL = "url"
    IBAN = "iban"
    KEY_VALUE = "key_value"  # "Invoice No: 123" -> key="Invoice No", value="123"
    OTHER = "other"


@dataclass(slots=True)
class Entity:
    kind: EntityKind
    value: str  # exactly as found in the text
    normalized: str | None = None  # canonical form: ISO date, E.164 phone, IBAN w/o spaces...
    page: int | None = None  # 0-based page index
    bbox: BBox | None = None
    confidence: float | None = None
    key: str | None = None  # label for KEY_VALUE entities

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind.value,
            "value": self.value,
            "normalized": self.normalized,
            "page": self.page,
            "bbox": self.bbox.to_list() if self.bbox else None,
            "confidence": self.confidence,
            "key": self.key,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Entity:
        try:
            kind = EntityKind(d.get("kind", "other"))
        except ValueError:
            kind = EntityKind.OTHER
        return cls(
            kind=kind,
            value=d.get("value", ""),
            normalized=d.get("normalized"),
            page=d.get("page"),
            bbox=_bbox_or_none(d.get("bbox")),
            confidence=d.get("confidence"),
            key=d.get("key"),
        )


@dataclass(slots=True)
class ExtractionResult:
    """Everything the pipeline produced for one input file."""

    document: Document
    entities: list[Entity] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    elapsed_ms: float = 0.0

    @property
    def text(self) -> str:
        return self.document.text

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "document": self.document.to_dict(),
            "entities": [e.to_dict() for e in self.entities],
            "warnings": list(self.warnings),
            "elapsed_ms": self.elapsed_ms,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> ExtractionResult:
        return cls(
            document=Document.from_dict(d["document"]),
            entities=[Entity.from_dict(e) for e in d.get("entities", [])],
            warnings=list(d.get("warnings", [])),
            elapsed_ms=float(d.get("elapsed_ms", 0.0)),
        )


# --------------------------------------------------------------------------- ingest helper


@dataclass(slots=True, eq=False)
class PageImage:
    """One rasterized page handed from ``ingest`` to the rest of the pipeline. Not serialized.

    ``image`` is a ``uint8`` numpy array, BGR (``H x W x 3``) or grayscale (``H x W``).
    ``text_layer`` is set only for PDF pages that have a usable embedded text layer
    *and* were loaded with a pdf_mode that allows it; its blocks use the same pixel
    coordinates as ``image``. When ``text_layer`` is not None the pipeline may skip OCR.
    """

    index: int  # 0-based page index within the source file
    image: np.ndarray
    dpi: int
    source_path: str
    kind: DocumentKind
    page_count: int = 1  # total pages in the source (for progress reporting)
    text_layer: list[Block] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def height(self) -> int:
        return int(self.image.shape[0])

    @property
    def width(self) -> int:
        return int(self.image.shape[1])
