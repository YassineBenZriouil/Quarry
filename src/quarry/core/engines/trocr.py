"""TrOCR handwriting engine (optional ``quarry[handwriting]`` extra: transformers + torch).

Pipeline: segment text lines with OpenCV (horizontal projection profile on a binarized
image, :func:`segment_lines`), then run ``microsoft/trocr-base-handwritten`` on each line
crop. TrOCR is a line recognizer, so results are line-level (words get proportional
boxes) and every Line/Word is flagged ``handwritten=True``.

Models are loaded **only** from ``settings.models_dir() / "trocr-base-handwritten"``
(a ``save_pretrained`` folder). Nothing is downloaded unless the user enabled
``Settings.extra["allow_model_downloads"] = True``; then the first use fetches the model
from the Hugging Face Hub once and saves it into the models folder. See
:func:`model_dir` / :func:`download_model`.
"""

from __future__ import annotations

import importlib.util
import math
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar

from quarry.core.engines.base import EngineUnavailableError, OcrEngine, OcrOptions
from quarry.core.models import BBox, Block, Line, Word

if TYPE_CHECKING:
    import numpy as np

__all__ = [
    "TrOcrEngine",
    "MODEL_ID",
    "model_dir",
    "downloads_allowed",
    "download_model",
    "segment_lines",
]

MODEL_ID = "microsoft/trocr-base-handwritten"
MODEL_FOLDER = "trocr-base-handwritten"
DOWNLOAD_SETTING = "allow_model_downloads"  # key in Settings.extra
_BATCH = 8


def model_dir() -> Path:
    """Folder the TrOCR model is loaded from (``<models_dir>/trocr-base-handwritten``)."""
    from quarry.core import settings

    return settings.models_dir() / MODEL_FOLDER


def _model_present(path: Path) -> bool:
    return (path / "config.json").is_file() and any(
        (path / f).is_file() for f in ("model.safetensors", "pytorch_model.bin")
    )


def downloads_allowed() -> bool:
    """True if the user opted in to model downloads (``Settings.extra[...]``)."""
    try:
        from quarry.core import settings

        return bool(settings.load().extra.get(DOWNLOAD_SETTING, False))
    except Exception:
        return False


def _backend_missing() -> str | None:
    missing = [m for m in ("torch", "transformers") if importlib.util.find_spec(m) is None]
    if missing:
        return (
            "Handwriting recognition needs the optional 'handwriting' extra "
            f"({', '.join(missing)} not installed): pip install 'quarry[handwriting]'. "
            "Not available on Intel Macs."
        )
    return None


def download_model(target: Path | None = None) -> Path:
    """Fetch :data:`MODEL_ID` from the Hugging Face Hub into ``target`` (default
    :func:`model_dir`). Call only after the user explicitly asked for it."""
    reason = _backend_missing()
    if reason:
        raise EngineUnavailableError(reason)
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel

    target = target or model_dir()
    target.mkdir(parents=True, exist_ok=True)
    cache = target.parent / ".hf-cache"
    processor = TrOCRProcessor.from_pretrained(MODEL_ID, cache_dir=str(cache))
    model = VisionEncoderDecoderModel.from_pretrained(MODEL_ID, cache_dir=str(cache))
    processor.save_pretrained(str(target))
    model.save_pretrained(str(target))
    return target


# --------------------------------------------------------------------------- segmentation


def segment_lines(image: np.ndarray, min_height: int = 8, pad: int = 4) -> list[BBox]:
    """Find text-line bands with a horizontal projection profile.

    The image is binarized (Otsu, ink = white), lightly dilated horizontally so strokes in
    a line connect, and rows whose ink exceeds 2% of the busiest row are text rows.
    Consecutive text rows form a band; bands thinner than ``min_height`` are noise.
    Returns line boxes (with ``pad`` pixels margin) top to bottom, each trimmed to its
    horizontal ink extent.
    """
    import cv2
    import numpy as np

    gray = image if image.ndim == 2 else cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape[:2]
    if h == 0 or w == 0:
        return []
    _, ink = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    if ink.mean() > 127:  # light text on dark background: Otsu picked the background
        ink = 255 - ink
    ink = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    profile = (ink > 0).sum(axis=1).astype(np.float64)
    if profile.max() <= 0:
        return []
    rows = profile > max(1.0, 0.02 * profile.max())
    bands: list[tuple[int, int]] = []
    start = None
    for y, on in enumerate(rows):
        if on and start is None:
            start = y
        elif not on and start is not None:
            bands.append((start, y))
            start = None
    if start is not None:
        bands.append((start, h))
    # merge bands separated by tiny gaps (dots of i/j, accents)
    merged: list[tuple[int, int]] = []
    for b in bands:
        if merged and b[0] - merged[-1][1] <= 2:
            merged[-1] = (merged[-1][0], b[1])
        else:
            merged.append(b)
    out: list[BBox] = []
    for y0, y1 in merged:
        if y1 - y0 < min_height:
            continue
        cols = np.where((ink[y0:y1] > 0).any(axis=0))[0]
        if cols.size == 0:
            continue
        out.append(
            BBox(
                max(0, int(cols[0]) - pad),
                max(0, y0 - pad),
                min(w, int(cols[-1]) + 1 + pad),
                min(h, y1 + pad),
            )
        )
    return out


