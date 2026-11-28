"""Raster image reading: Pillow first (EXIF orientation, multi-page TIFF, odd modes),
OpenCV ``imdecode`` as a fallback. Files are read into memory first, so no file handle
stays open (Windows can then move/delete the file) and non-ASCII paths always work."""

from __future__ import annotations

import io
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from quarry.core.ingest.errors import CorruptFileError

__all__ = ["IMAGE_EXTENSIONS", "TIFF_EXTENSIONS", "frame_count", "iter_frames", "to_bgr8"]

TIFF_EXTENSIONS: frozenset[str] = frozenset({".tif", ".tiff"})
IMAGE_EXTENSIONS: frozenset[str] = frozenset(
    {
        ".png",
        ".jpg",
        ".jpeg",
        ".jpe",
        ".jfif",
        ".bmp",
        ".dib",
        ".webp",
        ".gif",
        ".pbm",
        ".pgm",
        ".ppm",
        ".pnm",
        *TIFF_EXTENSIONS,
    }
)

_MIN_DPI, _MAX_DPI = 100, 2400


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        raise
    except OSError as exc:
        raise CorruptFileError(path, f"cannot read file: {exc}") from exc


def to_bgr8(arr: np.ndarray) -> np.ndarray:
    """Convert any OpenCV-style array (8/16-bit/float, 1/2/3/4 channels) to uint8 BGR.

    Alpha is composited onto white (transparent scans become white paper, not black).
    """
    a = np.asarray(arr)
    if a.dtype != np.uint8:
        a = a.astype(np.float64)
        hi = float(a.max()) if a.size else 0.0
        if hi <= 1.0 and a.dtype.kind == "f":
            a = a * 255.0
        elif hi > 255.0:
            a = a / (257.0 if hi <= 65535.0 else hi / 255.0)
        a = np.clip(a, 0, 255).astype(np.uint8)
    if a.ndim == 2:
        return cv2.cvtColor(a, cv2.COLOR_GRAY2BGR)
    ch = a.shape[2]
    if ch == 1:
        return cv2.cvtColor(a[:, :, 0], cv2.COLOR_GRAY2BGR)
    if ch == 2:  # gray + alpha
        gray, alpha = a[:, :, 0].astype(np.float32), a[:, :, 1:2].astype(np.float32) / 255.0
        out = gray[:, :, None] * alpha + 255.0 * (1.0 - alpha)
        return cv2.cvtColor(out.astype(np.uint8)[:, :, 0], cv2.COLOR_GRAY2BGR)
    if ch == 4:
        bgr, alpha = a[:, :, :3].astype(np.float32), a[:, :, 3:4].astype(np.float32) / 255.0
        return (bgr * alpha + 255.0 * (1.0 - alpha)).astype(np.uint8)
    return np.ascontiguousarray(a[:, :, :3])


def _pil_to_bgr(img: Any) -> np.ndarray:
    mode = img.mode
    if mode in ("I;16", "I;16L", "I;16B", "I;16N", "I", "F"):
        return to_bgr8(np.asarray(img))
    if mode == "1":
        img = img.convert("L")
        mode = "L"
    if mode in ("RGBA", "LA", "PA", "P", "La", "RGBa") or "transparency" in img.info:
        img = img.convert("RGBA")
        return to_bgr8(cv2.cvtColor(np.asarray(img), cv2.COLOR_RGBA2BGRA))
    if mode == "L":
        return to_bgr8(np.asarray(img))
    if mode != "RGB":
        img = img.convert("RGB")
    return cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2BGR)


def _dpi_of(info: dict[str, Any]) -> float | None:
    dpi = info.get("dpi")
    try:
        x = float(dpi[0]) if isinstance(dpi, tuple | list) else float(dpi)
    except (TypeError, ValueError, IndexError):
        return None
    return x if _MIN_DPI <= x <= _MAX_DPI else None


def frame_count(path: Path) -> int:
    """Number of frames/pages in an image file (multi-page TIFF > 1, everything else 1)."""
    from PIL import Image

    data = _read_bytes(path)
    try:
        with Image.open(io.BytesIO(data)) as im:
            return (
                max(1, int(getattr(im, "n_frames", 1)))
                if path.suffix.lower() in (TIFF_EXTENSIONS)
                else 1
            )
    except Exception:
        arr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        if arr is None:
            raise CorruptFileError(path, "not a readable image") from None
        return 1


def iter_frames(path: Path) -> Iterator[tuple[np.ndarray, dict[str, Any]]]:
    """Yield ``(bgr_uint8_image, metadata)`` for every frame (TIFF pages) of ``path``.

    Metadata: ``format``, ``mode``, ``dpi`` (from the file, or None if absent/implausible),
    ``exif_orientation`` (1..8, already applied), ``frame``. Non-TIFF animated formats
    (GIF/WebP) yield only their first frame.
    """
    from PIL import Image, ImageOps, UnidentifiedImageError

    data = _read_bytes(path)
    multi = path.suffix.lower() in TIFF_EXTENSIONS
    try:
        im = Image.open(io.BytesIO(data))
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as exc:
        if isinstance(exc, Image.DecompressionBombError):
            raise CorruptFileError(path, f"image is too large to process safely: {exc}") from exc
        arr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        if arr is None:
            raise CorruptFileError(
                path, "not a readable image (unknown or damaged format)"
            ) from exc
        yield (
            to_bgr8(arr),
            {
                "format": path.suffix.lstrip(".").upper(),
                "dpi": None,
                "exif_orientation": 1,
                "frame": 0,
                "mode": str(arr.dtype),
            },
        )
        return
    with im:
        n = max(1, int(getattr(im, "n_frames", 1))) if multi else 1
        for i in range(n):
            try:
                if i:
                    im.seek(i)
                orientation = 1
                try:
                    orientation = int(im.getexif().get(0x0112, 1) or 1)
                except Exception:
                    orientation = 1
                frame = ImageOps.exif_transpose(im) if orientation != 1 else im
                frame.load()
                bgr = _pil_to_bgr(frame)
            except Exception as exc:
                bgr = _cv2_fallback(data) if i == 0 else None
                if bgr is None:
                    raise CorruptFileError(path, f"frame {i + 1} is damaged: {exc}") from exc
                orientation = 1
            yield (
                bgr,
                {
                    "format": im.format or path.suffix.lstrip(".").upper(),
                    "mode": im.mode,
                    "dpi": _dpi_of(im.info),
                    "exif_orientation": orientation,
                    "frame": i,
                },
            )


def _cv2_fallback(data: bytes) -> np.ndarray | None:
    arr = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
    return None if arr is None else to_bgr8(arr)
