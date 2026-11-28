"""Hand-built model helpers shared by test_layout / test_extract / test_export."""

from __future__ import annotations

from quarry.core.models import BBox, Block, BlockKind, Line, Word

CHAR_W = 12
LINE_H = 24
SPACE = 10


def make_line(text: str, x: float, y: float, conf: float = 0.95, char_w: float = CHAR_W,
              h: float = LINE_H) -> Line:  # fmt: skip
    """A Line whose words are laid out left to right starting at (x, y)."""
    words = []
    cx = x
    for tok in text.split():
        w = len(tok) * char_w
        words.append(Word(tok, BBox(cx, y, cx + w, y + h), conf))
        cx += w + SPACE
    return Line.from_words(words)


def make_block(lines: list[str], x: float, y: float, gap: float = 10.0,
               kind: BlockKind = BlockKind.TEXT, **kw) -> Block:  # fmt: skip
    """A Block of ``lines`` stacked vertically from (x, y)."""
    out = [make_line(t, x, y + i * (LINE_H + gap), **kw) for i, t in enumerate(lines)]
    return Block.from_lines(out, kind=kind)


LEGACY_ROWS = [
    ["Nom", "Stock", "Category"],
    ["Med 1", "12", "Analgésiques"],
    ["Med 2", "32", "Antibiotiques"],
    ["Med 3", "34", "Hypotenseurs"],
    ["Med 4", "13", "Analgésiques"],
    ["Med 5", "55", "Antibiotiques"],
    ["Med 6", "75", "Hypotenseurs"],
    ["Med 7", "21", "Analgésiques"],
]


def legacy_column_blocks(x_cols=(60, 400, 700), y0: float = 100, pitch: float = 40) -> list[Block]:
    """The original app's sample table as Tesseract saw it: one block per *column*."""
    blocks = []
    for c, x in enumerate(x_cols):
        lines = [make_line(row[c], x, y0 + r * pitch) for r, row in enumerate(LEGACY_ROWS)]
        blocks.append(Block.from_lines(lines))
    return blocks
