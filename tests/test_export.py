"""Export: every format, naming/overwrite policies, merge, legacy byte-exact TXT."""

from __future__ import annotations

import csv
import json
import xml.etree.ElementTree as ET
from pathlib import Path

import cv2
import pytest

from conftest import make_text_image
from data_fixtures import legacy_column_blocks, make_block, make_line
from quarry.core.export import (
    COMMON_OPTIONS,
    FORMATS,
    available_formats,
    classic_text,
    default_options,
    write,
    write_many,
)
from quarry.core.layout import detect_borderless
from quarry.core.models import (
    BBox,
    Block,
    BlockKind,
    Document,
    DocumentKind,
    Entity,
    EntityKind,
    ExtractionResult,
    Page,
    Table,
    TableCell,
)
from quarry.core.pipeline_types import ExportFormat, ExportTarget


def make_result(name: str = "facture été.png", *, source: str | None = None) -> ExtractionResult:
    """Two pages: page 0 has a title, a borderless table and a footer; page 1 is text."""
    title = make_block(["Inventaire général"], 60, 20, kind=BlockKind.TITLE)
    table_blocks = legacy_column_blocks(y0=100)
    footer = make_block(["Total: 1 234,56 €"], 60, 480)
    p0_blocks = [title, *table_blocks, footer]
    p0 = Page(0, 1000, 600, blocks=p0_blocks, tables=detect_borderless(p0_blocks),
              engine="tesseract", languages=["fra"])  # fmt: skip
    p1 = Page(1, 1000, 600, blocks=[make_block(["Deuxième page", "ligne 2"], 60, 40)],
              engine="tesseract")  # fmt: skip
    doc = Document(source or name, DocumentKind.IMAGE, pages=[p0, p1])
    ents = [
        Entity(EntityKind.AMOUNT, "1 234,56 €", "1234.56 EUR", page=0,
               bbox=BBox(130, 480, 300, 504), confidence=0.8),
        Entity(EntityKind.EMAIL, "é@exemple.fr", "é@exemple.fr", page=1),
    ]  # fmt: skip
    return ExtractionResult(doc, entities=ents)


# --------------------------------------------------------------------------- registry


def test_available_formats_cover_all_with_valid_defaults():
    infos = available_formats()
    assert [i.format for i in infos] == list(FORMATS) == list(ExportFormat)
    for info in infos:
        assert info.display_name and info.description and info.extension == info.format.extension
        d = info.to_dict()
        json.dumps(d)  # JSON-safe for the UI
        for o in info.options:
            assert o.type in ("bool", "choice", "int", "str")
            if o.type == "choice":
                assert o.default in o.choices
    keys = {o.key for o in COMMON_OPTIONS}
    assert {"merge", "name_template", "merged_name", "overwrite"} <= keys
    assert default_options("csv")["bom"] is False


# --------------------------------------------------------------------------- txt


LEGACY_TEXT = "Nom\nMed 1\nMed 2\n\nStock\n\n12\n\n32\n"


def test_classic_txt_is_byte_exact(tmp_path):
    a = ExtractionResult(
        Document(
            "Screenshot 2025-02-11 171353.png",
            DocumentKind.IMAGE,
            pages=[Page(0, 10, 10, blocks=[Block(LEGACY_TEXT)])],
        )
    )
    b = ExtractionResult(Document("dir/second é.jpg", DocumentKind.IMAGE,
                                  pages=[Page(0, 10, 10, blocks=[Block("x")])]))  # fmt: skip
    expected = (
        "--- Screenshot 2025-02-11 171353.png ---\n" + LEGACY_TEXT + "\n\n"
        "--- second é.jpg ---\nx\n\n\n"  # Tesseract's trailing newline, then "\n\n"
    ).encode()
    paths = write_many([a, b], ExportTarget(ExportFormat.TXT, tmp_path, {"preset": "classic"}))
    assert paths == [tmp_path / "extracted_text.txt"]
    assert paths[0].read_bytes() == expected
    assert classic_text([a, b]).encode() == expected


