"""Image quality assessment for OCR, with plain-language hints for the UI."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import cv2
import numpy as np

from quarry.core.enhance.ops import char_height, ink_mask, to_gray

__all__ = ["QualityReport", "quality_score"]

# thresholds (tuned on synthetic 300 dpi text and phone photos)
BLUR_LAPLACIAN_VAR = 100.0
LOW_CONTRAST_RANGE = 90.0
SMALL_TEXT_PX = 12.0
MIN_SIDE_PX = 600


@dataclass(slots=True)
class QualityReport:
    """Result of :func:`quality_score`. ``score`` is 0 (unreadable) .. 1 (ideal)."""

    score: float
    blur: float  # variance of the Laplacian on the text regions (higher = sharper)
    contrast: float  # p95 - p5 grey level range (0..255)
    brightness: float  # mean grey level
    width: int
    height: int
    char_height: float | None  # median character height in px (None = no text found)
    noise: float  # estimated noise sigma (grey levels)
    hints: list[str] = field(default_factory=list)

    @property
    def is_good(self) -> bool:
        return self.score >= 0.6 and not self.hints

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _noise_sigma(gray: np.ndarray) -> float:
    """Immerkær's fast noise estimate (sigma of Gaussian noise, grey levels)."""
    h, w = gray.shape[:2]
    if h < 3 or w < 3:
        return 0.0
    k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float64)
    conv = cv2.filter2D(gray.astype(np.float64), -1, k)
    return float(np.sqrt(np.pi / 2.0) * np.abs(conv).sum() / (6.0 * (w - 2) * (h - 2)))


def quality_score(image: np.ndarray, dpi: int | None = None) -> QualityReport:
    """Measure blur (Laplacian variance), contrast, brightness, noise, resolution and text
    size, and return a 0..1 score plus hints such as ``"Image is blurry ..."``.

    ``dpi`` (if known) only adds a hint for scans below 200 dpi.
    """
    gray = to_gray(image)
    h, w = gray.shape[:2]
    work = gray
    f = 1.0
    if max(h, w) > 2500:  # measure at a normalized size so thresholds are stable
        f = 2500 / max(h, w)
        work = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_AREA)
    mask = ink_mask(work)
    ch_small = char_height(ink_mask(cv2.medianBlur(work, 3)) if _noise_sigma(work) > 8 else mask)
    ch = ch_small / f if ch_small else None

    lap = cv2.Laplacian(work, cv2.CV_64F)
    # restrict to text neighbourhoods so large blank margins do not read as "blurry"
    near = cv2.dilate(mask, np.ones((9, 9), np.uint8)) > 0
    blur = float(lap[near].var()) if near.sum() > 100 else float(lap.var())
    p5, p95 = np.percentile(work, [5, 95])
    contrast = float(p95 - p5)
    brightness = float(work.mean())
    noise = _noise_sigma(work)

    hints: list[str] = []
    s_blur = min(1.0, blur / (3 * BLUR_LAPLACIAN_VAR))
    s_contrast = min(1.0, contrast / 160.0)
    s_size = 1.0
    has_content = contrast >= 30  # something besides flat paper is in the picture
    if ch is None:
        s_size = 0.3
        if not (has_content and blur < BLUR_LAPLACIAN_VAR):
            hints.append("No text detected — the image may be blank, a photo or very faint.")
    elif ch < SMALL_TEXT_PX:
        hints.append("Text is very small — scan at 300 dpi or more, or enable upscaling.")
        s_size = max(0.2, ch / SMALL_TEXT_PX)
    if blur < BLUR_LAPLACIAN_VAR and (ch is not None or has_content):
        hints.append("Image is blurry — refocus or rescan for better OCR accuracy.")
    if contrast < LOW_CONTRAST_RANGE:
        hints.append("Contrast is low — try the 'receipt' or 'photo' enhancement preset.")
    if brightness < 70:
        hints.append("Image is very dark — improve lighting or enable contrast enhancement.")
    if noise > 12:
        hints.append("Image is noisy — enable denoising.")
    if min(h, w) < MIN_SIDE_PX:
        hints.append("Resolution is low — larger images give more accurate results.")
    if dpi is not None and 0 < dpi < 200:
        hints.append(f"Scanned at {dpi} dpi — 300 dpi is recommended for OCR.")
    s_noise = 1.0 if noise <= 8 else max(0.3, 1.0 - (noise - 8) / 30)
    score = float(np.clip(0.35 * s_blur + 0.25 * s_contrast + 0.25 * s_size + 0.15 * s_noise, 0, 1))
    return QualityReport(
        score=round(score, 3),
        blur=round(blur, 2),
        contrast=round(contrast, 2),
        brightness=round(brightness, 2),
        width=int(w),
        height=int(h),
        char_height=round(ch, 2) if ch else None,
        noise=round(noise, 2),
        hints=hints,
    )
