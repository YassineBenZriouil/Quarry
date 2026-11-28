"""RapidOCR engine: PP-OCRv4 detection + recognition models on ONNX Runtime.

The models ship inside the ``rapidocr-onnxruntime`` wheel (no network, no downloads).
The default models are PaddleOCR's *Chinese* models, whose character set covers
simplified Chinese plus Latin letters, digits and punctuation — so in practice they
read **Chinese and English** (accent-free Latin text in other languages mostly works,
accented letters and other scripts do not). :meth:`available_languages` reports exactly
that: ``["chi_sim", "eng"]``.

Detections are quadrilaterals per text line; word boxes come from RapidOCR's per-character
boxes (``return_word_box=True``), split on spaces. Lines are then clustered into Blocks
by vertical proximity and horizontal overlap (:func:`cluster_lines`, also used by TrOCR).
"""

from __future__ import annotations

import importlib.metadata
import importlib.util
import threading
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, ClassVar

from quarry.core.engines.base import EngineUnavailableError, OcrEngine, OcrOptions
from quarry.core.models import BBox, Block, Line, Word

if TYPE_CHECKING:
    import numpy as np

__all__ = ["RapidOcrEngine", "cluster_lines", "merge_row_fragments"]

LANGUAGES = ["chi_sim", "eng"]
MAX_SIDE_LEN = 4096


# --------------------------------------------------------------------------- geometry


def _v_overlap(a: BBox, b: BBox) -> float:
    return max(0.0, min(a.y1, b.y1) - max(a.y0, b.y0))


def _h_overlap(a: BBox, b: BBox) -> float:
    return max(0.0, min(a.x1, b.x1) - max(a.x0, b.x0))


def merge_row_fragments(lines: list[Line], gap_factor: float = 1.2) -> list[Line]:
    """Join line fragments that sit on the same row and are separated by a word-sized gap.

    Detectors sometimes split one visual line in two; fragments that overlap vertically
    by >= 50% of the smaller height and whose horizontal gap is < ``gap_factor`` x height
    are merged. Wider gaps (table columns, multi-column layouts) are kept apart.
    """
    items = sorted((ln for ln in lines if ln.bbox is not None), key=lambda ln: ln.bbox.x0)  # type: ignore[union-attr]
    merged: list[Line] = []
    used = [False] * len(items)
    for i, ln in enumerate(items):
        if used[i]:
            continue
        group = [ln]
        used[i] = True
        cur = ln.bbox
        assert cur is not None
        for j in range(i + 1, len(items)):
            if used[j]:
                continue
            nb = items[j].bbox
            assert nb is not None
            h = min(cur.height, nb.height) or 1.0
            gap = nb.x0 - cur.x1
            if _v_overlap(cur, nb) >= 0.5 * h and -0.5 * h <= gap < gap_factor * max(
                cur.height, nb.height
            ):
                group.append(items[j])
                used[j] = True
                cur = cur.union(nb)
        if len(group) == 1:
            merged.append(ln)
        else:
            words = [w for g in group for w in g.words]
            if words and all(g.words for g in group):
                merged.append(Line.from_words(words))
            else:
                confs = [g.confidence for g in group if g.confidence is not None]
                merged.append(
                    Line(
                        " ".join(g.text for g in group),
                        BBox.union_all(g.bbox for g in group),
                        sum(confs) / len(confs) if confs else None,
                        handwritten=all(g.handwritten for g in group),
                    )
                )
    merged.extend(ln for ln in lines if ln.bbox is None)
    return merged


