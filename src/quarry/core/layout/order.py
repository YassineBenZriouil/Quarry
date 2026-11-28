"""Reading order, column detection and paragraph reconstruction from OCR blocks.

The algorithm is a recursive XY-cut with two refinements:

* **Column zones.** Horizontal strips that share a common vertical gutter are merged
  before cutting vertically, so a full-width title followed by two columns reads
  ``title, left column, right column`` instead of interleaving the columns paragraph by
  paragraph.
* **Rows vs. columns.** A vertical gutter only counts as a column split when the content
  on both sides looks like running text (wide blocks or long multi-line blocks). Narrow,
  short blocks separated by a gutter (forms, ``Label   value`` lines, borderless tables)
  are read row by row instead, left to right.

Blocks without a bbox keep their relative order and are appended at the end.
"""

from __future__ import annotations

from statistics import median

from quarry.core.models import BBox, Block, BlockKind, Line

__all__ = ["sort_blocks", "detect_columns", "group_paragraphs"]

# A block at least this fraction of the page width counts as "running text" width.
_WIDE_FRACTION = 0.18
# Minimum gutter between columns as a fraction of the page width (and absolute px).
_GUTTER_FRACTION = 0.015
_GUTTER_MIN_PX = 8.0


def _box(b: Block) -> BBox:
    assert b.bbox is not None
    return b.bbox