def test_classic_matches_the_legacy_sample_file(tmp_path):
    sample = Path(__file__).resolve().parents[1] / "legacy" / "extracted_text.sample.txt"
    if not sample.is_file():
        pytest.skip("legacy sample not present")
    assert b"\r" not in sample.read_bytes(), "sample checked out with CRLF (see .gitattributes)"
    raw = sample.read_bytes().decode("utf-8")
    header, rest = raw.split("\n", 1)
    name = header.removeprefix("--- ").removesuffix(" ---")
    text = rest.removesuffix("\n\n")  # what image_to_string returned (ends with "\n")
    assert text.endswith("\n")
    blocks = [Block(t) for t in text.rstrip("\n").split("\n\n")]
    r = ExtractionResult(Document(name, DocumentKind.IMAGE, pages=[Page(0, 10, 10, blocks=blocks)]))
    assert classic_text([r]).encode("utf-8") == sample.read_bytes()


def test_plain_txt_page_separators(tmp_path):
    r = make_result()
    (p,) = write(r, "txt", tmp_path / "out.txt")
    text = p.read_text(encoding="utf-8")
    assert text == r.document.text + "\n" and "\f" in text
    (p2,) = write(r, "txt", tmp_path / "m.txt", {"page_separator": "marker"})
    assert "\n\n--- Page 2 ---\n\n" in p2.read_text(encoding="utf-8")
    (p3,) = write(r, "txt", tmp_path / "l.txt", {"preset": "layout"})
    t3 = p3.read_text(encoding="utf-8")
    assert any(ln.startswith("Med 1") and "12" in ln and "Analgésiques" in ln
               for ln in t3.splitlines())  # fmt: skip


# --------------------------------------------------------------------------- md / json / hocr


def test_markdown(tmp_path):
    (p,) = write(make_result(), ExportFormat.MD, tmp_path)
    assert p.name == "facture été.md"
    md = p.read_text(encoding="utf-8")
    assert md.startswith("# facture été.png\n")
    assert "## Page 1" in md and "## Page 2" in md
    assert "| Nom | Stock | Category |" in md and "| Med 7 | 21 | Analgésiques |" in md
    assert "## Entities" in md and "1234.56 EUR" in md


def test_json_round_trip_unicode(tmp_path):
    r = make_result()
    (p,) = write(r, "json", tmp_path / "r.json")
    raw = p.read_text(encoding="utf-8")
    assert "Inventaire général" in raw  # ensure_ascii=False
    assert raw.startswith("{\n  ")
    assert ExtractionResult.from_dict(json.loads(raw)) == r
    (m,) = write(
        [r, make_result("b.png")],
        "json",
        tmp_path / "all.json",
        {"merge": True, "include_words": False},
    )
    data = json.loads(m.read_text(encoding="utf-8"))
    assert len(data["results"]) == 2
    assert data["results"][0]["document"]["pages"][0]["blocks"][0]["lines"][0]["words"] == []


def test_hocr_is_well_formed(tmp_path):
    (p,) = write(make_result(), "hocr", tmp_path)
    assert p.suffix == ".hocr"
    root = ET.parse(p).getroot()
    ns = {"x": "http://www.w3.org/1999/xhtml"}
    pages = root.findall(".//x:div[@class='ocr_page']", ns)
    words = root.findall(".//x:span[@class='ocrx_word']", ns)
    assert len(pages) == 2
    assert "bbox 0 0 1000 600" in pages[0].get("title")
    assert any(w.text == "Analgésiques" for w in words)
    assert all("bbox" in w.get("title") for w in words)
    assert "x_wconf 95" in words[0].get("title")


# --------------------------------------------------------------------------- csv


def _read_csv(path: Path, encoding: str = "utf-8", delimiter: str = ",") -> list[list[str]]:
    with open(path, encoding=encoding, newline="") as fh:
        return list(csv.reader(fh, delimiter=delimiter))