# --------------------------------------------------------------------------- engine


class TrOcrEngine(OcrEngine):
    """Handwritten text via TrOCR. Unavailable unless the extra *and* the model are present."""

    name: ClassVar[str] = "trocr"
    display_name: ClassVar[str] = "TrOCR (handwriting)"
    supports_handwriting: ClassVar[bool] = True

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._processor: Any = None
        self._model: Any = None
        self._error: str | None = None

    def unavailable_reason(self) -> str | None:
        if self._error:
            return self._error
        reason = _backend_missing()
        if reason:
            return reason
        if not _model_present(model_dir()) and not downloads_allowed():
            return (
                f"TrOCR model not found in {model_dir()}. Enable model downloads in Settings "
                f"or copy a saved '{MODEL_ID}' model there."
            )
        return None

    def is_available(self) -> bool:
        try:
            return self.unavailable_reason() is None
        except Exception:
            return False

    def available_languages(self) -> list[str]:
        """The handwritten checkpoint is English-only."""
        return ["eng"] if self.is_available() else []

    def version(self) -> str | None:
        try:
            import importlib.metadata

            return f"transformers {importlib.metadata.version('transformers')}"
        except Exception:
            return None

    def _load(self) -> tuple[Any, Any]:
        with self._lock:
            if self._model is not None:
                return self._processor, self._model
            reason = self.unavailable_reason()
            if reason:
                raise EngineUnavailableError(reason)
            path = model_dir()
            try:
                if not _model_present(path):
                    download_model(path)  # only reachable when downloads are allowed
                from transformers import TrOCRProcessor, VisionEncoderDecoderModel

                processor = TrOCRProcessor.from_pretrained(str(path), local_files_only=True)
                model = VisionEncoderDecoderModel.from_pretrained(str(path), local_files_only=True)
                model.eval()
            except EngineUnavailableError:
                raise
            except Exception as exc:
                self._error = f"TrOCR failed to load: {type(exc).__name__}: {exc}"
                raise EngineUnavailableError(self._error) from exc
            self._processor, self._model = processor, model
            return processor, model

    def recognize(self, image: np.ndarray, options: OcrOptions) -> list[Block]:
        """Segment lines, recognize each with TrOCR, cluster into Blocks."""
        import cv2

        processor, model = self._load()
        boxes = segment_lines(image)
        if not boxes:
            return []
        rgb = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB if image.ndim == 2 else cv2.COLOR_BGR2RGB)
        crops = [rgb[int(b.y0) : int(b.y1), int(b.x0) : int(b.x1)] for b in boxes]
        texts: list[str] = []
        confs: list[float | None] = []
        with self._lock:  # torch modules are not guaranteed re-entrant across threads
            for i in range(0, len(crops), _BATCH):
                t, c = self._run_batch(processor, model, crops[i : i + _BATCH], options)
                texts += t
                confs += c
        lines: list[Line] = []
        for box, text, conf in zip(boxes, texts, confs, strict=True):
            text = " ".join(text.split())
            if not text or (conf is not None and conf < options.min_confidence):
                continue
            words = _proportional_words(box, text, conf)
            lines.append(Line(text, box, conf, words, handwritten=True))
        from quarry.core.engines.rapidocr import cluster_lines

        return cluster_lines(lines)

    @staticmethod
    def _run_batch(
        processor: Any, model: Any, crops: list[np.ndarray], options: OcrOptions
    ) -> tuple[list[str], list[float | None]]:
        import torch
        from PIL import Image

        pil = [Image.fromarray(c) for c in crops]
        pixel_values = processor(images=pil, return_tensors="pt").pixel_values
        with torch.inference_mode():
            out = model.generate(
                pixel_values,
                max_new_tokens=int(options.extra.get("max_new_tokens", 96)),
                num_beams=int(options.extra.get("num_beams", 1)),
                output_scores=True,
                return_dict_in_generate=True,
            )
        texts = processor.batch_decode(out.sequences, skip_special_tokens=True)
        confs: list[float | None] = [None] * len(texts)
        try:
            scores = model.compute_transition_scores(
                out.sequences, out.scores, normalize_logits=True
            )
            for i, row in enumerate(scores):
                vals = [float(v) for v in row if math.isfinite(float(v))]
                if vals:
                    confs[i] = float(math.exp(sum(vals) / len(vals)))
        except Exception:
            pass
        return list(texts), confs


def _proportional_words(box: BBox, text: str, conf: float | None) -> list[Word]:
    tokens = text.split()
    total = sum(len(t) for t in tokens) + max(0, len(tokens) - 1)
    if not tokens or total <= 0:
        return []
    per = box.width / total
    x = box.x0
    words = []
    for t in tokens:
        words.append(Word(t, BBox(x, box.y0, x + per * len(t), box.y1), conf, handwritten=True))
        x += per * (len(t) + 1)
    return words
