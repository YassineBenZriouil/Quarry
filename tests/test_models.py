from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from quarry.core import settings as settings_mod
from quarry.core.engines import registry
from quarry.core.engines.base import (
    EngineNotFoundError,
    EngineUnavailableError,
    OcrEngine,
    OcrOptions,
    PageLayout,
)
from quarry.core.models import (
    BBox,
    Block,
    BlockKind,
    Document,
    DocumentKind,
    Entity,
    EntityKind,
    ExtractionResult,
    Line,
    Page,
    PageImage,
    Table,
    TableCell,
    Word,
)
from quarry.core.pipeline_types import (
    CancelToken,
    EnhanceOptions,
    EnhancePreset,
    ExportFormat,
    ExportTarget,
    JobCancelled,
    JobSpec,
    JobStatus,
    PdfMode,
)


def _sample_result() -> ExtractionResult:
    w1 = Word("Hello", BBox(10, 10, 60, 30), 0.9)
    w2 = Word("world", BBox(70, 10, 130, 30), 0.7, handwritten=True)
    line = Line.from_words([w1, w2])
    block = Block.from_lines([line, Line("second line", BBox(10, 40, 120, 60))], BlockKind.TITLE)
    table = Table(
        n_rows=2,
        n_cols=2,
        cells=[
            TableCell(0, 0, "Name", BBox(0, 0, 50, 20), is_header=True),
            TableCell(0, 1, "Qty", is_header=True),
            TableCell(1, 0, "Med 1"),
            TableCell(1, 1, "12", confidence=0.88),
        ],
        bbox=BBox(0, 0, 100, 40),
        detector="lines",
    )
    p0 = Page(
        0,
        800,
        600,
        blocks=[block],
        tables=[table],
        languages=["eng"],
        engine="tesseract",
        elapsed_ms=12.5,
        rotation=90,
        warnings=["low contrast"],
    )
    p1 = Page(1, 800, 600, blocks=[Block("from pdf")], engine="text-layer", text_layer_used=True)
    doc = Document("C:/scans/reçu.pdf", DocumentKind.PDF, [p0, p1], {"producer": "x"}, "ab" * 32)
    ent = [
        Entity(EntityKind.EMAIL, "a@b.co", "a@b.co", 0, BBox(1, 2, 3, 4)),
        Entity(EntityKind.KEY_VALUE, "123", key="Invoice No", page=1, confidence=0.5),
    ]
    return ExtractionResult(doc, ent, ["page 2: empty"], elapsed_ms=99.0)


def test_line_and_block_derivation():
    r = _sample_result()
    block = r.document.pages[0].blocks[0]
    line = block.lines[0]
    assert line.text == "Hello world"
    assert line.bbox == BBox(10, 10, 130, 30)
    assert line.confidence == pytest.approx(0.8)
    assert not line.handwritten
    assert block.text == "Hello world\nsecond line"
    assert block.bbox == BBox(10, 10, 130, 60)
    assert block.confidence == pytest.approx(0.8)  # line 2 has no confidence
    assert len(block.words) == 2


def test_text_properties():
    r = _sample_result()
    assert r.document.pages[0].text == "Hello world\nsecond line"
    assert r.document.text == "Hello world\nsecond line\n\n\ffrom pdf"
    assert r.text == r.document.text
    assert r.document.name == "reçu.pdf"
    assert r.document.page_count == 2


def test_table_grid():
    t = _sample_result().document.pages[0].tables[0]
    assert t.grid() == [["Name", "Qty"], ["Med 1", "12"]]
    assert t.header_rows == [0]
    assert t.cell(1, 1).text == "12"
    assert t.cell(5, 5) is None


def test_result_json_round_trip():
    r = _sample_result()
    d = r.to_dict()
    text = json.dumps(d, ensure_ascii=False)  # must be JSON-safe
    back = ExtractionResult.from_dict(json.loads(text))
    assert back == r
    assert back.document.created_at.tzinfo is not None
    assert d["schema_version"] == 1


def test_document_round_trip_and_tolerance():
    doc = _sample_result().document
    assert Document.from_dict(doc.to_dict()) == doc
    d = doc.to_dict()
    d["pages"][0]["blocks"][0]["kind"] = "from-the-future"
    d["unknown_top_level"] = 1
    back = Document.from_dict(d)
    assert back.pages[0].blocks[0].kind is BlockKind.TEXT


def test_bbox_helpers():
    a, b = BBox(0, 0, 10, 10), BBox(5, 5, 15, 15)
    assert a.union(b) == BBox(0, 0, 15, 15)
    assert a.intersection(b) == BBox(5, 5, 10, 10)
    assert a.iou(b) == pytest.approx(25 / 175)
    assert a.intersection(BBox(20, 20, 30, 30)) is None
    assert BBox.from_points([[1, 2], [5, 1], [6, 8], [0, 7]]) == BBox(0, 1, 6, 8)
    assert BBox.from_xywh(1, 2, 3, 4) == BBox(1, 2, 4, 6)
    assert a.scaled(2).to_list() == [0, 0, 20, 20]
    assert BBox.union_all([None]) is None


def test_page_image():
    pi = PageImage(0, np.zeros((20, 30, 3), np.uint8), 300, "x.png", DocumentKind.IMAGE)
    assert (pi.width, pi.height) == (30, 20)


# --------------------------------------------------------------------------- pipeline types


def test_enhance_options():
    e = EnhanceOptions(EnhancePreset.NONE, deskew=True)
    assert e.effective("deskew") is True
    assert e.effective("binarize") is False
    assert EnhanceOptions.from_dict(e.to_dict()) == e
    assert EnhanceOptions.from_dict({"preset": "bogus"}).preset is EnhancePreset.AUTO
    with pytest.raises(KeyError):
        e.effective("nope")


