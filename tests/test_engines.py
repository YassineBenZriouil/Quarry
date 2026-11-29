"""Tests for the OCR engines (tesseract, rapidocr, trocr) and language helpers."""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from conftest import CLEAN_TEXT, FONT, GRID_ROWS, make_grid_table, make_text_image
from quarry.core import platform
from quarry.core.engines import registry
from quarry.core.engines.base import EngineUnavailableError, OcrOptions, PageLayout
from quarry.core.engines.languages import (
    LANGUAGE_NAMES,
    LanguageNotInstalledError,
    display_name,
    install_instructions,
    join_languages,
    missing_languages,
    parse_languages,
)
from quarry.core.models import BBox, Line, Word

HAS_TESSERACT = platform.find_tesseract(use_settings=False) is not None
needs_tesseract = pytest.mark.skipif(not HAS_TESSERACT, reason="Tesseract not installed")


def _norm(s: str) -> str:
    return " ".join(s.split()).lower()


def _paragraph_page() -> np.ndarray:
    img = np.full((900, 1400, 3), 255, np.uint8)
    y = 80
    for para in (
        ["The quick brown fox jumps", "over the lazy dog today."],
        ["Second paragraph begins", "here with more words."],
    ):
        for line in para:
            cv2.putText(img, line, (60, y), FONT, 1.2, (0, 0, 0), 2, cv2.LINE_AA)
            y += 55
        y += 90
    return img


# --------------------------------------------------------------------------- languages


def test_language_names_cover_tessdata() -> None:
    assert len(LANGUAGE_NAMES) >= 120
    assert display_name("fra") == "French"
    assert display_name("chi_sim").startswith("Chinese")
    assert display_name("xyz") == "xyz"


def test_parse_and_join_languages() -> None:
    assert parse_languages("eng+fra") == ["eng", "fra"]
    assert parse_languages(["eng", "fra, deu", "eng"]) == ["eng", "fra", "deu"]
    assert parse_languages("eng; -rf /") == ["eng"]  # junk tokens dropped
    assert join_languages(["eng", "fra"]) == "eng+fra"
    assert join_languages([]) == "eng"


def test_missing_languages_with_fake_engine() -> None:
    class Fake:
        def available_languages(self) -> list[str]:
            return ["eng", "deu"]

    assert missing_languages(["eng", "fra", "deu"], Fake()) == ["fra"]  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("flag", "needle"), [("IS_WINDOWS", "installer"), ("IS_MAC", "brew"), ("IS_LINUX", "apt")]
)
def test_install_instructions_per_platform(
    monkeypatch: pytest.MonkeyPatch, flag: str, needle: str
) -> None:
    for f in ("IS_WINDOWS", "IS_MAC", "IS_LINUX"):
        monkeypatch.setattr(platform, f, f == flag)
    text = install_instructions(["fra"])
    assert needle in text
    assert "fra.traineddata" in text


# --------------------------------------------------------------------------- tesseract


@pytest.fixture
def tesseract(quarry_home: Path):
    from quarry.core.engines.tesseract import TesseractEngine

    eng = TesseractEngine()
    if not eng.is_available():
        pytest.skip(f"Tesseract unavailable: {eng.unavailable_reason()}")
    return eng


def test_parse_tsv_groups_and_normalizes() -> None:
    from quarry.core.engines.tesseract import parse_tsv

    header = "\t".join(
        [
            "level",
            "page_num",
            "block_num",
            "par_num",
            "line_num",
            "word_num",
            "left",
            "top",
            "width",
            "height",
            "conf",
            "text",
        ]
    )
    rows = [
        "1\t1\t0\t0\t0\t0\t0\t0\t500\t300\t-1\t",
        "5\t1\t1\t1\t1\t1\t10\t10\t50\t20\t96.5\tHello",
        "5\t1\t1\t1\t1\t2\t70\t10\t60\t20\t90\tworld",
        "5\t1\t1\t1\t2\t1\t10\t40\t40\t20\t10\tlow",
        "5\t1\t2\t1\t1\t1\t10\t200\t40\t20\t80\tNext",
        "5\t1\t2\t1\t1\t2\t60\t200\t40\t20\t-1\t ",
    ]
    blocks = parse_tsv("\n".join([header, *rows]), min_confidence=0.2)
    assert [b.text for b in blocks] == ["Hello world", "Next"]
    w = blocks[0].lines[0].words[0]
    assert w.bbox == BBox(10, 10, 60, 30)
    assert w.confidence == pytest.approx(0.965)
    assert all(0 <= x.confidence <= 1 for b in blocks for x in b.words)


