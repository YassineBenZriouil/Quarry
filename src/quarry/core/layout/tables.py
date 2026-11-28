"""Table reconstruction: ruled tables (line morphology) and borderless tables (alignment).

Two complementary detectors, both returning :class:`~quarry.core.models.Table`:

* :func:`detect_ruled` (``detector="lines"``) finds horizontal and vertical rules with
  OpenCV morphology, builds the cell grid from the rule positions, merges neighbouring
  cells where a separator is missing (row/col spans) and fills cells with the OCR words
  whose centre falls inside them.
* :func:`detect_borderless` (``detector="whitespace"``) works from word geometry only:
  words are regrouped into visual rows, each row is split into segments at wide
  horizontal gaps, and runs of consecutive rows whose segments line up in shared column
  bands become a table. This rebuilds column-by-column OCR output (e.g. a ``Nom / Stock``
  list) as proper rows.

:func:`detect` runs both (borderless only on words outside ruled tables).
Coordinates are page-image pixels, like the blocks passed in.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from statistics import median

import numpy as np

from quarry.core.models import BBox, Block, Table, TableCell

__all__ = [
    "detect",
    "detect_ruled",
    "remove_rules",
    "detect_borderless",
    "detect_header",
    "page_words",
]

_NUMERIC_RE = re.compile(
    r"^[\s(+\-−]*(?:[$€£¥]|EUR|USD|MAD|DH|GBP|CHF)?\s*"
    r"\d[\d\s.,'  ]*(?:%|[$€£¥]|EUR|USD|MAD|DHS?|GBP|CHF)?[\s)]*$",
    re.IGNORECASE,
)
_JUNK_RE = re.compile(r"^[\W_]+$")


@dataclass(slots=True)
class _W:
    """A positioned token (word, or a whole line for line-level engines)."""

    text: str
    bbox: BBox
    confidence: float | None = None


@dataclass(slots=True)
class _Seg:
    words: list[_W] = field(default_factory=list)

    @property
    def bbox(self) -> BBox:
        out = BBox.union_all(w.bbox for w in self.words)
        assert out is not None
        return out

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


@dataclass(slots=True)
class _Row:
    words: list[_W]
    segs: list[_Seg] = field(default_factory=list)

    @property
    def y0(self) -> float:
        return min(w.bbox.y0 for w in self.words)

    @property
    def y1(self) -> float:
        return max(w.bbox.y1 for w in self.words)

    @property
    def height(self) -> float:
        return median(w.bbox.height for w in self.words)


# --------------------------------------------------------------------------- helpers


def page_words(blocks: list[Block]) -> list[_W]:
    """Flatten blocks into positioned tokens (words; lines/blocks when no word geometry)."""
    out: list[_W] = []
    for b in blocks:
        if b.lines:
            for ln in b.lines:
                ws = [w for w in ln.words if w.bbox is not None and w.text.strip()]
                if ws:
                    out.extend(_W(w.text.strip(), w.bbox, w.confidence) for w in ws)  # type: ignore[arg-type]
                elif ln.bbox is not None and ln.text.strip():
                    out.append(_W(ln.text.strip(), ln.bbox, ln.confidence))
        elif b.bbox is not None and b.text.strip():
            out.append(_W(b.text.strip(), b.bbox, b.confidence))
    return out


def _is_numeric(s: str) -> bool:
    s = s.strip()
    return bool(s) and bool(_NUMERIC_RE.match(s))


def detect_header(grid: list[list[str]]) -> bool:
    """Heuristically decide whether the first row of ``grid`` is a header row.

    True when the first row has no numeric cells and either (a) some column is mostly
    numeric below a non-empty textual first-row cell, or (b) every first-row cell is a
    short, capitalised label that does not reappear in its column.
    """
    if len(grid) < 2 or not grid[0]:
        return False
    head, body = grid[0], grid[1:]
    if any(_is_numeric(c) for c in head if c.strip()):
        return False
    n_cols = len(head)
    for c in range(n_cols):
        col = [r[c] for r in body if c < len(r) and r[c].strip()]
        if head[c].strip() and col and sum(_is_numeric(x) for x in col) / len(col) >= 0.6:
            return True
    if all(h.strip() for h in head) and len(grid) >= 3:
        short = all(len(h.split()) <= 4 for h in head)
        caps = all(h.strip()[0].isupper() for h in head if h.strip()[0].isalpha())
        unique = all(
            head[c].strip().lower() not in {r[c].strip().lower() for r in body if c < len(r)}
            for c in range(n_cols)
        )
        return short and caps and unique
    return False


def _mark_header(table: Table) -> None:
    if detect_header(table.grid()):
        for cell in table.cells:
            if cell.row == 0:
                cell.is_header = True


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def _cell_text(words: list[_W]) -> str:
    """Join words in reading order (row clusters top-down, then left to right)."""
    if not words:
        return ""
    rows = _group_rows(words)
    return " ".join(w.text for r in rows for w in sorted(r.words, key=lambda w: w.bbox.x0))


def _group_rows(words: list[_W]) -> list[_Row]:
    rows: list[_Row] = []
    for w in sorted(words, key=lambda w: (w.bbox.center[1], w.bbox.x0)):
        cy = w.bbox.center[1]
        if rows:
            last = rows[-1]
            last_cy = (last.y0 + last.y1) / 2
            h = max(last.height, w.bbox.height)
            overlap = min(last.y1, w.bbox.y1) - max(last.y0, w.bbox.y0)
            if abs(cy - last_cy) < 0.5 * h or overlap > 0.6 * min(w.bbox.height, last.height):
                last.words.append(w)
                continue
        rows.append(_Row(words=[w]))
    for r in rows:
        r.words.sort(key=lambda w: w.bbox.x0)
    return rows


# --------------------------------------------------------------------------- ruled tables


def _to_gray(image: np.ndarray) -> np.ndarray:
    import cv2

    if image.ndim == 3:
        if image.shape[2] == 4:
            return cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
        return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    return image


def _line_positions(profile: np.ndarray, min_cov: float, merge_px: int) -> list[float]:
    idx = np.flatnonzero(profile >= min_cov)
    if idx.size == 0:
        return []
    groups: list[list[int]] = [[int(idx[0])]]
    for i in idx[1:]:
        if i - groups[-1][-1] <= merge_px:
            groups[-1].append(int(i))
        else:
            groups.append([int(i)])
    return [(g[0] + g[-1]) / 2 for g in groups]


class _UF:
    def __init__(self, n: int) -> None:
        self.p = list(range(n))

    def find(self, a: int) -> int:
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[rb] = ra


def _sep_present(mask: np.ndarray, fixed: float, lo: float, hi: float, vertical: bool) -> bool:
    """Is there a rule at ``fixed`` (x for vertical, y for horizontal) between lo..hi?"""
    t = 4
    f0, f1 = max(0, int(fixed) - t), int(fixed) + t + 1
    span = hi - lo
    a, b = int(lo + 0.2 * span), int(hi - 0.2 * span)
    if b <= a:
        a, b = int(lo), int(hi)
    if b <= a:
        return True
    band = mask[a:b, f0:f1] if vertical else mask[f0:f1, a:b]
    if band.size == 0:
        return False
    hits = band.any(axis=1 if vertical else 0)
    return float(hits.mean()) >= 0.5


def _rule_masks(image: np.ndarray) -> tuple[np.ndarray, np.ndarray, int, int]:
    """Binary masks (uint8 0/255) of horizontal and vertical rules + kernel lengths."""
    import cv2

    gray = _to_gray(image)
    h_img, w_img = gray.shape[:2]
    bw = cv2.adaptiveThreshold(
        cv2.bitwise_not(gray), 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY, 15, -2
    )
    h_len = max(25, w_img // 25)
    v_len = max(25, h_img // 25)
    rect = cv2.MORPH_RECT
    horiz = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(rect, (h_len, 1)))
    vert = cv2.morphologyEx(bw, cv2.MORPH_OPEN, cv2.getStructuringElement(rect, (1, v_len)))
    k3 = np.ones((3, 3), np.uint8)
    return cv2.dilate(horiz, k3), cv2.dilate(vert, k3), h_len, v_len


def remove_rules(image: np.ndarray) -> np.ndarray:
    """Return a copy of ``image`` with table rules painted white.

    OCR engines (Tesseract in particular) often fail on text boxed by grid lines; running
    OCR on this cleaned copy while detecting tables on the original fixes that. Output
    has the same shape/dtype as the input; coordinates are unchanged.

    Conservative by design: only lines that form a *grid* are removed — a horizontal
    rule must cross at least two vertical rules and vice versa. Text strokes (``l``,
    ``I``, ``1``, dashes, underlines) and lone separator lines never qualify, so a page
    without a ruled table comes back unchanged.
    """
    import cv2

    horiz, vert, _, _ = _rule_masks(image)
    out = image.copy()
    if not horiz.any() or not vert.any():
        return out
    n_h, lab_h = cv2.connectedComponents(horiz, connectivity=8)
    n_v, lab_v = cv2.connectedComponents(vert, connectivity=8)
    cross = (horiz > 0) & (vert > 0)
    if not cross.any():
        return out
    pairs = np.unique(np.stack([lab_h[cross], lab_v[cross]], axis=1), axis=0)
    pairs = pairs[(pairs[:, 0] > 0) & (pairs[:, 1] > 0)]
    if pairs.size == 0:
        return out
    h_ids, h_counts = np.unique(pairs[:, 0], return_counts=True)
    v_ids, v_counts = np.unique(pairs[:, 1], return_counts=True)
    keep_h = h_ids[h_counts >= 2]
    keep_v = v_ids[v_counts >= 2]
    if keep_h.size == 0 or keep_v.size == 0:
        return out
    mask = np.isin(lab_h, keep_h) | np.isin(lab_v, keep_v)
    mask = cv2.dilate(mask.astype(np.uint8) * 255, np.ones((3, 3), np.uint8)) > 0
    out[mask] = 255
    return out


def detect_ruled(image: np.ndarray, blocks: list[Block], *, min_cell_px: int = 10) -> list[Table]:
    """Detect tables drawn with ruling lines and fill them with OCR words.

    Args:
        image: page image (BGR, BGRA or grayscale uint8) in the blocks' coordinates.
        blocks: OCR blocks of the page (words are assigned to cells by centre point).
        min_cell_px: rules closer than this are treated as one (double borders).

    Returns:
        Tables with ``detector="lines"``, top to bottom. Spanning cells (missing
        separators) get ``row_span``/``col_span`` and are stored at their top-left slot.
    """
    import cv2

    if image is None or image.size == 0:
        return []
    horiz, vert, h_len, v_len = _rule_masks(image)
    grid_mask = cv2.bitwise_or(horiz, vert)
    contours, _ = cv2.findContours(grid_mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    words = page_words(blocks)
    tables: list[Table] = []
    for cnt in contours:
        x, y, w, h = cv2.boundingRect(cnt)
        if w < 3 * min_cell_px or h < 2 * min_cell_px:
            continue
        hm = horiz[y : y + h, x : x + w] > 0
        vm = vert[y : y + h, x : x + w] > 0
        ys = _line_positions(hm.sum(axis=1), min(h_len, 0.5 * w), min_cell_px)
        xs = _line_positions(vm.sum(axis=0), min(v_len, 0.5 * h), min_cell_px)
        if len(ys) < 2 or len(xs) < 2:
            continue
        n_rows, n_cols = len(ys) - 1, len(xs) - 1
        if n_rows * n_cols < 2:
            continue
        table = _build_ruled(hm, vm, xs, ys, x, y, words)
        if table is not None:
            tables.append(table)
    tables.sort(key=lambda t: (t.bbox.y0 if t.bbox else 0, t.bbox.x0 if t.bbox else 0))
    return tables


def _build_ruled(
    hm: np.ndarray,
    vm: np.ndarray,
    xs: list[float],
    ys: list[float],
    ox: int,
    oy: int,
    words: list[_W],
) -> Table | None:
    n_rows, n_cols = len(ys) - 1, len(xs) - 1
    uf = _UF(n_rows * n_cols)
    for r in range(n_rows):
        for c in range(n_cols - 1):
            if not _sep_present(vm, xs[c + 1], ys[r], ys[r + 1], vertical=True):
                uf.union(r * n_cols + c, r * n_cols + c + 1)
    for r in range(n_rows - 1):
        for c in range(n_cols):
            if not _sep_present(hm, ys[r + 1], xs[c], xs[c + 1], vertical=False):
                uf.union(r * n_cols + c, (r + 1) * n_cols + c)

    # Groups -> rectangles (expand to bounding rect until stable).
    changed = True
    while changed:
        changed = False
        groups: dict[int, list[int]] = {}
        for i in range(n_rows * n_cols):
            groups.setdefault(uf.find(i), []).append(i)
        for members in groups.values():
            rs = [m // n_cols for m in members]
            cs = [m % n_cols for m in members]
            for r in range(min(rs), max(rs) + 1):
                for c in range(min(cs), max(cs) + 1):
                    if uf.find(r * n_cols + c) != uf.find(members[0]):
                        uf.union(members[0], r * n_cols + c)
                        changed = True

    groups = {}
    for i in range(n_rows * n_cols):
        groups.setdefault(uf.find(i), []).append(i)
    if len(groups) < 2:
        return None

    cells: list[TableCell] = []
    cell_words: list[list[_W]] = []
    for members in groups.values():
        r0 = min(m // n_cols for m in members)
        r1 = max(m // n_cols for m in members)
        c0 = min(m % n_cols for m in members)
        c1 = max(m % n_cols for m in members)
        bbox = BBox(ox + xs[c0], oy + ys[r0], ox + xs[c1 + 1], oy + ys[r1 + 1])
        cells.append(
            TableCell(row=r0, col=c0, bbox=bbox, row_span=r1 - r0 + 1, col_span=c1 - c0 + 1)
        )
        cell_words.append([])

    tbox = BBox(ox + xs[0], oy + ys[0], ox + xs[-1], oy + ys[-1])
    for w in words:
        cx, cy = w.bbox.center
        if not tbox.contains_point(cx, cy) or _JUNK_RE.match(w.text):
            continue
        for i, cell in enumerate(cells):
            assert cell.bbox is not None
            if cell.bbox.contains_point(cx, cy):
                cell_words[i].append(w)
                break

    confs: list[float] = []
    for cell, ws in zip(cells, cell_words, strict=True):
        cell.text = _cell_text(ws)
        wc = [w.confidence for w in ws if w.confidence is not None]
        cell.confidence = _mean(wc)
        confs.extend(wc)
    cells.sort(key=lambda c: (c.row, c.col))

    filled = sum(1 for c in cells if c.text) / len(cells)
    word_conf = _mean(confs)
    spans = sum(1 for c in cells if c.row_span > 1 or c.col_span > 1) / len(cells)
    conf = 0.55 + 0.25 * filled + 0.2 * (word_conf if word_conf is not None else 0.5)
    conf -= 0.15 * spans
    table = Table(
        n_rows=n_rows,
        n_cols=n_cols,
        cells=cells,
        bbox=tbox,
        confidence=round(max(0.05, min(0.99, conf)), 3),
        detector="lines",
    )
    _mark_header(table)
    return table


# --------------------------------------------------------------------------- borderless


def _segment_rows(words: list[_W], gap_factor: float) -> list[_Row]:
    rows = _group_rows(words)
    for r in rows:
        h = r.height
        seg = _Seg(words=[r.words[0]])
        for prev, w in zip(r.words, r.words[1:], strict=False):
            if w.bbox.x0 - prev.bbox.x1 > gap_factor * h:
                r.segs.append(seg)
                seg = _Seg(words=[w])
            else:
                seg.words.append(w)
        r.segs.append(seg)
    return rows


def _overlaps(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return min(a[1], b[1]) - max(a[0], b[0]) > 0


def _assign(row: _Row, bands: list[tuple[float, float]]) -> list[int] | None:
    """Map each segment of ``row`` to a band index (-1 = new band); None if inconsistent."""
    out: list[int] = []
    for s in row.segs:
        sb = s.bbox
        hit = [i for i, b in enumerate(bands) if _overlaps((sb.x0, sb.x1), b)]
        if len(hit) > 1:
            return None
        out.append(hit[0] if hit else -1)
    used = [i for i in out if i >= 0]
    if len(used) != len(set(used)):
        return None
    return out


def _try_add(row: _Row, bands: list[tuple[float, float]]) -> list[tuple[float, float]] | None:
    assign = _assign(row, bands)
    if assign is None:
        return None
    if len(row.segs) < 2 and (not assign or assign[0] < 0):
        return None  # a lone segment must fall in an existing column
    new = list(bands)
    for s, i in zip(row.segs, assign, strict=True):
        sb = s.bbox
        if i >= 0:
            new[i] = (min(new[i][0], sb.x0), max(new[i][1], sb.x1))
        else:
            new.append((sb.x0, sb.x1))
    new.sort()
    for a, b in zip(new, new[1:], strict=False):
        if _overlaps(a, b):
            return None
    return new


def _finalize(rows: list[_Row], bands: list[tuple[float, float]]) -> Table | None:
    while rows and len(rows[-1].segs) < 2:
        rows = rows[:-1]
    while rows and len(rows[0].segs) < 2:
        rows = rows[1:]
    if not rows:
        return None
    multi = sum(1 for r in rows if len(r.segs) >= 2)
    n_cols = len(bands)
    if n_cols < 2 or multi < 2 or len(rows) < (2 if n_cols >= 3 else 3):
        return None
    segs = [s for r in rows for s in r.segs]
    words_per_cell = [len(s.words) for s in segs]
    if median(words_per_cell) > 4 or sum(1 for n in words_per_cell if n > 6) > 0.3 * len(segs):
        return None  # looks like side-by-side text columns, not a table

    cells: list[TableCell] = []
    confs: list[float] = []
    filled = 0
    for ri, r in enumerate(rows):
        by_col: dict[int, _Seg] = {}
        for s in r.segs:
            sb = s.bbox
            col = next(i for i, b in enumerate(bands) if _overlaps((sb.x0, sb.x1), b))
            by_col[col] = s
        for ci, band in enumerate(bands):
            s = by_col.get(ci)
            if s is not None:
                wc = [w.confidence for w in s.words if w.confidence is not None]
                confs.extend(wc)
                filled += 1
                cells.append(
                    TableCell(row=ri, col=ci, text=s.text, bbox=s.bbox, confidence=_mean(wc))
                )
            else:
                cells.append(TableCell(row=ri, col=ci, bbox=BBox(band[0], r.y0, band[1], r.y1)))
    n_rows = len(rows)
    tbox = BBox.union_all(c.bbox for c in cells)
    fill = filled / (n_rows * n_cols)
    numeric_col = any(
        sum(_is_numeric(c.text) for c in cells if c.col == ci and c.row > 0 and c.text)
        >= max(1, 0.6 * (n_rows - 1))
        for ci in range(n_cols)
    )
    wconf = _mean(confs)
    conf = 0.25 + 0.3 * fill + 0.15 * min(1.0, n_rows / 6) + 0.15 * float(numeric_col)
    conf += 0.15 * (wconf if wconf is not None else 0.5)
    table = Table(
        n_rows=n_rows,
        n_cols=n_cols,
        cells=cells,
        bbox=tbox,
        confidence=round(max(0.05, min(0.95, conf)), 3),
        detector="whitespace",
    )
    _mark_header(table)
    return table


def detect_borderless(
    blocks: list[Block],
    *,
    exclude: list[BBox] | None = None,
    gap_factor: float = 1.3,
    max_row_gap: float = 2.5,
) -> list[Table]:
    """Detect tables without rules from word alignment.

    Args:
        blocks: OCR blocks (block grouping is ignored; words are regrouped into rows).
        exclude: regions (e.g. ruled tables) whose words are ignored.
        gap_factor: a horizontal gap wider than ``gap_factor x row height`` splits cells.
        max_row_gap: rows further apart than ``max_row_gap x row height`` end a table.

    Returns:
        Tables with ``detector="whitespace"``, top to bottom.
    """
    words = page_words(blocks)
    if exclude:
        words = [w for w in words if not any(e.contains_point(*w.bbox.center) for e in exclude)]
    if not words:
        return []
    rows = _segment_rows(words, gap_factor)
    tables: list[Table] = []
    cand: list[_Row] = []
    bands: list[tuple[float, float]] = []

    def close() -> None:
        nonlocal cand, bands
        if cand:
            t = _finalize(cand, bands)
            if t is not None:
                tables.append(t)
        cand, bands = [], []

    for row in rows:
        if cand:
            gap = row.y0 - cand[-1].y1
            if gap > max_row_gap * max(row.height, cand[-1].height):
                close()
            else:
                new = _try_add(row, bands)
                if new is not None:
                    cand.append(row)
                    bands = new
                    continue
                close()
        if len(row.segs) >= 2:
            cand = [row]
            bands = sorted((s.bbox.x0, s.bbox.x1) for s in row.segs)
    close()
    return tables


# --------------------------------------------------------------------------- facade


def detect(image: np.ndarray | None, blocks: list[Block]) -> list[Table]:
    """Detect all tables on a page: ruled tables first, then borderless ones.

    ``image`` may be None (e.g. a PDF text layer without a raster), in which case only
    the borderless detector runs. Tables are returned top to bottom.
    """
    ruled = detect_ruled(image, blocks) if image is not None else []
    loose = detect_borderless(blocks, exclude=[t.bbox for t in ruled if t.bbox is not None])
    out = ruled + loose
    out.sort(key=lambda t: (t.bbox.y0 if t.bbox else 0, t.bbox.x0 if t.bbox else 0))
    return out
