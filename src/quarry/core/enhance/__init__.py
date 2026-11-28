"""Enhance: image pre-processing before OCR (contract: docs/architecture.md §5).

Public API::

    apply(image, options) -> np.ndarray                       # uint8 grayscale (or a copy
                                                              # of the input for preset NONE)
    apply_with_report(image, options) -> (np.ndarray, EnhanceReport)
    detect_rotation(image) -> int        # clockwise 0/90/180/270 that makes text upright
    estimate_skew(image) -> float        # CCW skew of the text in degrees (+7 = 7° CCW)
    quality_score(image, dpi=None) -> QualityReport           # blur/contrast/size + hints
    EnhanceReport.to_original(bbox) / .map_blocks(blocks)     # OCR coords -> input coords

Steps, in order (each listed in ``EnhanceReport.steps`` when it ran):

1. ``grayscale``
2. ``perspective`` — PHOTO preset only: a page photographed on a darker background is
   warped flat (only when a convex 4-corner page outline covers 25-95% of the frame)
3. ``borders`` — PHOTO/RECEIPT (and AUTO when detected): dark regions touching the edge
4. ``rotate`` (``auto_rotate``) — 90° steps via Tesseract OSD (skipped without Tesseract)
5. ``deskew`` — projection-profile skew estimate, corrected when 0.3° <= |skew| <= 45°
6. ``illumination`` — PHOTO/RECEIPT/HANDWRITING (and AUTO when the background is uneven):
   divide by a morphological background estimate (removes shadows / gradients)
7. ``upscale`` — when the median character height is < 13 px (small text below 300 dpi),
   scale so it is ~24 px (max 4x, max 60 MP)
8. ``denoise`` — fastNlMeans (AUTO: only when the noise estimate is high)
9. ``contrast`` — CLAHE (AUTO: only when contrast is not already high)
10. ``binarize`` — Sauvola local threshold

The input is never modified. Geometry steps are recorded as one 3x3 homography
(``EnhanceReport.matrix``, input -> output pixels); the pipeline maps OCR boxes back with
``report.to_original(bbox)`` / ``report.map_blocks(blocks)``.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any

import cv2
import numpy as np

from quarry.core.enhance import ops
from quarry.core.enhance.quality import QualityReport, quality_score
from quarry.core.models import BBox, Block
from quarry.core.pipeline_types import EnhanceOptions, EnhancePreset

__all__ = [
    "EnhanceReport",
    "QualityReport",
    "apply",
    "apply_with_report",
    "detect_rotation",
    "estimate_skew",
    "quality_score",
]

MIN_SKEW_DEG = 0.3
MAX_SKEW_DEG = 45.0
ORIENTATION_MIN_CONFIDENCE = 0.15


@dataclass(slots=True)
class EnhanceReport:
    """What :func:`apply_with_report` did.

    * ``rotation`` — clockwise degrees (0/90/180/270) applied by auto-rotate
    * ``skew_deg`` — detected CCW skew that was corrected (0.0 if not deskewed)
    * ``scale`` — upscale factor applied (1.0 = none)
    * ``matrix`` — 3x3 homography mapping input pixel coords to output pixel coords
    * ``input_size`` / ``output_size`` — ``(width, height)``
    """

    steps: list[str] = field(default_factory=list)
    skew_deg: float = 0.0
    rotation: int = 0
    scale: float = 1.0
    matrix: list[list[float]] = field(default_factory=lambda: np.eye(3).tolist())
    input_size: tuple[int, int] = (0, 0)
    output_size: tuple[int, int] = (0, 0)
    preset: str = EnhancePreset.AUTO.value

    @property
    def is_identity(self) -> bool:
        return bool(np.allclose(np.asarray(self.matrix), np.eye(3)))

    def _map(self, bbox: BBox, m: np.ndarray, size: tuple[int, int]) -> BBox:
        pts = np.array(
            [
                [bbox.x0, bbox.y0, 1.0],
                [bbox.x1, bbox.y0, 1.0],
                [bbox.x1, bbox.y1, 1.0],
                [bbox.x0, bbox.y1, 1.0],
            ]
        )
        q = pts @ m.T
        q = q[:, :2] / q[:, 2:3]
        w, h = size
        xs = np.clip(q[:, 0], 0, w if w else None)
        ys = np.clip(q[:, 1], 0, h if h else None)
        return BBox(float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()))

    def to_original(self, bbox: BBox) -> BBox:
        """Map a box from enhanced-image pixels back to input-image pixels."""
        if self.is_identity:
            return bbox
        return self._map(bbox, np.linalg.inv(np.asarray(self.matrix)), self.input_size)

    def to_output(self, bbox: BBox) -> BBox:
        """Map a box from input-image pixels to enhanced-image pixels."""
        if self.is_identity:
            return bbox
        return self._map(bbox, np.asarray(self.matrix), self.output_size)

    def map_blocks(self, blocks: list[Block]) -> list[Block]:
        """Copies of ``blocks`` with every block/line/word bbox mapped to input pixels."""
        if self.is_identity:
            return blocks

        def mb(b: BBox | None) -> BBox | None:
            return self.to_original(b) if b is not None else None

        out = []
        for bl in blocks:
            lines = [
                replace(
                    ln,
                    bbox=mb(ln.bbox),
                    words=[replace(w, bbox=mb(w.bbox)) for w in ln.words],
                )
                for ln in bl.lines
            ]
            out.append(replace(bl, bbox=mb(bl.bbox), lines=lines))
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "steps": list(self.steps),
            "skew_deg": self.skew_deg,
            "rotation": self.rotation,
            "scale": self.scale,
            "matrix": [list(r) for r in self.matrix],
            "input_size": list(self.input_size),
            "output_size": list(self.output_size),
            "preset": self.preset,
        }


def estimate_skew(image: np.ndarray) -> float:
    """Counter-clockwise skew of the text in degrees (``+7`` = text rotated 7° CCW);
    ``apply`` rotates by the opposite angle. 0.0 when no text is found."""
    return ops.estimate_skew(image, MAX_SKEW_DEG)


def detect_rotation(image: np.ndarray) -> int:
    """Clockwise rotation (0/90/180/270) that makes the text upright.

    Uses Tesseract OSD when Tesseract (with ``osd.traineddata``) is available; when OSD
    cannot decide and the text lines run vertically, Tesseract OCR at 90/270 decides.
    Returns 0 when Tesseract is unavailable or nothing can be decided.
    """
    try:
        from quarry.core.engines import registry

        engine = registry.get("tesseract")
        if not engine.is_available():
            return 0
        detect = getattr(engine, "detect_orientation", None)
        if detect is None:
            return 0
        rot, conf = detect(image, fallback=False)
        if rot and conf >= ORIENTATION_MIN_CONFIDENCE:
            return int(rot)
        if ops.looks_vertical(ops.to_gray(image)):
            rot, conf = detect(image, fallback=True)
            return int(rot) if conf > 0 else 0
        return int(rot) if conf >= ORIENTATION_MIN_CONFIDENCE else 0
    except Exception:
        return 0


def apply(image: np.ndarray, options: EnhanceOptions) -> np.ndarray:
    """Pre-process ``image`` for OCR (see module docs). Never mutates ``image``."""
    return apply_with_report(image, options)[0]


def _background_uneven(gray: np.ndarray) -> bool:
    small = cv2.resize(gray, (64, 64), interpolation=cv2.INTER_AREA)
    bg = cv2.morphologyEx(small, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))
    return float(np.percentile(bg, 95) - np.percentile(bg, 5)) > 40


def _dark_border(gray: np.ndarray) -> bool:
    edge = np.concatenate(
        [gray[:4].ravel(), gray[-4:].ravel(), gray[:, :4].ravel(), gray[:, -4:].ravel()]
    )
    return float((edge < 80).mean()) > 0.3


def apply_with_report(
    image: np.ndarray, options: EnhanceOptions
) -> tuple[np.ndarray, EnhanceReport]:
    """Like :func:`apply`, also returning an :class:`EnhanceReport` (steps, rotation,
    skew, scale and the input->output homography for mapping boxes back)."""
    h0, w0 = image.shape[:2]
    report = EnhanceReport(
        input_size=(int(w0), int(h0)), output_size=(int(w0), int(h0)), preset=options.preset.value
    )
    if options.preset == EnhancePreset.NONE and not any(options.resolved().values()):
        return image.copy(), report

    preset = options.preset
    auto = preset == EnhancePreset.AUTO
    m = np.eye(3)
    gray = ops.to_gray(image)
    report.steps.append("grayscale")

    if preset == EnhancePreset.PHOTO:
        quad = ops.find_document_quad(gray)
        if quad is not None:
            gray, step = ops.warp_quad(gray, quad)
            m = step @ m
            report.steps.append("perspective")

    if preset in (EnhancePreset.PHOTO, EnhancePreset.RECEIPT) or (auto and _dark_border(gray)):
        cleaned = ops.remove_dark_borders(gray)
        if not np.array_equal(cleaned, gray):
            gray = cleaned
            report.steps.append("borders")

    if options.effective("auto_rotate"):
        rot = detect_rotation(gray)
        if rot:
            gray, step = ops.rotate90(gray, rot)
            m = step @ m
            report.rotation = rot
            report.steps.append("rotate")

    if options.effective("deskew"):
        skew = ops.estimate_skew(gray, MAX_SKEW_DEG)
        if MIN_SKEW_DEG <= abs(skew) <= MAX_SKEW_DEG:
            gray, step = ops.rotate_bound(gray, -skew)
            m = step @ m
            report.skew_deg = skew
            report.steps.append("deskew")

    def text_height(img: np.ndarray) -> float | None:
        return ops.char_height(ops.ink_mask(cv2.medianBlur(img, 3)))

    ch = text_height(gray)
    # flatten lighting before measuring text size: shadows break the ink mask
    if preset in (EnhancePreset.PHOTO, EnhancePreset.RECEIPT, EnhancePreset.HANDWRITING) or (
        auto and _background_uneven(gray)
    ):
        gray = ops.normalize_illumination(gray, ch)
        report.steps.append("illumination")
        ch = text_height(gray)

    if options.effective("upscale"):
        f = ops.upscale_factor(ch)
        if f > 1.0:
            gray, step = ops.resize(gray, f)
            m = step @ m
            report.scale = float(step[0, 0])
            report.steps.append("upscale")
            ch = ch * report.scale if ch else ch

    # AUTO adapts the photometric steps the user did not set explicitly
    q = quality_score(gray) if auto else None
    do_denoise = options.effective("denoise")
    do_contrast = options.effective("contrast")
    if q is not None:
        if options.denoise is None:
            do_denoise = q.noise > 8
        if options.contrast is None:
            do_contrast = q.contrast < 160
    if do_denoise:
        gray = ops.denoise(gray, 7.0 if preset == EnhancePreset.HANDWRITING else 10.0)
        report.steps.append("denoise")

    if do_contrast:
        gray = ops.clahe(gray)
        report.steps.append("contrast")

    if options.effective("binarize"):
        window = int(max(15, min(101, 2 * (ch or 15) + 1)))
        gray = ops.sauvola(gray, window)
        report.steps.append("binarize")

    report.matrix = m.tolist()
    report.output_size = (int(gray.shape[1]), int(gray.shape[0]))
    return gray, report