def test_psm_mapping() -> None:
    from quarry.core.engines.tesseract import TesseractEngine

    assert TesseractEngine.psm_for(OcrOptions()) == 3
    assert TesseractEngine.psm_for(OcrOptions(layout=PageLayout.SINGLE_LINE)) == 7
    assert TesseractEngine.psm_for(OcrOptions(layout=PageLayout.SPARSE, psm=6)) == 6


def test_tesseract_unavailable_with_bad_path(monkeypatch: pytest.MonkeyPatch, quarry_home: Path):
    from quarry.core.engines import tesseract as tmod

    monkeypatch.setattr(tmod.platform, "find_tesseract", lambda *a, **k: None)
    eng = tmod.TesseractEngine()
    assert eng.is_available() is False
    assert "not found" in (eng.unavailable_reason() or "")
    assert eng.available_languages() == []
    with pytest.raises(EngineUnavailableError):
        eng.recognize(make_text_image(), OcrOptions())


def test_tesseract_passes_subprocess_kwargs(monkeypatch: pytest.MonkeyPatch, tesseract) -> None:
    from quarry.core.engines import tesseract as tmod

    seen: list[dict] = []
    real = tmod.subprocess.run

    def spy(*args, **kwargs):
        seen.append(kwargs)
        return real(*args, **kwargs)

    monkeypatch.setattr(tmod.platform, "subprocess_kwargs", lambda: {"close_fds": True})
    monkeypatch.setattr(tmod.subprocess, "run", spy)
    tesseract.recognize(make_text_image(), OcrOptions())
    assert seen and all(k.get("close_fds") is True for k in seen)
    assert all("shell" not in k for k in seen)


@needs_tesseract
def test_tesseract_recognizes_clean_text(tesseract, clean_text_image: Path) -> None:
    from quarry.core import ingest

    page = next(ingest.load(clean_text_image))
    blocks = tesseract.recognize(page.image, OcrOptions())
    text = " ".join(b.text for b in blocks)
    assert _norm(text) == _norm(CLEAN_TEXT)
    words = [w for b in blocks for w in b.words]
    assert [w.text for w in words] == CLEAN_TEXT.split()
    h, w = page.image.shape[:2]
    for wd in words:
        assert wd.bbox is not None and 0 <= wd.bbox.x0 < wd.bbox.x1 <= w
        assert 0 <= wd.bbox.y0 < wd.bbox.y1 <= h
        assert wd.confidence is not None and 0.5 < wd.confidence <= 1.0
    # words are left to right
    assert [wd.bbox.x0 for wd in words] == sorted(wd.bbox.x0 for wd in words)


@needs_tesseract
def test_tesseract_paragraphs_become_blocks(tesseract) -> None:
    blocks = tesseract.recognize(_paragraph_page(), OcrOptions())
    assert len(blocks) == 2
    assert [len(b.lines) for b in blocks] == [2, 2]
    assert _norm(blocks[1].text).startswith("second paragraph")


@needs_tesseract
def test_tesseract_grid_table_text(tesseract) -> None:
    blocks = tesseract.recognize(make_grid_table(), OcrOptions())
    words = {w.text for b in blocks for w in b.words}
    for row in GRID_ROWS:
        for cell in row:
            assert cell in words


@needs_tesseract
def test_tesseract_min_confidence_and_grayscale(tesseract) -> None:
    gray = cv2.cvtColor(make_text_image(), cv2.COLOR_BGR2GRAY)
    before = gray.copy()
    assert tesseract.recognize(gray, OcrOptions(min_confidence=0.9999)) == []
    assert np.array_equal(gray, before)  # input untouched


@needs_tesseract
def test_tesseract_languages_and_missing(tesseract) -> None:
    langs = tesseract.available_languages()
    assert "eng" in langs and "osd" not in langs
    assert tesseract.version() and tesseract.version()[0].isdigit()
    fake = "zzz_notalang"
    with pytest.raises(LanguageNotInstalledError) as exc:
        tesseract.recognize(make_text_image(), OcrOptions(languages=["eng", fake]))
    assert exc.value.missing == [fake]
    assert missing_languages(["eng", fake], tesseract) == [fake]


