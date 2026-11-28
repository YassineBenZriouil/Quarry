"""Tests for quarry.core.enhance: skew, rotation, presets, bbox mapping, quality hints."""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pytest

from conftest import CLEAN_TEXT, FONT, make_text_image, rotate_image
from quarry.core import enhance, ingest, platform
from quarry.core.engines.base import OcrOptions
from quarry.core.models import BBox
from quarry.core.pipeline_types import PRESET_DEFAULTS, EnhanceOptions, EnhancePreset

HAS_TESSERACT = platform.find_tesseract(use_settings=False) is not None
needs_tesseract = pytest.mark.skipif(not HAS_TESSERACT, reason="Tesseract not installed")


def _page(n_lines: int = 16) -> np.ndarray:
    img = np.full((1400, 1100, 3), 255, np.uint8)
    for i in range(n_lines):
        cv2.putText(
            img,
            f"The quick brown fox jumps over the lazy dog {i}",
            (40, 70 + i * 75),
            FONT,
            1.0,
            (0, 0, 0),
            2,
            cv2.LINE_AA,
        )
    return img


def _ocr(img: np.ndarray) -> str:
    from quarry.core.engines.tesseract import TesseractEngine

    return " ".join(
        " ".join(b.text for b in TesseractEngine().recognize(img, OcrOptions())).split()
    )


# --------------------------------------------------------------------------- skew


def test_estimate_skew_recovers_fixture_angle(skewed_text_image: Path) -> None:
    img = next(ingest.load(skewed_text_image)).image
    assert enhance.estimate_skew(img) == pytest.approx(7.0, abs=1.0)


@pytest.mark.parametrize("angle", [-12.0, -4.5, 0.0, 2.0, 7.0, 25.0])
def test_estimate_skew_on_page(angle: float) -> None:
    assert enhance.estimate_skew(rotate_image(_page(), angle)) == pytest.approx(angle, abs=0.5)


def test_estimate_skew_blank_image() -> None:
    assert enhance.estimate_skew(np.full((200, 300), 255, np.uint8)) == 0.0


def test_deskew_straightens(skewed_text_image: Path) -> None:
    img = next(ingest.load(skewed_text_image)).image
    out, rep = enhance.apply_with_report(img, EnhanceOptions(EnhancePreset.NONE, deskew=True))
    assert "deskew" in rep.steps and rep.skew_deg == pytest.approx(7.0, abs=1.0)
    assert abs(enhance.estimate_skew(out)) < 0.5
    assert img.shape == next(ingest.load(skewed_text_image)).image.shape  # input untouched


# --------------------------------------------------------------------------- rotation


@needs_tesseract
def test_detect_rotation_fixture(rotated_90_image: Path, quarry_home: Path) -> None:
    img = next(ingest.load(rotated_90_image)).image
    assert enhance.detect_rotation(img) == 270  # rotate 270° clockwise = 90° CCW
    assert enhance.detect_rotation(make_text_image()) == 0


@needs_tesseract
def test_auto_rotate_then_ocr(rotated_90_image: Path, quarry_home: Path) -> None:
    img = next(ingest.load(rotated_90_image)).image
    out, rep = enhance.apply_with_report(img, EnhanceOptions())
    assert rep.rotation == 270 and "rotate" in rep.steps
    assert out.shape[1] > out.shape[0]
    assert _ocr(out).lower() == CLEAN_TEXT.lower()


def test_detect_rotation_without_tesseract(monkeypatch: pytest.MonkeyPatch, quarry_home) -> None:
    from quarry.core.engines import registry

    monkeypatch.setattr(platform, "find_tesseract", lambda *a, **k: None)
    registry.reset_cache()
    try:
        assert enhance.detect_rotation(cv2.rotate(make_text_image(), cv2.ROTATE_90_CLOCKWISE)) == 0
    finally:
        registry.reset_cache()


# --------------------------------------------------------------------------- presets


def test_preset_none_is_identity() -> None:
    img = make_text_image()
    out, rep = enhance.apply_with_report(img, EnhanceOptions(EnhancePreset.NONE))
    assert np.array_equal(out, img) and out is not img
    assert rep.steps == [] and rep.is_identity


@pytest.mark.parametrize("preset", list(EnhancePreset))
def test_every_preset_runs_and_keeps_text(preset: EnhancePreset, quarry_home: Path) -> None:
    img = rotate_image(_page(6), 4.0)
    before = img.copy()
    out, rep = enhance.apply_with_report(img, EnhanceOptions(preset))
    assert np.array_equal(img, before)  # never mutates
    assert out.dtype == np.uint8
    flags = PRESET_DEFAULTS[preset]
    if flags["binarize"]:
        assert set(np.unique(out)) <= {0, 255} and "binarize" in rep.steps
    if flags["deskew"]:
        assert rep.skew_deg == pytest.approx(4.0, abs=0.5)
    if preset != EnhancePreset.NONE:
        assert out.ndim == 2 and rep.steps[0] == "grayscale"
    assert rep.output_size == (out.shape[1], out.shape[0])


def test_flag_overrides_win() -> None:
    img = make_text_image()
    _, rep = enhance.apply_with_report(img, EnhanceOptions(EnhancePreset.DOCUMENT, binarize=False))
    assert "binarize" not in rep.steps
    _, rep = enhance.apply_with_report(img, EnhanceOptions(EnhancePreset.AUTO, denoise=True))
    assert "denoise" in rep.steps


