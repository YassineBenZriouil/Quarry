"""Layout: reading order, columns, paragraphs, ruled + borderless tables, rendering."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from conftest import GRID_ROWS, make_grid_table
from data_fixtures import LEGACY_ROWS, legacy_column_blocks, make_block, make_line
from quarry.core import platform
from quarry.core.layout import (
    detect,
    detect_borderless,
    detect_columns,
    detect_header,
    detect_ruled,
    group_paragraphs,
    layout_items,
    remove_rules,
    sort_blocks,
    table_to_markdown,
    table_to_text,
    to_markdown_layout,
    to_text_layout,
)
from quarry.core.models import BBox, Block, BlockKind, Line, Page, Table, TableCell, Word

TESSERACT = platform.find_tesseract(use_settings=False)
needs_tesseract = pytest.mark.skipif(TESSERACT is None, reason="Tesseract not installed")

LOREM = "lorem ipsum dolor sit amet consectetur adipiscing elit sed do"


# --------------------------------------------------------------------------- reading order


def _two_column_page() -> tuple[list[Block], dict[str, Block]]:
    title = make_block(["A wide title spanning both columns of the page here"], 60, 40,
                       kind=BlockKind.TITLE)  # fmt: skip
    l1 = make_block([LOREM[:40]] * 3, 60, 120)
    l2 = make_block([LOREM[:40]] * 3, 60, 260)
    r1 = make_block([LOREM[:40]] * 3, 620, 120)
    r2 = make_block([LOREM[:40]] * 3, 620, 260)
    return [r2, l2, title, r1, l1], {"title": title, "l1": l1, "l2": l2, "r1": r1, "r2": r2}


def test_two_columns_read_column_by_column_after_title():
    blocks, b = _two_column_page()
    ordered = sort_blocks(blocks, 1200)
    assert [id(x) for x in ordered] == [id(b[k]) for k in ("title", "l1", "l2", "r1", "r2")]


def test_detect_columns_finds_two_ranges():
    blocks, _ = _two_column_page()
    cols = detect_columns(blocks, 1200)
    assert len(cols) == 2
    assert cols[0][1] < cols[1][0]


def test_single_column_is_top_to_bottom():
    a = make_block(["first paragraph line"], 60, 300)
    b = make_block(["second"], 60, 100)
    c = make_block(["third"], 60, 500)
    assert sort_blocks([a, b, c], 1000) == [b, a, c]


def test_form_rows_read_left_to_right():
    """Narrow label/value blocks separated by a gutter are rows, not columns."""
    blocks = []
    for i, (k, v) in enumerate([("Name:", "Alice"), ("City:", "Paris"), ("Zip:", "75001")]):
        blocks.append(make_block([v], 400, 100 + i * 60))
        blocks.append(make_block([k], 60, 100 + i * 60))
    texts = [b.text for b in sort_blocks(blocks, 1000)]
    assert texts == ["Name:", "Alice", "City:", "Paris", "Zip:", "75001"]


def test_blocks_without_bbox_are_appended():
    a = make_block(["boxed"], 10, 10)
    loose = Block(text="no geometry")
    assert sort_blocks([loose, a], 500) == [a, loose]


def test_group_paragraphs_merges_line_blocks_per_column():
    lines = [Block.from_lines([make_line(f"left line {i}", 60, 100 + i * 30)]) for i in range(3)]
    lines += [Block.from_lines([make_line(f"left after gap {i}", 60, 300 + i * 30)])
              for i in range(2)]  # fmt: skip
    paras = group_paragraphs(lines, 1000)
    assert [len(p.lines) for p in paras] == [3, 2]
    assert paras[0].text.splitlines()[0] == "left line 0"


# --------------------------------------------------------------------------- borderless tables


def test_borderless_rebuilds_legacy_column_output_as_rows():
    """The original app printed this table column by column; Quarry rebuilds the rows."""
    blocks = legacy_column_blocks()
    tables = detect_borderless(blocks)
    assert len(tables) == 1
    t = tables[0]
    assert t.detector == "whitespace"
    assert (t.n_rows, t.n_cols) == (8, 3)
    assert t.grid() == LEGACY_ROWS
    assert t.header_rows == [0]
    assert 0.5 < (t.confidence or 0) <= 0.95
    assert t.bbox is not None


def test_borderless_tolerates_missing_cells():
    rows = [r[:] for r in LEGACY_ROWS]
    blocks = []
    for r, row in enumerate(rows):
        for c, x in enumerate((60, 400, 700)):
            if (r, c) == (3, 2):
                continue  # empty cell
            blocks.append(Block.from_lines([make_line(row[c], x, 100 + r * 40)]))
    (t,) = detect_borderless(blocks)
    assert t.grid()[3] == ["Med 3", "34", ""]


def test_running_text_columns_are_not_a_table():
    blocks = []
    for i in range(8):
        blocks.append(Block.from_lines([make_line(LOREM, 60, 100 + i * 34, char_w=6)]))
        blocks.append(Block.from_lines([make_line(LOREM, 620, 100 + i * 34, char_w=6)]))
    assert detect_borderless(blocks) == []


def test_detect_without_image_runs_borderless_only():
    tables = detect(None, legacy_column_blocks())
    assert [t.detector for t in tables] == ["whitespace"]


def test_detect_header_heuristics():
    assert detect_header([["Item", "Qty"], ["Apple", "3"], ["Pear", "4"]])
    assert not detect_header([["1", "2"], ["3", "4"]])
    assert detect_header([["Name", "City"], ["alice", "paris"], ["bob", "rome"]])
    assert not detect_header([["only one row"]])


# --------------------------------------------------------------------------- ruled tables


def _blocks_from_tesseract(img: np.ndarray) -> list[Block]:
    import pytesseract

    pytesseract.pytesseract.tesseract_cmd = TESSERACT
    d = pytesseract.image_to_data(remove_rules(img), output_type=pytesseract.Output.DICT)
    lines: dict[tuple[int, int, int], list[Word]] = {}
    for i, text in enumerate(d["text"]):
        if not text.strip():
            continue
        key = (d["block_num"][i], d["par_num"][i], d["line_num"][i])
        box = BBox.from_xywh(d["left"][i], d["top"][i], d["width"][i], d["height"][i])
        lines.setdefault(key, []).append(Word(text, box, max(0.0, float(d["conf"][i])) / 100))
    return [Block.from_lines([Line.from_words(ws)]) for ws in lines.values()]


@needs_tesseract
def test_ruled_table_from_tesseract_words(grid_table_image):
    img = cv2.imdecode(np.fromfile(str(grid_table_image), np.uint8), cv2.IMREAD_COLOR)
    blocks = _blocks_from_tesseract(img)
    tables = detect(img, blocks)
    ruled = [t for t in tables if t.detector == "lines"]
    assert len(ruled) == 1, tables
    assert len(tables) == 1  # borderless must not re-detect the same words
    t = ruled[0]
    assert (t.n_rows, t.n_cols) == (3, 3)
    got = [[c.lower() for c in row] for row in t.grid()]
    want = [[c.lower() for c in row] for row in GRID_ROWS]
    matches = sum(g == w for gr, wr in zip(got, want, strict=True)
                  for g, w in zip(gr, wr, strict=True))  # fmt: skip
    assert matches >= 8, t.grid()
    assert t.header_rows == [0]
    assert (t.confidence or 0) > 0.7


def test_ruled_grid_geometry_without_words():
    img = make_grid_table()
    (t,) = detect_ruled(img, [])
    assert (t.n_rows, t.n_cols) == (3, 3)
    assert t.detector == "lines"
    assert all(c.text == "" for c in t.cells)
    # The cell grid follows the drawn rules (margin 30, 220 x 70 cells).
    c11 = t.cell(1, 1)
    assert c11 is not None and c11.bbox is not None
    assert abs(c11.bbox.x0 - 250) < 6 and abs(c11.bbox.y0 - 100) < 6


def test_ruled_missing_separator_becomes_span():
    img = make_grid_table([["Merged header", "", "X"], ["a", "b", "c"], ["d", "e", "f"]])
    # Erase the vertical rule between columns 0 and 1 in row 0 (x = 30 + 220).
    cv2.line(img, (250, 32), (250, 98), (255, 255, 255), 6)
    words = [make_line("Merged header", 50, 120 - 40)]
    (t,) = detect_ruled(img, [Block.from_lines(words)])
    head = t.cell(0, 0)
    assert head is not None and head.col_span == 2 and head.row_span == 1
    assert head.text == "Merged header"
    assert t.cell(0, 1) is None  # covered slot is not stored
    assert t.cell(1, 1) is not None


def test_remove_rules_keeps_shape_and_whitens_lines():
    img = make_grid_table()
    out = remove_rules(img)
    assert out.shape == img.shape and out.dtype == img.dtype
    assert out[30, 100].tolist() == [255, 255, 255]  # top rule erased
    assert (out < 128).any()  # text survives


def test_no_tables_on_plain_text_image():
    from conftest import make_text_image

    assert detect_ruled(make_text_image(), []) == []


# --------------------------------------------------------------------------- rendering


def _page_with_table() -> Page:
    title = make_block(["Inventory"], 60, 20, kind=BlockKind.TITLE)
    blocks = [title, *legacy_column_blocks(y0=100), make_block(["Footer note"], 60, 500)]
    tables = detect_borderless(blocks)
    return Page(index=0, width=1000, height=600, blocks=blocks, tables=tables)


def test_layout_items_place_table_once_between_text():
    items = layout_items(_page_with_table())
    kinds = ["T" if isinstance(i, Table) else i.text for i in items]
    assert kinds == ["Inventory", "T", "Footer note"]


def test_to_markdown_layout_renders_gfm_table():
    md = to_markdown_layout(_page_with_table())
    assert md.startswith("## Inventory")
    assert "| Nom | Stock | Category |\n| --- | --- | --- |\n| Med 1 | 12 | Analgésiques |" in md
    assert md.count("Med 1") == 1
    assert md.rstrip().endswith("Footer note")


def test_to_text_layout_aligns_columns():
    txt = to_text_layout(_page_with_table())
    lines = txt.splitlines()
    row = next(ln for ln in lines if ln.startswith("Med 1"))
    head = next(ln for ln in lines if ln.startswith("Nom"))
    assert row.index("12") == head.index("Stock")


def test_table_to_markdown_escapes_and_synthesizes_header():
    t = Table(2, 2, [TableCell(0, 0, "a|b"), TableCell(0, 1, "x\ny"), TableCell(1, 0, "1"),
                     TableCell(1, 1, "2")])  # fmt: skip
    md = table_to_markdown(t)
    assert md.splitlines()[0] == "| Column 1 | Column 2 |"
    assert "a\\|b" in md and "x<br>y" in md
    assert table_to_text(t).splitlines()[1].startswith("1")
