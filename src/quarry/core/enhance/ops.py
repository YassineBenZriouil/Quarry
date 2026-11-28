"""Individual pre-processing operations (pure OpenCV/numpy, never mutate their input).

Geometry-changing operations return the 3x3 homography that maps input pixel
coordinates to output pixel coordinates, so :class:`~quarry.core.enhance.EnhanceReport`
can map OCR boxes back onto the original page.
"""

from __future__ import annotations

import math

import cv2
import numpy as np

__all__ = [
    "to_gray",
    "ink_mask",
    "char_height",
    "estimate_skew",
    "rotate_bound",
    "rotate90",
    "upscale_factor",
    "resize",
    "normalize_illumination",
    "remove_dark_borders",
    "find_document_quad",
    "warp_quad",
    "denoise",
    "clahe",
    "sauvola",
    "looks_vertical",
]

Homography = np.ndarray  # 3x3 float64


def to_gray(image: np.ndarray) -> np.ndarray:
    """uint8 single-channel copy of a BGR/BGRA/gray image."""
    img = image if image.dtype == np.uint8 else np.clip(image, 0, 255).astype(np.uint8)
    if img.ndim == 2:
        return img.copy()
    if img.shape[2] == 4:
        return cv2.cvtColor(img, cv2.COLOR_BGRA2GRAY)
    if img.shape[2] == 1:
        return img[:, :, 0].copy()
    return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)