def test_auto_adapts_to_noise_and_contrast() -> None:
    img = make_text_image()
    noisy = np.clip(img + np.random.default_rng(0).normal(0, 40, img.shape), 0, 255).astype(
        np.uint8
    )
    faint = (img.astype(np.float32) * 0.25 + 150).astype(np.uint8)
    assert "denoise" in enhance.apply_with_report(noisy, EnhanceOptions())[1].steps
    assert "contrast" in enhance.apply_with_report(faint, EnhanceOptions())[1].steps
    clean_steps = enhance.apply_with_report(img, EnhanceOptions())[1].steps
    assert "denoise" not in clean_steps and "contrast" not in clean_steps


def test_upscale_small_text_and_map_back() -> None:
    small = cv2.resize(_page(), None, fx=0.35, fy=0.35, interpolation=cv2.INTER_AREA)
    out, rep = enhance.apply_with_report(small, EnhanceOptions(EnhancePreset.NONE, upscale=True))
    assert "upscale" in rep.steps and 2.0 < rep.scale <= 4.0
    assert out.shape[0] == pytest.approx(small.shape[0] * rep.scale, abs=2)
    box = BBox(100, 50, 300, 90)
    back = rep.to_original(rep.to_output(box))
    assert back.iou(box) > 0.98


def test_photo_shadow_and_border_removal() -> None:
    img = _page(8)
    h, w = img.shape[:2]
    gradient = np.tile(np.linspace(0.45, 1.0, w, dtype=np.float32), (h, 1))[:, :, None]
    shaded = (img.astype(np.float32) * gradient).astype(np.uint8)
    shaded[:, :40] = 10  # dark scanner edge
    out, rep = enhance.apply_with_report(shaded, EnhanceOptions(EnhancePreset.PHOTO))
    assert "illumination" in rep.steps and "borders" in rep.steps
    # background is now (much more) even: left and right paper areas have similar brightness
    before = abs(
        float(shaded[1300:1390, 60:200].mean()) - float(shaded[1300:1390, 900:1050].mean())
    )
    left, right = out[1300:1390, 60:200].mean(), out[1300:1390, 900:1050].mean()
    assert before > 100
    assert abs(float(left) - float(right)) < 40


def test_perspective_correction_on_photo() -> None:
    page = _page(10)
    canvas = np.full((1800, 1600, 3), 60, np.uint8)
    src = np.float32([[0, 0], [1100, 0], [1100, 1400], [0, 1400]])
    dst = np.float32([[250, 150], [1350, 220], [1300, 1650], [200, 1580]])
    m = cv2.getPerspectiveTransform(src, dst)
    photo = cv2.warpPerspective(
        page, m, (1600, 1800), dst=canvas.copy(), borderMode=cv2.BORDER_TRANSPARENT
    )
    out, rep = enhance.apply_with_report(photo, EnhanceOptions(EnhancePreset.PHOTO))
    assert "perspective" in rep.steps
    assert 0.6 < out.shape[1] / out.shape[0] < 1.0  # roughly the page's 1100x1400 aspect


@needs_tesseract
def test_skewed_ocr_improves_and_boxes_map_back(skewed_text_image: Path, quarry_home) -> None:
    from quarry.core.engines.tesseract import TesseractEngine

    img = next(ingest.load(skewed_text_image)).image
    out, rep = enhance.apply_with_report(img, EnhanceOptions(EnhancePreset.DOCUMENT))
    blocks = TesseractEngine().recognize(out, OcrOptions())
    assert " ".join(" ".join(b.text for b in blocks).split()) == CLEAN_TEXT
    mapped = rep.map_blocks(blocks)
    # every mapped word box lies inside the original image and covers ink there
    h, w = img.shape[:2]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    for word in (wd for b in mapped for wd in b.words):
        bb = word.bbox
        assert 0 <= bb.x0 < bb.x1 <= w and 0 <= bb.y0 < bb.y1 <= h
        assert gray[int(bb.y0) : int(bb.y1), int(bb.x0) : int(bb.x1)].min() < 100
    # the union of word boxes sits where the text is in the original
    ys, xs = np.nonzero(gray < 128)
    ink = BBox(xs.min(), ys.min(), xs.max(), ys.max())
    union = BBox.union_all(wd.bbox for b in mapped for wd in b.words)
    assert union is not None and union.iou(ink) > 0.7


# --------------------------------------------------------------------------- quality


def test_quality_score_hints() -> None:
    good = enhance.quality_score(_page())
    assert good.score > 0.8 and good.hints == [] and good.is_good
    blurry = enhance.quality_score(cv2.GaussianBlur(_page(), (21, 21), 7))
    assert any("blurry" in h for h in blurry.hints) and blurry.score < good.score
    faint = enhance.quality_score((_page().astype(np.float32) * 0.2 + 170).astype(np.uint8))
    assert any("Contrast" in h for h in faint.hints)
    tiny = enhance.quality_score(cv2.resize(_page(), None, fx=0.2, fy=0.2))
    assert any("small" in h for h in tiny.hints) and any("Resolution" in h for h in tiny.hints)
    blank = enhance.quality_score(np.full((800, 800), 255, np.uint8))
    assert any("No text" in h for h in blank.hints)
    assert enhance.quality_score(_page(), dpi=150).hints
    assert set(good.to_dict()) >= {"score", "blur", "contrast", "hints"}


def test_report_to_dict_roundtrip_json() -> None:
    import json

    _, rep = enhance.apply_with_report(rotate_image(_page(4), 5), EnhanceOptions())
    d = json.loads(json.dumps(rep.to_dict()))
    assert d["steps"] == rep.steps and len(d["matrix"]) == 3