def _merge_intervals(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for a, b in sorted(intervals):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _gaps(intervals: list[tuple[float, float]], min_gap: float) -> list[tuple[float, float]]:
    merged = _merge_intervals(intervals)
    return [
        (merged[i][1], merged[i + 1][0])
        for i in range(len(merged) - 1)
        if merged[i + 1][0] - merged[i][1] >= min_gap
    ]


def _min_gutter(page_width: float) -> float:
    return max(_GUTTER_MIN_PX, _GUTTER_FRACTION * page_width)


def _split_by_gaps(
    blocks: list[Block], gaps: list[tuple[float, float]], axis: int
) -> list[list[Block]]:
    """Split blocks into groups separated by ``gaps`` along x (axis=0) or y (axis=1)."""
    groups: list[list[Block]] = [[] for _ in range(len(gaps) + 1)]
    for b in blocks:
        bb = _box(b)
        c = (bb.x0 + bb.x1) / 2 if axis == 0 else (bb.y0 + bb.y1) / 2
        idx = sum(1 for g in gaps if c > g[0])
        groups[idx].append(b)
    return [g for g in groups if g]


def _line_count(b: Block) -> int:
    return len(b.lines) if b.lines else max(1, b.text.count("\n") + 1)


def _is_column_split(groups: list[list[Block]], page_width: float) -> bool:
    """True when content on each side of the gutters looks like running text columns."""
    if len(groups) < 2:
        return False
    wide = _WIDE_FRACTION * page_width
    for g in groups:
        has_wide = any(_box(b).width >= wide for b in g)
        has_long = any(_line_count(b) >= 3 and _box(b).width >= wide * 0.6 for b in g)
        if not (has_wide or has_long):
            return False
    return True


def _vertical_gaps(blocks: list[Block], page_width: float) -> list[tuple[float, float]]:
    return _gaps([(_box(b).x0, _box(b).x1) for b in blocks], _min_gutter(page_width))


def _horizontal_gaps(blocks: list[Block]) -> list[tuple[float, float]]:
    ivs = []
    for b in blocks:
        bb = _box(b)
        shrink = min(2.0, bb.height * 0.1)
        ivs.append((bb.y0 + shrink, max(bb.y0 + shrink, bb.y1 - shrink)))
    return _gaps(ivs, 0.5)


def _row_sort(blocks: list[Block]) -> list[Block]:
    """Group blocks into visual rows by vertical overlap, then sort each row by x."""
    rows: list[list[Block]] = []
    for b in sorted(blocks, key=lambda b: (_box(b).center[1], _box(b).x0)):
        bb = _box(b)
        if rows:
            last = rows[-1]
            ry0 = min(_box(x).y0 for x in last)
            ry1 = max(_box(x).y1 for x in last)
            overlap = min(ry1, bb.y1) - max(ry0, bb.y0)
            if overlap > 0.5 * min(bb.height, ry1 - ry0):
                last.append(b)
                continue
        rows.append([b])
    return [b for row in rows for b in sorted(row, key=lambda b: _box(b).x0)]


def _common_gutter(
    a: list[tuple[float, float]], b: list[tuple[float, float]]
) -> list[tuple[float, float]]:
    out = []
    for g1 in a:
        for g2 in b:
            lo, hi = max(g1[0], g2[0]), min(g1[1], g2[1])
            if hi > lo:
                out.append((lo, hi))
    return out


def _xy_cut(blocks: list[Block], page_width: float, depth: int = 0) -> list[Block]:
    if len(blocks) <= 1 or depth > 40:
        return list(blocks)

    vgaps = _vertical_gaps(blocks, page_width)
    if vgaps:
        groups = _split_by_gaps(blocks, vgaps, axis=0)
        if len(groups) > 1 and _is_column_split(groups, page_width):
            return [b for g in groups for b in _xy_cut(g, page_width, depth + 1)]

    hgaps = _horizontal_gaps(blocks)
    if not hgaps:
        return _row_sort(blocks)

    strips = _split_by_gaps(blocks, hgaps, axis=1)
    if len(strips) == 1:
        return _row_sort(blocks)

    # Merge consecutive strips that share a column gutter into one zone.
    zones: list[list[Block]] = []
    zone_gutter: list[tuple[float, float]] = []
    for strip in strips:
        sg = _vertical_gaps(strip, page_width)
        if sg and not _is_column_split(_split_by_gaps(strip, sg, axis=0), page_width):
            sg = []
        if zones and zone_gutter and sg:
            common = _common_gutter(zone_gutter, sg)
            if common:
                zones[-1].extend(strip)
                zone_gutter = common
                continue
        zones.append(list(strip))
        zone_gutter = sg

    out: list[Block] = []
    for z in zones:
        if len(z) == len(blocks):  # no progress possible; avoid infinite recursion
            out.extend(_row_sort(z))
        else:
            out.extend(_xy_cut(z, page_width, depth + 1))
    return out


def sort_blocks(blocks: list[Block], page_width: int) -> list[Block]:
    """Return ``blocks`` in natural reading order (multi-column aware).

    Args:
        blocks: OCR blocks in any order, in page-pixel coordinates.
        page_width: width of the page image in pixels (scales the gutter thresholds).

    Returns:
        A new list with the same Block objects, reordered. Blocks without a bbox are
        appended at the end in their original relative order.
    """
    boxed = [b for b in blocks if b.bbox is not None]
    unboxed = [b for b in blocks if b.bbox is None]
    width = (
        float(page_width)
        if page_width and page_width > 0
        else float(max((_box(b).x1 for b in boxed), default=1.0))
    )
    return _xy_cut(boxed, width) + unboxed


def detect_columns(blocks: list[Block], page_width: int) -> list[tuple[float, float]]:
    """Detect text columns as ``(x0, x1)`` ranges, left to right.

    Full-width blocks (titles, headers spanning the gutters) are ignored. Returns a
    single range covering all content when the page is single-column, and an empty
    list when no block has a bbox.
    """
    boxed = [b for b in blocks if b.bbox is not None]
    if not boxed:
        return []
    width = float(page_width) if page_width > 0 else max(_box(b).x1 for b in boxed)
    by_width = sorted(boxed, key=lambda b: _box(b).width, reverse=True)
    # Ignore up to a quarter of the blocks, widest first (titles/headers spanning gutters).
    for k in range(len(boxed) // 4 + 1):
        rest = by_width[k:]
        gaps = _vertical_gaps(rest, width)
        if gaps:
            groups = _split_by_gaps(rest, gaps, axis=0)
            if len(groups) > 1 and _is_column_split(groups, width):
                return [(min(_box(b).x0 for b in g), max(_box(b).x1 for b in g)) for g in groups]
    return [(min(_box(b).x0 for b in boxed), max(_box(b).x1 for b in boxed))]


def _lines_of(b: Block) -> list[Line]:
    if b.lines:
        return list(b.lines)
    return [Line(text=b.text, bbox=b.bbox, confidence=b.confidence, handwritten=b.handwritten)]


def group_paragraphs(blocks: list[Block], page_width: int) -> list[Block]:
    """Merge consecutive line-level blocks into paragraph blocks.

    Useful for line-level engines (RapidOCR, TrOCR) that return one Block per line.
    Blocks are first put in reading order with :func:`sort_blocks`; then a block is
    appended to the previous paragraph when both are TEXT blocks, the vertical gap is
    small (< 0.8 x median line height), line heights are similar and they overlap
    horizontally (same column). Title/table/figure blocks are never merged.
    """
    ordered = sort_blocks(blocks, page_width)
    heights = [ln.bbox.height for b in ordered for ln in _lines_of(b) if ln.bbox is not None]
    med_h = median(heights) if heights else 0.0

    out: list[Block] = []
    current: list[Line] = []
    current_kind: BlockKind | None = None

    def flush() -> None:
        nonlocal current, current_kind
        if current:
            out.append(Block.from_lines(current, kind=current_kind or BlockKind.TEXT))
        current, current_kind = [], None

    for b in ordered:
        lines = _lines_of(b)
        if b.kind != BlockKind.TEXT or b.bbox is None or med_h <= 0:
            flush()
            out.append(b)
            continue
        if current:
            prev = current[-1].bbox
            first = lines[0].bbox
            if prev is not None and first is not None:
                gap = first.y0 - prev.y1
                h_ratio = max(prev.height, first.height) / max(1.0, min(prev.height, first.height))
                overlap = min(prev.x1, first.x1) - max(prev.x0, first.x0)
                same_col = overlap > 0.3 * min(prev.width, first.width)
                if -0.3 * med_h <= gap <= 0.8 * med_h and h_ratio < 1.6 and same_col:
                    current.extend(lines)
                    continue
            flush()
        current = list(lines)
        current_kind = BlockKind.TEXT
    flush()
    return out
