"""Page thumbnails for the library (PNG bytes, longest side ≤ 256 px)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    import numpy as np

THUMBNAIL_MAX = 256


def make_thumbnail(image: np.ndarray, max_size: int = THUMBNAIL_MAX) -> bytes | None:
    """Downscale a BGR/gray uint8 page image so its longest side is ≤ ``max_size`` and
    encode it as PNG. Returns None if the image is empty or encoding fails."""
    import cv2  # lazy: the library itself must not require OpenCV

    if image is None or image.size == 0:
        return None
    h, w = image.shape[:2]
    scale = min(1.0, max_size / float(max(h, w)))
    if scale < 1.0:
        size = (max(1, round(w * scale)), max(1, round(h * scale)))
        image = cv2.resize(image, size, interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".png", image)
    return buf.tobytes() if ok else None