@needs_tesseract
def test_tesseract_detect_orientation(tesseract) -> None:
    img = make_text_image()
    assert tesseract.detect_orientation(img)[0] == 0
    rot, conf = tesseract.detect_orientation(cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE))
    assert rot == 270 and conf > 0  # rotate 270° clockwise to make it upright
    rot, _ = tesseract.detect_orientation(cv2.rotate(img, cv2.ROTATE_180))
    assert rot == 180


@needs_tesseract
def test_tesseract_searchable_pdf_and_hocr(tesseract) -> None:
    import pymupdf

    img = make_text_image()
    pdf = tesseract.render_searchable_pdf(img, ["eng"], dpi=150)
    assert pdf.startswith(b"%PDF")
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        assert doc.page_count == 1
        assert "Quarry" in doc[0].get_text()
        assert doc[0].rect.width == pytest.approx(img.shape[1] * 72 / 150, rel=0.02)
    text_only = tesseract.render_searchable_pdf(img, ["eng"], text_only=True)
    assert text_only.startswith(b"%PDF")
    hocr = tesseract.render_hocr(img, ["eng"]).decode("utf-8")
    assert "ocrx_word" in hocr and "Quarry" in hocr


@needs_tesseract
def test_registry_resolves_tesseract_first(quarry_home: Path) -> None:
    registry.reset_cache()
    assert registry.resolve("auto").name == "tesseract"
    info = {i.name: i for i in registry.list_engines()}
    assert info["tesseract"].available
    assert info["trocr"].supports_handwriting


# --------------------------------------------------------------------------- rapidocr


@pytest.fixture
def rapid(quarry_home: Path):
    from quarry.core.engines.rapidocr import RapidOcrEngine

    eng = RapidOcrEngine()
    if not eng.is_available():
        pytest.skip(f"RapidOCR unavailable: {eng.unavailable_reason()}")
    return eng


def test_rapidocr_recognizes_clean_text(rapid) -> None:
    img = make_text_image()
    blocks = rapid.recognize(img, OcrOptions())
    assert _norm(" ".join(b.text for b in blocks)) == _norm(CLEAN_TEXT)
    words = [w for b in blocks for w in b.words]
    assert [w.text for w in words] == CLEAN_TEXT.split()
    assert all(w.bbox is not None and w.confidence is not None for w in words)
    assert [w.bbox.x0 for w in words] == sorted(w.bbox.x0 for w in words)
    assert rapid.available_languages() == ["chi_sim", "eng"]


