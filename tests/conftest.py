"""Shared fixtures. All test inputs are synthesized at runtime into tmp_path — no binary
fixtures are committed. Images are uint8 BGR, white background, black text."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

FONT = cv2.FONT_HERSHEY_SIMPLEX
CLEAN_TEXT = "Quarry reads 1234 lines"
GRID_ROWS = [["Name", "Stock", "Price"], ["Alpha", "12", "3.50"], ["Beta", "34", "7.25"]]


def _imwrite(path: Path, img: np.ndarray) -> Path:
    ok, buf = cv2.imencode(path.suffix, img)
    assert ok
    buf.tofile(str(path))  # unicode-safe on Windows, unlike cv2.imwrite
    return path


def make_text_image(text: str = CLEAN_TEXT, scale: float = 1.6, thickness: int = 3) -> np.ndarray:
    (w, h), base = cv2.getTextSize(text, FONT, scale, thickness)
    pad = 40
    img = np.full((h + base + 2 * pad, w + 2 * pad, 3), 255, np.uint8)
    cv2.putText(img, text, (pad, pad + h), FONT, scale, (0, 0, 0), thickness, cv2.LINE_AA)
    return img


def rotate_image(img: np.ndarray, angle: float) -> np.ndarray:
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(h * sin + w * cos), int(h * cos + w * sin)
    m[0, 2] += nw / 2 - w / 2
    m[1, 2] += nh / 2 - h / 2
    return cv2.warpAffine(img, m, (nw, nh), borderValue=(255, 255, 255))


def make_grid_table(rows: list[list[str]] = GRID_ROWS, cell_w: int = 220, cell_h: int = 70):
    n_r, n_c = len(rows), len(rows[0])
    margin = 30
    img = np.full((n_r * cell_h + 2 * margin, n_c * cell_w + 2 * margin, 3), 255, np.uint8)
    for r in range(n_r + 1):
        y = margin + r * cell_h
        cv2.line(img, (margin, y), (margin + n_c * cell_w, y), (0, 0, 0), 2)
    for c in range(n_c + 1):
        x = margin + c * cell_w
        cv2.line(img, (x, margin), (x, margin + n_r * cell_h), (0, 0, 0), 2)
    for r, row in enumerate(rows):
        for c, txt in enumerate(row):
            org = (margin + c * cell_w + 15, margin + r * cell_h + cell_h // 2 + 12)
            cv2.putText(img, txt, org, FONT, 1.0, (0, 0, 0), 2, cv2.LINE_AA)
    return img


@pytest.fixture
def clean_text_image(tmp_path: Path) -> Path:
    """PNG with one clean horizontal line of text: ``CLEAN_TEXT``."""
    return _imwrite(tmp_path / "clean.png", make_text_image())


@pytest.fixture
def skewed_text_image(tmp_path: Path) -> Path:
    """PNG of ``CLEAN_TEXT`` rotated by +7 degrees (counter-clockwise)."""
    return _imwrite(tmp_path / "skewed.png", rotate_image(make_text_image(), 7.0))


@pytest.fixture
def rotated_90_image(tmp_path: Path) -> Path:
    """PNG of ``CLEAN_TEXT`` rotated 90 degrees clockwise (for auto-rotate tests)."""
    img = cv2.rotate(make_text_image(), cv2.ROTATE_90_CLOCKWISE)
    return _imwrite(tmp_path / "rotated90.png", img)


@pytest.fixture
def grid_table_image(tmp_path: Path) -> Path:
    """PNG with a ruled 3x3 table whose contents are ``GRID_ROWS``."""
    return _imwrite(tmp_path / "table.png", make_grid_table())


@pytest.fixture
def unicode_path_image(tmp_path: Path) -> Path:
    """Clean text image saved under a non-ASCII file name (Windows path handling)."""
    d = tmp_path / "données é"
    d.mkdir()
    return _imwrite(d / "reçu_été.png", make_text_image())


@pytest.fixture
def sample_pdf(tmp_path: Path) -> Path:
    """3-page PDF built with PyMuPDF.

    * page 0: real text layer ("Page one has a text layer" + an e-mail address)
    * page 1: real text layer ("Invoice total: 42.00 EUR")
    * page 2: image-only (``CLEAN_TEXT`` rendered as a picture; needs OCR)
    """
    import pymupdf

    doc = pymupdf.open()
    p0 = doc.new_page(width=595, height=842)
    p0.insert_text((72, 100), "Page one has a text layer", fontsize=18)
    p0.insert_text((72, 140), "Contact: hello@example.com", fontsize=14)
    p1 = doc.new_page(width=595, height=842)
    p1.insert_text((72, 100), "Invoice total: 42.00 EUR", fontsize=18)
    p2 = doc.new_page(width=595, height=842)
    ok, png = cv2.imencode(".png", make_text_image())
    assert ok
    p2.insert_image(pymupdf.Rect(72, 72, 523, 200), stream=png.tobytes())
    out = tmp_path / "sample.pdf"
    doc.save(str(out))
    doc.close()
    return out


@pytest.fixture
def quarry_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Isolate all Quarry config/data/cache dirs under tmp_path via QUARRY_HOME."""
    home = tmp_path / "quarry_home"
    monkeypatch.setenv("QUARRY_HOME", str(home))
    return home