def test_csv_single_table_round_trips_unicode(tmp_path):
    (p,) = write(make_result(), "csv", tmp_path / "t.csv")
    rows = _read_csv(p)
    assert rows[0] == ["Nom", "Stock", "Category"]
    assert rows[1] == ["Med 1", "12", "Analgésiques"]
    assert p.read_bytes()[:3] != b"\xef\xbb\xbf"


def test_csv_bom_semicolon_and_entities(tmp_path):
    paths = write(make_result(), "csv", tmp_path / "x.csv",
                  {"content": "all", "bom": True, "delimiter": "semicolon"})  # fmt: skip
    assert [p.name for p in paths] == ["x.csv", "x_entities.csv"]
    assert paths[0].read_bytes().startswith(b"\xef\xbb\xbf")
    ents = _read_csv(paths[1], encoding="utf-8-sig", delimiter=";")
    assert ents[0][:6] == ["source", "page", "kind", "key", "value", "normalized"]
    assert ents[2][4] == "é@exemple.fr" and ents[2][1] == "2"


def test_csv_multiple_tables_separate_and_combined(tmp_path):
    r = make_result()
    extra = Table(1, 2, [TableCell(0, 0, "a"), TableCell(0, 1, "b")], detector="lines")
    r.document.pages[1].tables.append(extra)
    sep = write(r, "csv", tmp_path / "s.csv")
    assert [p.name for p in sep] == ["s_p1_t1.csv", "s_p2_t2.csv"]
    (comb,) = write(r, "csv", tmp_path / "c.csv", {"tables_mode": "combined"})
    rows = _read_csv(comb)
    assert rows[0] == ["source", "page", "table", "row", "col_1", "col_2", "col_3"]
    assert rows[-1][:6] == ["facture été.png", "2", "2", "1", "a", "b"]


def test_csv_without_tables_falls_back_to_entities(tmp_path):
    r = make_result()
    for p in r.document.pages:
        p.tables.clear()
    (p,) = write(r, "csv", tmp_path / "e.csv")
    assert _read_csv(p)[0][0] == "source"
    (t,) = write(r, "csv", tmp_path / "lines.csv", {"content": "text"})
    assert _read_csv(t)[1][4] == "Inventaire général"


# --------------------------------------------------------------------------- xlsx / docx


def test_xlsx_typed_numbers_and_styling(tmp_path):
    from openpyxl import load_workbook

    r = make_result()
    span = Table(
        2,
        2,
        [
            TableCell(0, 0, "Wide", row_span=1, col_span=2, is_header=True),
            TableCell(1, 0, "3,50"),
            TableCell(1, 1, "42%"),
        ],
        detector="lines",
    )
    r.document.pages[1].tables.append(span)  # fmt: skip
    (p,) = write(r, "xlsx", tmp_path / "book.xlsx")
    wb = load_workbook(p)
    assert wb.sheetnames == ["Summary", "Table 1 (p1)", "Table 2 (p2)", "Entities", "Text"]
    t1 = wb["Table 1 (p1)"]
    assert t1["A1"].value == "Nom" and t1["A1"].font.bold
    assert t1["B2"].value == 12 and isinstance(t1["B2"].value, int)
    assert t1["C2"].value == "Analgésiques"
    assert t1.freeze_panes == "A2"
    assert t1.column_dimensions["C"].width >= len("Antibiotiques")
    t2 = wb["Table 2 (p2)"]
    assert t2["A2"].value == pytest.approx(3.5) and t2["A2"].number_format == "0.00"
    assert t2["B2"].value == pytest.approx(0.42) and t2["B2"].number_format == "0%"
    assert "A1:B1" in {str(m) for m in t2.merged_cells.ranges}
    summary = wb["Summary"]
    assert summary["A2"].value == "facture été.png" and summary["C2"].value == 2
    assert wb["Entities"]["E2"].value == "1 234,56 €"
    (p2,) = write(r, "xlsx", tmp_path / "text.xlsx", {"numbers_as_numbers": False})
    assert load_workbook(p2)["Table 1 (p1)"]["B2"].value == "12"