def test_rapidocr_clusters_paragraphs_and_table(rapid) -> None:
    blocks = rapid.recognize(_paragraph_page(), OcrOptions())
    assert [len(b.lines) for b in blocks] == [2, 2]
    table = rapid.recognize(cv2.cvtColor(make_grid_table(), cv2.COLOR_BGR2GRAY), OcrOptions())
    lines = [ln for b in table for ln in b.lines]
    # Structure, not exact OCR text: the 3x3 grid comes back as 3 lines of 3 words, read
    # row by row (like Tesseract), each word in its own column. The recognizer's output
    # varies by platform: OpenCV 5.1 (Windows/Linux) renders cv2.putText glyphs differently
    # from 5.0 (macOS) and RapidOCR then reads "34" as "t2". Tolerate one misread token.
    rows = [[w.text for w in ln.words] for ln in lines]
    assert [len(r) for r in rows] == [len(r) for r in GRID_ROWS], rows
    misread = [(got, want) for gr, wr in zip(rows, GRID_ROWS, strict=True)
               for got, want in zip(gr, wr, strict=True) if got != want]  # fmt: skip
    assert len(misread) <= 1, misread
    centers_y = [(ln.bbox.y0 + ln.bbox.y1) / 2 for ln in lines]
    assert centers_y == sorted(centers_y)
    cell_w = 220  # make_grid_table default
    for c in range(len(GRID_ROWS[0])):
        cols = {int(ln.words[c].bbox.x0 // cell_w) for ln in lines}
        assert len(cols) == 1, (c, rows)


def test_rapidocr_min_confidence(rapid) -> None:
    assert rapid.recognize(make_text_image(), OcrOptions(min_confidence=1.01)) == []


def test_cluster_lines_geometry() -> None:
    from quarry.core.engines.rapidocr import cluster_lines, merge_row_fragments

    def ln(text: str, x0: float, y0: float, x1: float, y1: float) -> Line:
        n = len(text.split())
        step = (x1 - x0) / n
        words = [
            Word(t, BBox(x0 + k * step, y0, x0 + (k + 1) * step - 4, y1), 0.9)
            for k, t in enumerate(text.split())
        ]
        return Line(text, BBox(x0, y0, x1, y1), 0.9, words)

    # article: two columns of long lines stay separate blocks
    lines = [
        ln("a1 has many words in it", 0, 0, 400, 20),
        ln("a2 has many words too", 0, 26, 380, 46),
        ln("b1", 0, 120, 200, 140),  # big gap -> new block
        ln("c1 another column of prose", 600, 0, 1000, 20),
        ln("frag", 205, 120, 260, 140),  # same row as b1, word-sized gap -> merged
    ]
    merged = merge_row_fragments(lines)
    assert any(m.text == "b1 frag" for m in merged)
    blocks = cluster_lines(merged)
    assert [b.text for b in blocks] == [
        "a1 has many words in it\na2 has many words too",
        "c1 another column of prose",
        "b1 frag",
    ]
    # table: short cells in aligned rows are re-joined row by row
    cells = [
        ln(t, x, y, x + 80, y + 20)
        for y, row in ((0, "AB"), (30, "CD"))
        for x, t in zip((0, 300), row, strict=True)
    ]
    assert [b.text for b in cluster_lines(cells)] == ["A B\nC D"]


def test_rapidocr_unavailable_when_package_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    from quarry.core.engines import rapidocr as rmod

    monkeypatch.setattr(rmod.importlib.util, "find_spec", lambda name: None)
    eng = rmod.RapidOcrEngine()
    assert eng.is_available() is False
    assert "not installed" in (eng.unavailable_reason() or "")
    with pytest.raises(EngineUnavailableError):
        eng.recognize(make_text_image(), OcrOptions())


# --------------------------------------------------------------------------- trocr


def test_trocr_unavailable_without_extra(quarry_home: Path) -> None:
    from quarry.core.engines.trocr import TrOcrEngine

    eng = TrOcrEngine()
    assert eng.supports_handwriting
    if importlib_has("torch") and importlib_has("transformers"):
        # extra installed but no model and downloads disabled
        assert eng.is_available() is False
        assert "model" in (eng.unavailable_reason() or "").lower()
    else:
        assert eng.is_available() is False
        assert "handwriting" in (eng.unavailable_reason() or "")
    assert eng.available_languages() == []
    with pytest.raises(EngineUnavailableError):
        eng.recognize(make_text_image(), OcrOptions(handwriting=True))


def test_trocr_model_dir_and_download_flag(quarry_home: Path) -> None:
    from quarry.core import settings
    from quarry.core.engines import trocr

    assert trocr.model_dir().parent == settings.models_dir()
    assert trocr.downloads_allowed() is False
    s = settings.load()
    s.extra["allow_model_downloads"] = True
    settings.save(s)
    assert trocr.downloads_allowed() is True


def test_trocr_segment_lines() -> None:
    from quarry.core.engines.trocr import segment_lines

    boxes = segment_lines(_paragraph_page())
    assert len(boxes) == 4
    assert all(b.height > 20 for b in boxes)
    assert [b.y0 for b in boxes] == sorted(b.y0 for b in boxes)
    assert segment_lines(np.full((100, 100), 255, np.uint8)) == []


def test_auto_falls_back_to_rapidocr(monkeypatch: pytest.MonkeyPatch, quarry_home: Path) -> None:
    from quarry.core.engines import tesseract as tmod

    monkeypatch.setattr(tmod.platform, "find_tesseract", lambda *a, **k: None)
    registry.reset_cache()
    try:
        eng = registry.resolve("auto")
        assert eng.name in ("rapidocr",)
    except EngineUnavailableError:
        pytest.skip("RapidOCR unavailable too")
    finally:
        registry.reset_cache()


def importlib_has(name: str) -> bool:
    import importlib.util

    return importlib.util.find_spec(name) is not None


@pytest.mark.slow
@needs_tesseract
def test_engine_timings_full_page(tesseract, rapid) -> None:
    """A4-ish page at 300 dpi: both engines finish well within a minute and agree."""
    page = np.full((3300, 2550, 3), 255, np.uint8)
    for i in range(30):
        cv2.putText(
            page,
            f"Line {i} of the timing test page",
            (150, 200 + i * 95),
            FONT,
            2.0,
            (0, 0, 0),
            4,
            cv2.LINE_AA,
        )
    for eng in (tesseract, rapid):
        t = time.perf_counter()
        blocks = eng.recognize(page, OcrOptions())
        elapsed = time.perf_counter() - t
        assert elapsed < 60
        assert sum(len(b.lines) for b in blocks) >= 28, eng.name