def ink_mask(gray: np.ndarray) -> np.ndarray:
    """Binary mask (255 = ink) of dark-on-light text; inverted automatically for light text.

    Otsu works for clean scans; when it marks > 40% of the image as ink (uneven light,
    photos) an adaptive threshold is used instead.
    """
    _, mask = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    frac = float(mask.mean()) / 255.0
    if frac > 0.6:  # light text on dark background
        mask = 255 - mask
        frac = 1.0 - frac
    if frac > 0.4:
        block = max(15, (min(gray.shape[:2]) // 30) | 1)
        mask = cv2.adaptiveThreshold(
            gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block, 15
        )
    return mask


def char_height(mask: np.ndarray) -> float | None:
    """Median height (px) of character-like connected components, or None if no text.

    Noise speckles skew the median: pass a mask of a median-blurred image for noisy input.
    """
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n <= 1:
        return None
    h_img = mask.shape[0]
    hs = stats[1:, cv2.CC_STAT_HEIGHT]
    ws = stats[1:, cv2.CC_STAT_WIDTH]
    areas = stats[1:, cv2.CC_STAT_AREA]
    keep = (hs >= 3) & (hs <= max(6, 0.3 * h_img)) & (areas >= 6) & (ws <= 8 * hs + 10)
    if keep.sum() < 3:
        return None
    return float(np.median(hs[keep]))


# --------------------------------------------------------------------------- skew


def _profile_score(xs: np.ndarray, ys: np.ndarray, angle_deg: float) -> float:
    """Sharpness of the projection of ink points onto the axis perpendicular to text
    lines skewed by ``angle_deg`` (1 px bins; sum of squared bin-to-bin differences)."""
    a = math.radians(angle_deg)
    proj = xs * math.sin(a) + ys * math.cos(a)
    hist = np.bincount(np.floor(proj - proj.min()).astype(np.int64)).astype(np.float64)
    # light smoothing removes the aliasing of integer pixel grids at oblique angles
    hist = np.convolve(hist, (0.25, 0.5, 0.25), mode="same")
    return float(np.sum(np.diff(hist) ** 2))


def estimate_skew(image: np.ndarray, max_angle: float = 45.0) -> float:
    """Counter-clockwise skew of the text in degrees (``+7`` = text rotated 7° CCW).

    Projection-profile search on the ink pixels: the angle at which the horizontal
    projection is sharpest (coarse 1° steps over ±``max_angle``, then 0.1° refinement).
    Returns 0.0 when there is no text. Accurate to ~0.2° on printed text.
    """
    gray = to_gray(image)
    scale = 1.0
    m = max(gray.shape[:2])
    if m > 1600:
        scale = 1600 / m
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    mask = ink_mask(gray)
    # drop huge components (photos, black borders) that would dominate the profile
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n > 1:
        big = np.where(stats[1:, cv2.CC_STAT_AREA] > 0.05 * mask.size)[0] + 1
        if big.size:
            mask = mask.copy()
            mask[np.isin(labels, big)] = 0
    ys, xs = np.nonzero(mask)
    if xs.size < 50:
        return 0.0
    if xs.size > 200_000:
        idx = np.random.default_rng(0).choice(xs.size, 200_000, replace=False)
        xs, ys = xs[idx], ys[idx]
    jitter = np.random.default_rng(1)
    xs = xs.astype(np.float64) + jitter.uniform(-0.5, 0.5, xs.size)
    ys = ys.astype(np.float64) + jitter.uniform(-0.5, 0.5, ys.size)

    def best(angles: np.ndarray) -> float:
        scores = [_profile_score(xs, ys, float(a)) for a in angles]
        return float(angles[int(np.argmax(scores))])

    coarse = best(np.arange(-max_angle, max_angle + 0.5, 1.0))
    fine = best(np.arange(coarse - 1.0, coarse + 1.0001, 0.1))
    # a line skewed CCW by t satisfies y = y0 - x*tan(t); its points share one value of
    # x*sin(a) + y*cos(a) exactly when a = t, so the sharpest profile sits at a = skew.
    return round(float(fine), 2)


def rotate_bound(gray: np.ndarray, angle_deg: float) -> tuple[np.ndarray, Homography]:
    """Rotate CCW by ``angle_deg`` about the centre, enlarging the canvas (white fill)."""
    h, w = gray.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle_deg, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(math.ceil(h * sin + w * cos)), int(math.ceil(h * cos + w * sin))
    m[0, 2] += nw / 2.0 - w / 2.0
    m[1, 2] += nh / 2.0 - h / 2.0
    border = 255 if gray.ndim == 2 else (255, 255, 255)
    out = cv2.warpAffine(
        gray,
        m,
        (nw, nh),
        flags=cv2.INTER_CUBIC,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=border,
    )
    return out, np.vstack([m, [0.0, 0.0, 1.0]])


def rotate90(gray: np.ndarray, clockwise_deg: int) -> tuple[np.ndarray, Homography]:
    """Rotate by a multiple of 90° clockwise; returns image and coordinate homography."""
    h, w = gray.shape[:2]
    deg = clockwise_deg % 360
    if deg == 90:
        return cv2.rotate(gray, cv2.ROTATE_90_CLOCKWISE), np.array(
            [[0.0, -1.0, h], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]
        )
    if deg == 180:
        return cv2.rotate(gray, cv2.ROTATE_180), np.array(
            [[-1.0, 0.0, w], [0.0, -1.0, h], [0.0, 0.0, 1.0]]
        )
    if deg == 270:
        return cv2.rotate(gray, cv2.ROTATE_90_COUNTERCLOCKWISE), np.array(
            [[0.0, 1.0, 0.0], [-1.0, 0.0, w], [0.0, 0.0, 1.0]]
        )
    return gray.copy(), np.eye(3)


def looks_vertical(gray: np.ndarray) -> bool:
    """True if text lines run vertically (page rotated by 90/270)."""
    small = gray
    m = max(gray.shape[:2])
    if m > 1000:
        small = cv2.resize(gray, None, fx=1000 / m, fy=1000 / m, interpolation=cv2.INTER_AREA)
    mask = ink_mask(small)
    ys, xs = np.nonzero(mask)
    if xs.size < 50:
        return False
    horiz = _profile_score(xs.astype(float), ys.astype(float), 0.0)
    vert = _profile_score(ys.astype(float), xs.astype(float), 0.0)
    return vert > 1.5 * horiz


# --------------------------------------------------------------------------- scale


def upscale_factor(ch: float | None, target: float = 24.0, minimum: float = 13.0) -> float:
    """Factor that brings a median character height ``ch`` up to ``target`` px when it is
    below ``minimum`` (≈ 300 dpi body text); 1.0 otherwise. Capped at 4x."""
    if ch is None or ch <= 0 or ch >= minimum:
        return 1.0
    return float(min(4.0, target / ch))


def resize(
    gray: np.ndarray, factor: float, max_pixels: int = 60_000_000
) -> tuple[np.ndarray, Homography]:
    h, w = gray.shape[:2]
    if factor * factor * h * w > max_pixels:
        factor = math.sqrt(max_pixels / (h * w))
    nw, nh = max(1, round(w * factor)), max(1, round(h * factor))
    interp = cv2.INTER_CUBIC if factor > 1 else cv2.INTER_AREA
    out = cv2.resize(gray, (nw, nh), interpolation=interp)
    return out, np.diag([nw / w, nh / h, 1.0])


# --------------------------------------------------------------------------- photometric


def normalize_illumination(gray: np.ndarray, ch: float | None = None) -> np.ndarray:
    """Flatten uneven lighting / shadows: divide by a smooth background estimate."""
    k = int(max(15, min(101, 3 * (ch or 15)))) | 1
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, kernel)
    bg = cv2.medianBlur(bg, 5)
    out = cv2.divide(gray, bg, scale=255)
    return out


def remove_dark_borders(gray: np.ndarray, dark_level: int = 70) -> np.ndarray:
    """Whiten near-black regions that touch the image edge and run along it (scanner lid
    shadows, the table under a photographed page). Merely shaded paper is left alone:
    only pixels darker than ``dark_level`` count, and a region must span > 50% of the
    side it touches while staying within 20% of the image from that side."""
    dark = np.where(gray < dark_level, 255, 0).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    h, w = gray.shape[:2]
    out = gray.copy()
    for i in range(1, n):
        x, y, cw, chh, area = (int(v) for v in stats[i])
        if area < 0.005 * h * w:
            continue
        left, top = x == 0, y == 0
        right, bottom = x + cw >= w, y + chh >= h
        vertical_band = (left or right) and chh > 0.5 * h and cw < 0.2 * w
        horizontal_band = (top or bottom) and cw > 0.5 * w and chh < 0.2 * h
        if vertical_band or horizontal_band:
            out[labels == i] = 255
    return out


def find_document_quad(gray: np.ndarray) -> np.ndarray | None:
    """Corners (4x2, TL/TR/BR/BL) of a page photographed on a darker background, or None."""
    h, w = gray.shape[:2]
    scale = 800 / max(h, w) if max(h, w) > 800 else 1.0
    small = cv2.resize(gray, None, fx=scale, fy=scale) if scale != 1.0 else gray
    blur = cv2.GaussianBlur(small, (5, 5), 0)
    edges = cv2.Canny(blur, 50, 150)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    area_img = small.shape[0] * small.shape[1]
    for c in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        peri = cv2.arcLength(c, True)
        approx = cv2.approxPolyDP(c, 0.02 * peri, True)
        area = cv2.contourArea(approx)
        if len(approx) == 4 and cv2.isContourConvex(approx) and 0.25 < area / area_img < 0.95:
            pts = approx.reshape(4, 2).astype(np.float64) / scale
            s, d = pts.sum(axis=1), np.diff(pts, axis=1).ravel()
            return np.array(
                [pts[np.argmin(s)], pts[np.argmin(d)], pts[np.argmax(s)], pts[np.argmax(d)]]
            )
    return None


def warp_quad(gray: np.ndarray, quad: np.ndarray) -> tuple[np.ndarray, Homography]:
    tl, tr, br, bl = quad
    width = int(max(np.linalg.norm(br - bl), np.linalg.norm(tr - tl)))
    height = int(max(np.linalg.norm(tr - br), np.linalg.norm(tl - bl)))
    dst = np.array([[0, 0], [width, 0], [width, height], [0, height]], np.float32)
    m = cv2.getPerspectiveTransform(quad.astype(np.float32), dst)
    out = cv2.warpPerspective(gray, m, (width, height), flags=cv2.INTER_CUBIC, borderValue=255)
    return out, m.astype(np.float64)


def denoise(gray: np.ndarray, strength: float = 10.0) -> np.ndarray:
    search = 21 if gray.size <= 12_000_000 else 11
    return cv2.fastNlMeansDenoising(gray, None, strength, 7, search)


def clahe(gray: np.ndarray, clip: float = 2.0) -> np.ndarray:
    return cv2.createCLAHE(clipLimit=clip, tileGridSize=(8, 8)).apply(gray)


def sauvola(gray: np.ndarray, window: int = 31, k: float = 0.2, r: float = 128.0) -> np.ndarray:
    """Sauvola local threshold: T = m * (1 + k * (s / r - 1)). Returns 0/255 uint8
    (text black on white)."""
    window = max(3, int(window) | 1)
    g = gray.astype(np.float32)
    mean = cv2.boxFilter(g, cv2.CV_32F, (window, window), borderType=cv2.BORDER_REPLICATE)
    sq = cv2.boxFilter(g * g, cv2.CV_32F, (window, window), borderType=cv2.BORDER_REPLICATE)
    std = np.sqrt(np.maximum(sq - mean * mean, 0.0))
    thresh = mean * (1.0 + k * (std / r - 1.0))
    return np.where(g > thresh, 255, 0).astype(np.uint8)