def test_docx_has_headings_paragraphs_and_tables(tmp_path):
    import docx

    r = make_result()
    r.document.pages[0].blocks.append(Block("bad \x0c char"))  # control chars are stripped
    (p,) = write(r, "docx", tmp_path)
    d = docx.Document(str(p))
    headings = [para.text for para in d.paragraphs if para.style.name.startswith("Heading")]
    assert headings[:3] == ["facture été.png", "Page 1", "Inventaire général"]
    assert "Entities" in headings
    assert len(d.tables) == 2  # the detected table + the entities table
    t = d.tables[0]
    assert t.cell(0, 0).text == "Nom" and t.cell(7, 2).text == "Analgésiques"
    assert t.cell(0, 0).paragraphs[0].runs[0].bold
    body = "\n".join(para.text for para in d.paragraphs)
    assert "Total: 1 234,56 €" in body and "bad  char" in body and "\x0c" not in body


# --------------------------------------------------------------------------- searchable pdf


def _image_result(tmp_path: Path) -> tuple[ExtractionResult, BBox]:
    img = make_text_image("Quarry searchable")
    path = tmp_path / "scan é.png"
    ok, buf = cv2.imencode(".png", img)
    assert ok
    buf.tofile(str(path))
    h, w = img.shape[:2]
    line = make_line("Quarry searchable", 40, 40, char_w=24, h=40)
    page = Page(0, w, h, dpi=150, blocks=[Block.from_lines([line])])
    doc = Document(str(path), DocumentKind.IMAGE, pages=[page])
    return ExtractionResult(doc), line.words[0].bbox


def test_searchable_pdf_from_image(tmp_path):
    import pymupdf

    r, first_box = _image_result(tmp_path)
    (p,) = write(r, "searchable-pdf", tmp_path / "out")
    assert p.name == "scan é.pdf"
    with pymupdf.open(str(p)) as pdf:
        assert pdf.page_count == 1
        page = pdf[0]
        img_w = r.document.pages[0].width
        assert page.rect.width == pytest.approx(img_w * 72 / 150, rel=1e-3)
        assert len(page.get_images()) == 1
        words = page.get_text("words")
        assert [w[4] for w in words] == ["Quarry", "searchable"]
        scale = 72 / 150
        x0, y0, x1, y1 = words[0][:4]
        assert abs(x0 - first_box.x0 * scale) < 3
        assert abs(x1 - first_box.x1 * scale) < 4
        assert y0 < first_box.y1 * scale and y1 > first_box.y0 * scale


def test_searchable_pdf_from_pdf_keeps_text_layer_and_adds_ocr(tmp_path, sample_pdf):
    import pymupdf

    pages = []
    for i in range(3):
        blocks = []
        if i == 2:  # image-only page: OCR result in pixels at 300 dpi
            blocks = [Block.from_lines([make_line("ocrword", 300, 300, char_w=40, h=60)])]
        pages.append(Page(i, 2480, 3508, dpi=300, blocks=blocks, text_layer_used=i < 2))
    r = ExtractionResult(Document(str(sample_pdf), DocumentKind.PDF, pages=pages))
    (p,) = write(r, "searchable-pdf", tmp_path / "s.pdf")
    with pymupdf.open(str(p)) as pdf:
        assert pdf.page_count == 3
        assert "Page one has a text layer" in pdf[0].get_text()
        assert pdf[0].get_text().count("Page one") == 1  # not doubled
        w = pdf[2].get_text("words")
        assert [x[4] for x in w] == ["ocrword"]
        sx = pdf[2].rect.width / 2480
        assert abs(w[0][0] - 300 * sx) < 3


def test_searchable_pdf_missing_image_still_has_text(tmp_path):
    import pymupdf

    r, _ = _image_result(tmp_path)
    r.document.source_path = str(tmp_path / "gone.png")
    (p,) = write(r, "searchable-pdf", tmp_path / "g.pdf")
    with pymupdf.open(str(p)) as pdf:
        assert "Quarry" in pdf[0].get_text()