def cluster_lines(lines: list[Line], gap_factor: float = 0.9) -> list[Block]:
    """Group lines into paragraph Blocks by vertical proximity.

    A line joins a block when it starts below the block's last line within
    ``gap_factor`` x line height, overlaps the block horizontally by >= 30% of the
    narrower width, and has a similar height (ratio within 0.5..2). Blocks are returned
    top-to-bottom, then left-to-right; lines inside a block top-to-bottom.
    """
    boxed = sorted(
        (ln for ln in lines if ln.bbox is not None),
        key=lambda ln: (ln.bbox.y0, ln.bbox.x0),  # type: ignore[union-attr]
    )
    groups: list[list[Line]] = []
    for ln in boxed:
        b = ln.bbox
        assert b is not None
        target = None
        for g in groups:
            last = g[-1].bbox
            gb = BBox.union_all(x.bbox for x in g)
            assert last is not None and gb is not None
            h = max(last.height, b.height, 1.0)
            ratio = (b.height or 1.0) / (last.height or 1.0)
            gap = b.y0 - last.y1
            narrow = min(gb.width, b.width) or 1.0
            if (
                -0.5 * h <= gap <= gap_factor * h
                and 0.5 <= ratio <= 2.0
                and _h_overlap(gb, b) >= 0.3 * narrow
                and _v_overlap(last, b) < 0.5 * min(last.height, b.height)
            ):
                target = g
                break
        if target is None:
            groups.append([ln])
        else:
            target.append(ln)
    blocks = _merge_tabular([Block.from_lines(g) for g in groups])
    blocks = _row_major(blocks)
    unboxed = [ln for ln in lines if ln.bbox is None]
    if unboxed:
        blocks.append(Block.from_lines(unboxed))
    return blocks


def _rows(lines: list[Line]) -> list[Line]:
    """Merge lines that share a row (>= 50% vertical overlap) into one line, left to right."""
    rows: list[list[Line]] = []
    for ln in sorted(lines, key=lambda x: x.bbox.center[1] if x.bbox else 0.0):
        b = ln.bbox
        assert b is not None
        for row in rows:
            rb = row[-1].bbox
            assert rb is not None
            if _v_overlap(rb, b) >= 0.5 * min(rb.height, b.height):
                row.append(ln)
                break
        else:
            rows.append([ln])
    out: list[Line] = []
    for row in rows:
        row.sort(key=lambda x: x.bbox.x0 if x.bbox else 0.0)
        if len(row) == 1:
            out.append(row[0])
        elif all(x.words for x in row):
            out.append(Line.from_words([w for x in row for w in x.words]))
        else:
            confs = [x.confidence for x in row if x.confidence is not None]
            out.append(
                Line(
                    " ".join(x.text for x in row),
                    BBox.union_all(x.bbox for x in row),
                    sum(confs) / len(confs) if confs else None,
                    handwritten=all(x.handwritten for x in row),
                )
            )
    return out


def _row_match(a: Block, b: Block) -> float:
    """Fraction of the smaller block's lines that have a same-row partner in the other."""
    small, big = (a, b) if len(a.lines) <= len(b.lines) else (b, a)
    hits = 0
    for ln in small.lines:
        lb = ln.bbox
        if lb is None:
            continue
        if any(
            o.bbox is not None and _v_overlap(lb, o.bbox) >= 0.5 * min(lb.height, o.bbox.height)
            for o in big.lines
        ):
            hits += 1
    return hits / max(1, len(small.lines))