def test_jobspec_round_trip(tmp_path: Path):
    spec = JobSpec(
        inputs=[tmp_path / "a.png", tmp_path / "dir"],
        engine="rapidocr",
        ocr=OcrOptions(["eng", "fra"], PageLayout.SPARSE, handwriting=True, min_confidence=0.3),
        enhance=EnhanceOptions(EnhancePreset.RECEIPT, upscale=False),
        pdf_mode=PdfMode.OCR,
        exports=[ExportTarget(ExportFormat.SEARCHABLE_PDF, tmp_path / "out")],
    )
    back = JobSpec.from_dict(json.loads(json.dumps(spec.to_dict())))
    assert back == spec
    assert ExportFormat.SEARCHABLE_PDF.extension == ".pdf"
    assert ExportFormat.XLSX.extension == ".xlsx"


def test_cancel_token_and_status():
    tok = CancelToken()
    tok.raise_if_cancelled()
    tok.cancel()
    assert tok.cancelled
    with pytest.raises(JobCancelled):
        tok.raise_if_cancelled()
    assert JobStatus.DONE.is_final and not JobStatus.RUNNING.is_final


# --------------------------------------------------------------------------- registry


class _FakeEngine(OcrEngine):
    name = "fake"
    display_name = "Fake"

    def __init__(self, available: bool = True):
        self._available = available

    def is_available(self) -> bool:
        return self._available

    def available_languages(self) -> list[str]:
        return ["eng"]

    def recognize(self, image, options):
        return [Block("fake")]


@pytest.fixture
def clean_registry(monkeypatch):
    monkeypatch.setattr(registry, "_LAZY", {})
    monkeypatch.setattr(registry, "_instances", {})
    monkeypatch.setattr(registry, "_load_errors", {})
    return registry


def test_registry_auto_and_errors(clean_registry):
    reg = clean_registry
    with pytest.raises(EngineUnavailableError):
        reg.resolve()
    reg.register("rapidocr", _FakeEngine())
    reg.register("tesseract", _FakeEngine(available=False))
    reg.register_lazy("broken", "quarry.does_not_exist:Nope")
    assert reg.resolve() is reg.get("rapidocr")  # tesseract preferred but unavailable
    assert reg.list_available() == ["rapidocr"]
    infos = {i.name: i for i in reg.list_engines()}
    assert infos["broken"].available is False and "ModuleNotFoundError" in infos["broken"].reason
    with pytest.raises(EngineUnavailableError):
        reg.resolve("tesseract")
    with pytest.raises(EngineNotFoundError):
        reg.resolve("nope")
    reg.register("tesseract", _FakeEngine())
    assert reg.resolve() is reg.get("tesseract")


def test_registry_handwriting_preference(clean_registry):
    reg = clean_registry
    reg.register("tesseract", _FakeEngine())
    reg.register("trocr", _FakeEngine())
    assert reg.resolve(handwriting=True) is reg.get("trocr")
    assert reg.resolve() is reg.get("tesseract")  # trocr never chosen without the hint


def test_builtin_engine_names_registered():
    assert {"tesseract", "rapidocr", "trocr"} <= set(registry.names())


# --------------------------------------------------------------------------- settings


def test_settings_defaults_and_dirs(quarry_home: Path):
    assert settings_mod.load() == settings_mod.Settings()
    assert settings_mod.settings_path().is_relative_to(quarry_home)
    assert settings_mod.library_db_path().parent.is_dir()
    assert settings_mod.models_dir().is_dir()


def test_settings_round_trip_and_unknown_keys(quarry_home: Path):
    s = settings_mod.Settings(
        engine="rapidocr",
        languages=["eng", "deu"],
        dpi=400,
        tesseract_cmd="C:/Tess/tesseract.exe",
        min_confidence=0.25,
    )
    s.add_recent("a.png")
    s.add_recent("b.png")
    s.add_recent("a.png")
    assert s.recent_files == ["a.png", "b.png"]
    path = settings_mod.save(s)
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["future_option"] = {"x": 1}
    raw["dpi"] = "not-an-int"  # wrong type -> default
    raw["min_confidence"] = 1  # int accepted for float
    path.write_text(json.dumps(raw), encoding="utf-8")
    loaded = settings_mod.load()
    assert loaded.engine == "rapidocr" and loaded.languages == ["eng", "deu"]
    assert loaded.dpi == 300
    assert loaded.min_confidence == 1.0
    assert loaded.extra == {"future_option": {"x": 1}}
    settings_mod.save(loaded)
    assert json.loads(path.read_text(encoding="utf-8"))["future_option"] == {"x": 1}


def test_settings_corrupt_file(quarry_home: Path):
    p = settings_mod.settings_path()
    p.write_text("{not json", encoding="utf-8")
    assert settings_mod.load() == settings_mod.Settings()
    assert p.with_name(p.name + ".bak").exists()


# --------------------------------------------------------------------------- fixtures sanity


def test_fixtures_generate(
    clean_text_image,
    skewed_text_image,
    grid_table_image,
    sample_pdf,
    unicode_path_image,
    rotated_90_image,
):
    import cv2
    import pymupdf

    for p in (
        clean_text_image,
        skewed_text_image,
        grid_table_image,
        unicode_path_image,
        rotated_90_image,
    ):
        img = cv2.imdecode(np.fromfile(str(p), np.uint8), cv2.IMREAD_COLOR)
        assert img is not None and img.ndim == 3
    with pymupdf.open(str(sample_pdf)) as doc:
        assert doc.page_count == 3
        assert "text layer" in doc[0].get_text()
        assert doc[2].get_text().strip() == ""
        assert doc[2].get_images()