def test_searchable_pdf_merged(tmp_path):
    import pymupdf

    r1, _ = _image_result(tmp_path)
    r2 = make_result()  # no raster -> text-only pages
    (p,) = write([r1, r2], "searchable-pdf", tmp_path / "all.pdf", {"merge": True})
    with pymupdf.open(str(p)) as pdf:
        assert pdf.page_count == 3


# --------------------------------------------------------------------------- batch options


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        ("a:b.png", "01-a_b-md.md"),
        ("C:\\scans\\in\\x.png", "01-x-md.md"),  # Windows path, parsed on any OS
        ("/home/me/y.tar.png", "01-y.tar-md.md"),
        ("dir\\a:b?.png", "01-a_b_-md.md"),
        ("c:d\\e:f.png", "01-e_f-md.md"),
        (".hidden", "01-.hidden-md.md"),
    ],
)
def test_batch_naming_is_host_independent(tmp_path, source, expected):
    """``/``, ``\\`` and ``:`` behave the same on every OS (Windows CI regression)."""
    opts = {"name_template": "{index:02d}-{name}-{format}"}
    (p,) = write([make_result(source)], "md", tmp_path, opts, _force_dir=True)
    assert p.name == expected and p.parent == tmp_path


def test_batch_per_document_naming_template_and_sanitizing(tmp_path):
    rs = [make_result("a:b.png"), make_result("CON.png"), make_result("c.png")]
    paths = write(rs, "md", tmp_path, {"name_template": "{index:02d}-{name}-{format}"})
    assert [p.name for p in paths] == ["01-a_b-md.md", "02-CON-md.md", "03-c-md.md"]
    assert all(p.parent == tmp_path for p in paths)
    paths = write(rs[:1], "txt", tmp_path / "sub", {"name_template": "{date}_{name}"})
    assert paths[0].parent == tmp_path / "sub" and paths[0].name.endswith("_a_b.txt")


def test_batch_duplicate_names_are_deduplicated(tmp_path):
    paths = write([make_result("x.png"), make_result("x.jpg")], "txt", tmp_path)
    assert [p.name for p in paths] == ["x.txt", "x (2).txt"]


def test_overwrite_policies(tmp_path):
    target = tmp_path / "o.txt"
    target.write_text("old", encoding="utf-8")
    r = make_result()
    assert write(r, "txt", target, {"overwrite": "skip"}) == []
    assert target.read_text(encoding="utf-8") == "old"
    (renamed,) = write(r, "txt", target, {"overwrite": "rename"})
    assert renamed.name == "o (1).txt" and target.read_text(encoding="utf-8") == "old"
    (over,) = write(r, "txt", target)
    assert over == target and target.read_text(encoding="utf-8") != "old"
    assert not list(tmp_path.glob(".quarry-*"))  # no temp files left behind


def test_merge_into_directory_uses_merged_name(tmp_path):
    rs = [make_result("a.png"), make_result("b.png")]
    (p,) = write(rs, "md", tmp_path, {"merge": True, "merged_name": "batch-{name}"})
    assert p.name == "batch-a.md"
    md = p.read_text(encoding="utf-8")
    assert "# a.png" in md and "# b.png" in md


def test_write_many_follows_export_target(tmp_path):
    rs = [make_result("a.png"), make_result("b.png")]
    per_doc = write_many(rs, ExportTarget(ExportFormat.JSON, tmp_path / "dir.v1"))
    assert [p.name for p in per_doc] == ["a.json", "b.json"]
    assert all(p.parent == tmp_path / "dir.v1" for p in per_doc)
    (single,) = write_many(rs, ExportTarget(ExportFormat.XLSX, tmp_path / "one.xlsx",
                                            {"single_file": True}))  # fmt: skip
    assert single == tmp_path / "one.xlsx"
    from openpyxl import load_workbook

    names = load_workbook(single).sheetnames
    assert "a T1" in names and "b T1" in names


def test_write_accepts_string_format_and_empty_batch(tmp_path):
    assert write([], "txt", tmp_path) == []
    (p,) = write(make_result(), "searchable-pdf", tmp_path)
    assert p.suffix == ".pdf"