def _merge_tabular(blocks: list[Block]) -> list[Block]:
    """Re-join column blocks that are really table columns into row-wise blocks.

    Two side-by-side blocks are table columns when their lines sit on the same rows
    (>= 60% of the shorter block's lines have a partner) and their lines look like cells:
    at most 3 words and narrower than 3x the gap between the blocks (or narrower than
    1.2x the gap). That tells a table apart from a two-column article, whose long lines
    also share baselines.
    """
    n = len(blocks)
    if n < 2:
        return blocks
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def med_width(bl: Block) -> float:
        ws = sorted(ln.bbox.width for ln in bl.lines if ln.bbox is not None)
        return ws[len(ws) // 2] if ws else 0.0

    def med_words(bl: Block) -> int:
        counts = sorted(max(1, len(ln.words) or len(ln.text.split())) for ln in bl.lines)
        return counts[len(counts) // 2] if counts else 0

    for i in range(n):
        for j in range(n):
            a, b = blocks[i], blocks[j]
            if i == j or a.bbox is None or b.bbox is None:
                continue
            gap = b.bbox.x0 - a.bbox.x1
            if gap <= 0:
                continue
            if _v_overlap(a.bbox, b.bbox) < 0.5 * min(a.bbox.height, b.bbox.height):
                continue
            width = max(med_width(a), med_width(b))
            cell_like = max(med_words(a), med_words(b)) <= 3 and width < 3.0 * gap
            if not (cell_like or width < 1.2 * gap) or _row_match(a, b) < 0.6:
                continue
            parent[find(i)] = find(j)
    groups: dict[int, list[Block]] = {}
    for i, bl in enumerate(blocks):
        groups.setdefault(find(i), []).append(bl)
    out: list[Block] = []
    for members in groups.values():
        if len(members) == 1:
            out.append(members[0])
        else:
            out.append(Block.from_lines(_rows([ln for m in members for ln in m.lines])))
    return out


def _row_major(blocks: list[Block]) -> list[Block]:
    """Sort blocks top-to-bottom; blocks whose tops are within half a line height of each
    other count as one row and are ordered left-to-right."""
    blocks = sorted(blocks, key=lambda bl: bl.bbox.y0 if bl.bbox else 0.0)
    out: list[Block] = []
    row: list[Block] = []
    row_top = row_h = 0.0
    for bl in blocks:
        assert bl.bbox is not None
        first_h = bl.lines[0].bbox.height if bl.lines and bl.lines[0].bbox else bl.bbox.height
        if row and bl.bbox.y0 - row_top <= 0.5 * row_h:
            row.append(bl)
            continue
        out += sorted(row, key=lambda b: b.bbox.x0 if b.bbox else 0.0)
        row, row_top, row_h = [bl], bl.bbox.y0, max(first_h, 1.0)
    out += sorted(row, key=lambda b: b.bbox.x0 if b.bbox else 0.0)
    return out


def _words_from_chars(
    line_box: BBox, text: str, char_boxes: Any, chars: Any, char_confs: Any, line_conf: float
) -> list[Word]:
    """Build words from RapidOCR's per-character output (split on whitespace)."""
    words: list[Word] = []
    try:
        if not chars or len(chars) != len(char_boxes):
            raise ValueError
        cur_t: list[str] = []
        cur_b: list[BBox] = []
        cur_c: list[float] = []
        for ch, box, conf in zip(
            chars, char_boxes, char_confs or [line_conf] * len(chars), strict=False
        ):
            if str(ch).isspace() or str(ch) == "":
                if cur_t:
                    words.append(
                        Word("".join(cur_t), BBox.union_all(cur_b), sum(cur_c) / len(cur_c))
                    )
                cur_t, cur_b, cur_c = [], [], []
                continue
            cur_t.append(str(ch))
            cur_b.append(BBox.from_points(box))
            cur_c.append(float(conf))
        if cur_t:
            words.append(Word("".join(cur_t), BBox.union_all(cur_b), sum(cur_c) / len(cur_c)))
        # character boxes only span the glyph columns; use the line's vertical extent
        words = [
            Word(w.text, BBox(w.bbox.x0, line_box.y0, w.bbox.x1, line_box.y1), w.confidence)
            for w in words
            if w.bbox is not None
        ]
        if " ".join(w.text for w in words) != " ".join(text.split()):
            raise ValueError
        return words
    except (ValueError, TypeError, IndexError):
        return _words_proportional(line_box, text, line_conf)


def _words_proportional(line_box: BBox, text: str, conf: float) -> list[Word]:
    """Fallback: split the line box between words in proportion to character counts."""
    tokens = text.split()
    total = sum(len(t) for t in tokens) + max(0, len(tokens) - 1)
    if not tokens or total == 0:
        return []
    per = line_box.width / total
    x = line_box.x0
    out: list[Word] = []
    for t in tokens:
        w = per * len(t)
        out.append(Word(t, BBox(x, line_box.y0, x + w, line_box.y1), conf))
        x += w + per
    return out


# --------------------------------------------------------------------------- engine


class RapidOcrEngine(OcrEngine):
    """PP-OCRv4 via ``rapidocr_onnxruntime``. One shared model instance, guarded by a lock."""

    name: ClassVar[str] = "rapidocr"
    display_name: ClassVar[str] = "RapidOCR (PP-OCRv4, ONNX)"
    supports_handwriting: ClassVar[bool] = False

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._ocr: Any = None
        self._error: str | None = None

    def _engine(self) -> Any:
        with self._lock:
            if self._ocr is not None:
                return self._ocr
            if self._error is not None:
                raise EngineUnavailableError(self._error)
            if importlib.util.find_spec("rapidocr_onnxruntime") is None:
                self._error = "the rapidocr-onnxruntime package is not installed"
                raise EngineUnavailableError(self._error)
            try:
                from rapidocr_onnxruntime import RapidOCR

                # Full-resolution line crops: the default (2000 px) shrinks 300 dpi pages and
                # the recognizer then drops inter-word spaces (word accuracy 0.84 -> 0.97).
                self._ocr = RapidOCR(max_side_len=MAX_SIDE_LEN)
            except Exception as exc:  # broken onnxruntime, missing model file...
                self._error = f"RapidOCR failed to initialise: {type(exc).__name__}: {exc}"
                raise EngineUnavailableError(self._error) from exc
            return self._ocr

    def is_available(self) -> bool:
        try:
            self._engine()
        except Exception:
            return False
        return True

    def unavailable_reason(self) -> str | None:
        return None if self.is_available() else self._error

    def version(self) -> str | None:
        try:
            return importlib.metadata.version("rapidocr-onnxruntime")
        except importlib.metadata.PackageNotFoundError:
            return None

    def available_languages(self) -> list[str]:
        """The bundled PP-OCRv4 models read simplified Chinese and English."""
        return list(LANGUAGES) if self.is_available() else []

    def recognize(self, image: np.ndarray, options: OcrOptions) -> list[Block]:
        """OCR ``image``. ``options.extra``: ``text_score`` (0..1, default 0.5),
        ``box_thresh`` (default 0.5), ``unclip_ratio`` (default 1.6)."""
        import cv2
        import numpy as np

        ocr = self._engine()
        img = np.ascontiguousarray(image)
        if img.ndim == 2:
            img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
        elif img.shape[2] == 4:
            img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
        else:
            img = img.copy()
        kwargs = {
            "text_score": float(options.extra.get("text_score", 0.5)),
            "box_thresh": float(options.extra.get("box_thresh", 0.5)),
            "unclip_ratio": float(options.extra.get("unclip_ratio", 1.6)),
            "return_word_box": True,
        }
        with self._lock:  # RapidOCR mutates per-call thresholds on the shared instance
            try:
                result, _ = ocr(img, **kwargs)
            except TypeError:  # older rapidocr without return_word_box
                kwargs.pop("return_word_box")
                result, _ = ocr(img, **kwargs)
        lines = self._to_lines(result or [], options.min_confidence)
        return cluster_lines(merge_row_fragments(lines))

    @staticmethod
    def _to_lines(result: Sequence[Any], min_confidence: float) -> list[Line]:
        lines: list[Line] = []
        for item in result:
            if len(item) < 3:
                continue
            quad, text, score = item[0], str(item[1]).strip(), float(item[2])
            if not text or score < min_confidence:
                continue
            box = BBox.from_points(quad)
            if len(item) >= 6:
                words = _words_from_chars(box, text, item[3], item[4], item[5], score)
            else:
                words = _words_proportional(box, text, score)
            words = [w for w in words if (w.confidence or 0.0) >= min_confidence]
            if words:
                lines.append(Line(" ".join(w.text for w in words), box, score, words))
            else:
                lines.append(Line(" ".join(text.split()), box, score))
        return lines
