"""Layout-aware text rendering: reading order with tables placed where they appear.

Pure functions over the models (no OpenCV); the exporters reuse them.
"""

from __future__ import annotations

from quarry.core.models import BBox, Block, BlockKind, Line, Page, Table

from .order import sort_blocks

__all__ = [
    "layout_items",
    "table_to_markdown",
    "table_to_text",
    "to_markdown_layout",
    "to_text_layout",
]


def _inside(bbox: BBox | None, region: BBox) -> bool:
    if bbox is None:
        return False
    cx, cy = bbox.center
    return region.contains_point(cx, cy)


def layout_items(page: Page) -> list[Block | Table]:
    """Return the page content in reading order, tables in place of the text they cover.

    Blocks are ordered with :func:`~quarry.core.layout.order.sort_blocks`. Lines whose
    centre lies inside a table's bbox are removed from their block (the table replaces
    them); the table is emitted at the position of the first block it consumed, or by
    its top edge when it consumed none. Returned blocks are new objects when trimmed.
    """
    tables = [t for t in page.tables if t.n_rows > 0 and t.n_cols > 0]
    regions = [(t, t.bbox) for t in tables if t.bbox is not None]
    placed: set[int] = set()
    items: list[Block | Table] = []
    for b in sort_blocks(page.blocks, page.width):
        if not regions:
            items.append(b)
            continue
        if b.lines:
            keep: list[Line] = []
            hit: list[Table] = []
            for ln in b.lines:
                t = next((t for t, r in regions if _inside(ln.bbox, r)), None)
                if t is None:
                    keep.append(ln)
                elif id(t) not in placed and all(h is not t for h in hit):
                    hit.append(t)
            consumed = len(keep) != len(b.lines)
        else:
            t = next((t for t, r in regions if _inside(b.bbox, r)), None)
            keep, hit, consumed = (
                [],
                ([t] if t is not None and id(t) not in placed else []),
                (t is not None),
            )
        if not consumed:
            items.append(b)
            continue
        # Text lines above the table stay before it, lines below after it.
        first_top = min(r.y0 for t, r in regions if any(h is t for h in hit)) if hit else None
        before = [
            ln for ln in keep if first_top is not None and ln.bbox and ln.bbox.y1 <= first_top
        ]
        after = [ln for ln in keep if all(ln is not x for x in before)]
        if before:
            items.append(Block.from_lines(before, kind=b.kind))
        for t in hit:
            items.append(t)
            placed.add(id(t))
        if after:
            items.append(Block.from_lines(after, kind=b.kind))
    # Tables that consumed no text: insert by their top edge.
    for t in tables:
        if id(t) in placed:
            continue
        top = t.bbox.y0 if t.bbox else float("inf")
        pos = len(items)
        for i, it in enumerate(items):
            box = it.bbox
            if box is not None and box.y0 > top:
                pos = i
                break
        items.insert(pos, t)
        placed.add(id(t))
    return items


def _md_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("|", "\\|").replace("\n", "<br>").strip()


def table_to_markdown(table: Table) -> str:
    """Render a table as a GitHub-flavoured Markdown table.

    The first header row (or the first row when none is flagged) becomes the GFM header.
    Spanned slots render as empty cells; ``|`` is escaped and newlines become ``<br>``.
    """
    grid = table.grid()
    if not grid or table.n_cols == 0:
        return ""
    header_idx = table.header_rows[0] if table.header_rows else 0
    header = grid[header_idx]
    body = [r for i, r in enumerate(grid) if i != header_idx]
    if not table.header_rows:
        header = [f"Column {i + 1}" for i in range(table.n_cols)]
        body = grid
    lines = [
        "| " + " | ".join(_md_escape(c) or " " for c in header) + " |",
        "| " + " | ".join("---" for _ in header) + " |",
    ]
    lines += ["| " + " | ".join(_md_escape(c) for c in r) + " |" for r in body]
    return "\n".join(lines)


def table_to_text(table: Table, sep: str = "  ") -> str:
    """Render a table as aligned plain-text columns (padded with spaces)."""
    grid = [[c.replace("\n", " ") for c in r] for r in table.grid()]
    if not grid:
        return ""
    widths = [max(len(r[c]) for r in grid) for c in range(table.n_cols)]
    return "\n".join(
        sep.join(r[c].ljust(widths[c]) for c in range(table.n_cols)).rstrip() for r in grid
    )


def _block_markdown(b: Block) -> str:
    text = b.text.strip()
    if not text:
        return ""
    if b.kind == BlockKind.TITLE:
        return "## " + " ".join(text.split())
    if b.kind == BlockKind.LIST:
        out = []
        for ln in text.splitlines():
            ln = ln.strip()
            if ln:
                out.append(ln if ln[:1] in "-*•" else f"- {ln}")
        return "\n".join(o.replace("• ", "- ", 1) if o.startswith("•") else o for o in out)
    return text


def to_markdown_layout(page: Page) -> str:
    """Render one page as Markdown: blocks in reading order, tables as GFM tables."""
    parts = []
    for it in layout_items(page):
        s = table_to_markdown(it) if isinstance(it, Table) else _block_markdown(it)
        if s:
            parts.append(s)
    return "\n\n".join(parts)


def to_text_layout(page: Page) -> str:
    """Render one page as plain text: reading order, tables as aligned columns."""
    parts = []
    for it in layout_items(page):
        s = table_to_text(it) if isinstance(it, Table) else it.text.strip()
        if s:
            parts.append(s)
    return "\n\n".join(parts)
