"""User corrections (Document.metadata["corrections"]) win in text exports and the library."""

from __future__ import annotations

import csv
import json

import pytest

from data_fixtures import make_block
from quarry.core.corrections import (
    corrected_blocks,
    corrections,
    document_text,
    is_corrected,
    page_text,
)
from quarry.core.export import write
from quarry.core.library import Library
from quarry.core.models import Document, DocumentKind, ExtractionResult, Page
from quarry.core.pipeline_types import ExportFormat

FIXED = "Corrected first line\nsecond line\n\nNew paragraph"


def make_result(corrected: bool = True) -> ExtractionResult:
    p0 = Page(0, 800, 400, blocks=[make_block(["Qarry rcads 1234", "lnies"], 40, 40)],
              engine="tesseract")  # fmt: skip
    p1 = Page(1, 800, 400, blocks=[make_block(["Untouched page"], 40, 40)], engine="tesseract")
    doc = Document("scan.png", DocumentKind.IMAGE, pages=[p0, p1], sha256="ab" * 32)
    if corrected:
        doc.metadata["corrections"] = {"0": FIXED}
    return ExtractionResult(doc)


def test_helpers() -> None:
    r = make_result()
    doc = r.document
    assert corrections(doc) == {0: FIXED}
    assert is_corrected(doc, 0) and not is_corrected(doc, doc.pages[1])
    assert page_text(doc, 0) == FIXED
    assert page_text(doc, doc.pages[1]) == "Untouched page"
    assert document_text(doc) == FIXED + "\n\n\f" + "Untouched page"
    assert document_text(make_result(False).document) == make_result(False).document.text
    doc.metadata["corrections"] = {"x": "bad", "1": 3}  # invalid entries are ignored
    assert corrections(doc) == {}
    assert corrected_blocks(FIXED) == [["Corrected first line", "second line"], ["New paragraph"]]


@pytest.mark.parametrize("preset", ["plain", "layout", "classic"])
def test_txt_uses_corrections(tmp_path, preset) -> None:
    out = write(make_result(), ExportFormat.TXT, tmp_path / "o.txt", {"preset": preset})[0]
    text = out.read_text(encoding="utf-8")
    assert "Corrected first line" in text and "Qarry" not in text
    assert "Untouched page" in text


def test_md_uses_corrections(tmp_path) -> None:
    for layout in (True, False):
        out = write(make_result(), "md", tmp_path / f"o{layout}.md", {"layout": layout})[0]
        text = out.read_text(encoding="utf-8")
        assert "Corrected first line" in text and "Qarry" not in text


def test_json_has_both(tmp_path) -> None:
    out = write(make_result(), "json", tmp_path / "o.json")[0]
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["corrected"] is True
    assert d["text"].startswith("Corrected first line")
    pages = d["document"]["pages"]
    assert pages[0]["corrected_text"] == FIXED and "corrected_text" not in pages[1]
    assert "Qarry" in pages[0]["blocks"][0]["text"]  # recognized structure kept
    back = ExtractionResult.from_dict(d)
    assert back.document.metadata["corrections"] == {"0": FIXED}


def test_csv_text_and_xlsx_text_sheet(tmp_path) -> None:
    out = write(make_result(), "csv", tmp_path / "o.csv", {"content": "text"})[0]
    with open(out, encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    texts = [r[4] for r in rows[1:]]
    assert texts == ["Corrected first line", "second line", "New paragraph", "Untouched page"]
    assert rows[3][2] == "2"  # second paragraph = block 2

    import openpyxl

    x = write(make_result(), "xlsx", tmp_path / "o.xlsx")[0]
    wb = openpyxl.load_workbook(x)
    vals = [c.value for c in wb["Text"]["E"]][1:]
    assert vals[0] == "Corrected first line" and "Qarry rcads 1234" not in vals


def test_docx_uses_corrections(tmp_path) -> None:
    import docx

    out = write(make_result(), "docx", tmp_path / "o.docx")[0]
    body = "\n".join(p.text for p in docx.Document(str(out)).paragraphs)
    assert "Corrected first line" in body and "New paragraph" in body
    assert "Qarry" not in body and "Untouched page" in body


def test_library_reindexes_corrections(quarry_home) -> None:
    r = make_result(corrected=False)
    with Library() as lib:
        doc_id = lib.add(r)
        assert lib.search("Qarry") and not lib.search("Corrected")
        r.document.metadata["corrections"] = {"0": FIXED}
        assert lib.add(r) == doc_id  # save from the viewer replaces in place
        hits = lib.search("Corrected")
        assert hits and hits[0].doc_id == doc_id and hits[0].page == 0
        assert not lib.search("Qarry")
        back = lib.get(doc_id)
        assert back is not None and document_text(back.document).startswith("Corrected")
        assert "Qarry" in back.document.pages[0].text  # geometry/text kept underneath
