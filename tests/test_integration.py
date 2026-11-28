"""End-to-end pipeline tests with the real stages and Tesseract (skipped without it)."""

from __future__ import annotations

import numpy as np
import pytest

from conftest import GRID_ROWS
from quarry.core import platform
from quarry.core.engines import registry
from quarry.core.pipeline import _derule, run_job
from quarry.core.pipeline_types import JobSpec

needs_tesseract = pytest.mark.skipif(
    platform.find_tesseract(use_settings=False) is None, reason="Tesseract not installed"
)


def test_derule_only_when_tables_on(grid_table_image) -> None:
    import cv2

    img = cv2.imdecode(np.fromfile(str(grid_table_image), np.uint8), cv2.IMREAD_COLOR)
    warnings: list[str] = []
    on = _derule(img, JobSpec(inputs=[], detect_tables=True), warnings, None)
    off = _derule(img, JobSpec(inputs=[], detect_tables=False), warnings, None)
    assert off is img and on.shape == img.shape and not warnings
    # The grid lines (row 30 is the top rule) are painted white; the original is untouched.
    assert img[30, 100].max() < 128 and on[30, 100].min() == 255


def _plain_text_image() -> np.ndarray:
    """Non-table page with rule-like strokes: I/l/1, dashes, an underline, a separator."""
    import cv2

    img = np.full((360, 900, 3), 255, np.uint8)
    lines = ["Hello Quarry", "Invoice 2026-11-28", "Total 42.00", "Ill 111 lll ---"]
    for i, t in enumerate(lines):
        cv2.putText(img, t, (40, 70 + i * 80), cv2.FONT_HERSHEY_SIMPLEX, 1.5, (0, 0, 0), 3,
                    cv2.LINE_AA)  # fmt: skip
    cv2.line(img, (40, 82), (300, 82), (0, 0, 0), 2)  # underline under "Hello"
    cv2.line(img, (20, 340), (880, 340), (0, 0, 0), 2)  # lone separator rule
    return img


def test_remove_rules_leaves_non_table_pages_alone() -> None:
    from quarry.core.layout import remove_rules

    img = _plain_text_image()
    assert np.array_equal(remove_rules(img), img)


@needs_tesseract
def test_tables_on_does_not_change_plain_text(tmp_path, quarry_home) -> None:
    import cv2

    p = tmp_path / "plain.png"
    cv2.imencode(".png", _plain_text_image())[1].tofile(str(p))
    registry.reset_cache()
    texts = []
    for on in (False, True):
        (r,) = run_job(JobSpec(inputs=[p], engine="tesseract", detect_tables=on,
                               extract_entities=False))  # fmt: skip
        texts.append(r.document.pages[0].text)
    assert texts[0] == texts[1]
    assert "Invoice 2026-11-28" in texts[1] and "Hello Quarry" in texts[1]


@needs_tesseract
def test_ruled_table_end_to_end(grid_table_image, quarry_home) -> None:
    registry.reset_cache()
    spec = JobSpec(inputs=[grid_table_image], engine="tesseract", detect_tables=True)
    (result,) = run_job(spec)
    page = result.document.pages[0]
    assert len(page.tables) == 1
    table = page.tables[0]
    assert (table.n_rows, table.n_cols) == (3, 3)
    assert table.grid() == GRID_ROWS
    words = page.text.split()
    for row in GRID_ROWS:
        for cell in row:
            assert cell in words


def test_empty_ocr_after_enhance_retries_on_original() -> None:
    from conftest import make_text_image
    from quarry.core.engines.base import OcrEngine
    from quarry.core.models import BBox, Block, DocumentKind, PageImage
    from quarry.core.pipeline import process_page
    from quarry.core.pipeline_types import EnhanceOptions, EnhancePreset

    original = make_text_image()
    calls: list[bool] = []

    class PickyEngine(OcrEngine):
        name = "picky"
        display_name = "Picky"
        supports_handwriting = False

        def is_available(self) -> bool:
            return True

        def available_languages(self) -> list[str]:
            return ["eng"]

        def recognize(self, image, options):
            calls.append(image is original)
            if image is not original:  # "enhanced" images read as blank
                return []
            return [Block("Quarry", BBox(10, 10, 100, 40), 0.9)]

    page = PageImage(0, original, 300, "x.png", DocumentKind.IMAGE)
    spec = JobSpec(inputs=[], detect_tables=False,
                   enhance=EnhanceOptions(preset=EnhancePreset.DOCUMENT))  # fmt: skip
    out = process_page(page, spec, PickyEngine())
    assert calls == [False, True]
    assert out.text == "Quarry" and out.blocks[0].bbox == BBox(10, 10, 100, 40)
    assert any("original" in w for w in out.warnings)
