"""Field-template results: core write_template_rows + ``quarry extract --template``."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import pytest

from pipeline_fakes import install_fakes, uninstall_engine, write_fake
from quarry import cli
from quarry.core.export import template_columns, write_template_rows

ROWS = [
    {"source": "/in/a.png", "name": "a.png", "Total": "1234.56", "Email": "a@b.fr",
     "_missing": []},
    {"source": "/in/été.png", "name": "été.png", "Total": None, "Email": "x@y.com",
     "_missing": ["Total"]},
]  # fmt: skip


def test_columns_order() -> None:
    assert template_columns(ROWS) == ["source", "name", "Total", "Email", "_missing"]
    assert template_columns([], ["B", "A"]) == ["source", "name", "B", "A", "_missing"]


def test_csv(tmp_path: Path) -> None:
    out = write_template_rows(ROWS, tmp_path / "f.csv")
    with open(out, encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows[0] == ["source", "name", "Total", "Email", "_missing"]
    assert rows[1][2] == "1234.56" and rows[2][1] == "été.png"
    assert rows[2][2] == "" and rows[2][4] == "Total"


def test_directory_target_and_bad_format(tmp_path: Path) -> None:
    out = write_template_rows(ROWS, tmp_path, "json", template_name="Invoices")
    assert out == tmp_path / "fields.json"
    d = json.loads(out.read_text(encoding="utf-8"))
    assert d["template"] == "Invoices" and d["rows"][1]["_missing"] == ["Total"]
    with pytest.raises(ValueError):
        write_template_rows(ROWS, tmp_path / "f.txt")


def test_xlsx_numbers_typed(tmp_path: Path) -> None:
    import openpyxl

    out = write_template_rows(ROWS, tmp_path / "f.xlsx", template_name="Supplier: invoices")
    ws = openpyxl.load_workbook(out).active
    assert ws.title == "Supplier  invoices"
    assert [c.value for c in ws[1]] == ["source", "name", "Total", "Email", "_missing"]
    assert ws["C2"].value == pytest.approx(1234.56) and ws["D3"].value == "x@y.com"


# --------------------------------------------------------------------------- CLI


@pytest.fixture
def fakes(monkeypatch: pytest.MonkeyPatch, quarry_home: Path):
    """Fake ingest/OCR, but the real extract + export stages."""
    import quarry.core.export as real_export
    import quarry.core.extract as real_extract

    f = install_fakes(monkeypatch)
    monkeypatch.setitem(sys.modules, "quarry.core.extract", real_extract)
    monkeypatch.setitem(sys.modules, "quarry.core.export", real_export)
    yield f
    uninstall_engine()


def _template(tmp_path: Path) -> Path:
    t = tmp_path / "fields.json"
    t.write_text(
        json.dumps(
            {
                "name": "Contacts",
                "fields": [
                    {"name": "Email", "regex": r"(\S+@\S+)", "type": "email"},
                    {"name": "Order", "regex": r"Order\s*#\s*(\d+)", "required": True},
                ],
            }
        ),
        encoding="utf-8",
    )
    return t


def test_cli_extract_with_template(fakes, tmp_path: Path, capsys) -> None:
    d = tmp_path / "in"
    write_fake(d / "a.png", "pages=1 a")
    write_fake(d / "b.png", "pages=2 b")
    out = tmp_path / "out"
    code = cli.main(
        ["extract", str(d), "--template", str(_template(tmp_path)), "-o", str(out),
         "--no-library", "-q"]
    )  # fmt: skip
    assert code == 0
    assert not (out / "extracted_text.txt").exists()  # only the fields file without -f
    with open(out / "fields.csv", encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["name"] for r in rows] == ["a.png", "b.png"]
    assert rows[0]["Email"] == "world@example.com" and rows[0]["_missing"] == "Order"

    xlsx = tmp_path / "f.xlsx"
    code = cli.main(
        ["extract", str(d), "--template", str(_template(tmp_path)), "--fields-out", str(xlsx),
         "-f", "txt", "-o", str(out), "--no-library", "--json-progress"]
    )  # fmt: skip
    assert code == 0 and xlsx.is_file() and (out / "a.txt").is_file()
    summary = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert summary["fields"][1]["Email"] == "world@example.com"
    assert str(xlsx) in summary["exported"]


def test_cli_bad_template_is_usage_error(fakes, tmp_path: Path, capsys) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text('{"fields": []}', encoding="utf-8")
    d = tmp_path / "in"
    write_fake(d / "a.png", "pages=1")
    assert cli.main(["extract", str(d), "--template", str(bad)]) == 2
    assert "invalid template" in capsys.readouterr().err
    assert cli.main(["extract", str(d), "--template", str(tmp_path / "nope.json")]) == 2
