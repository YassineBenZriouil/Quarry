"""The OCR engine contract.

An engine turns one page image into a list of :class:`~quarry.core.models.Block`
in reading order, with coordinates in that image's pixels and confidences in 0..1.

Rules for implementers (``tesseract.py``, ``rapidocr.py``, ``trocr.py``):

* Import heavy backends (``pytesseract``, ``rapidocr_onnxruntime``, ``transformers``,
  ``torch``) **lazily** inside methods, so importing the module is always cheap and
  never fails. ``is_available()`` must not raise; return False instead.
* ``recognize()`` must not mutate its input array and must be safe to call from a
  worker thread. If the backend is not thread-safe, guard it with an internal lock.
* Drop words/lines below ``options.min_confidence`` (when confidence is known).
* Raise :class:`EngineUnavailableError` from ``recognize()`` if the backend is missing.
* Never touch the network. Models must come from the wheel or ``settings.models_dir()``.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any, ClassVar

if TYPE_CHECKING:
    import numpy as np

    from quarry.core.models import Block


class EngineUnavailableError(RuntimeError):
    """The engine's backend (binary, wheel or model) is not installed/usable."""


class EngineNotFoundError(KeyError):
    """No engine is registered under the requested name."""


class PageLayout(StrEnum):
    """Layout hint; engines map it to their own knob (e.g. Tesseract ``--psm``)."""

    AUTO = "auto"  # full page segmentation (tesseract psm 3)
    SINGLE_COLUMN = "single_column"  # psm 4
    SINGLE_BLOCK = "single_block"  # psm 6
    SINGLE_LINE = "single_line"  # psm 7
    SPARSE = "sparse"  # psm 11: find as much text as possible, no order


@dataclass(slots=True)
class OcrOptions:
    languages: list[str] = field(default_factory=lambda: ["eng"])  # tesseract codes
    layout: PageLayout = PageLayout.AUTO
    psm: int | None = None  # explicit tesseract psm override; wins over ``layout``
    handwriting: bool = False  # hint: prefer/enable handwriting recognition
    dpi: int = 300  # resolution of the image passed to recognize()
    min_confidence: float = 0.0  # 0..1; drop results below this
    extra: dict[str, Any] = field(default_factory=dict)  # engine-specific passthrough

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["layout"] = self.layout.value
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> OcrOptions:
        try:
            layout = PageLayout(d.get("layout", "auto"))
        except ValueError:
            layout = PageLayout.AUTO
        return cls(
            languages=list(d.get("languages") or ["eng"]),
            layout=layout,
            psm=d.get("psm"),
            handwriting=bool(d.get("handwriting", False)),
            dpi=int(d.get("dpi", 300)),
            min_confidence=float(d.get("min_confidence", 0.0)),
            extra=dict(d.get("extra", {})),
        )


class OcrEngine(ABC):
    """Base class for all OCR engines. Subclasses set the three class attributes."""

    name: ClassVar[str]  # registry key, e.g. "tesseract"
    display_name: ClassVar[str]  # human label, e.g. "Tesseract 5 (LSTM)"
    supports_handwriting: ClassVar[bool] = False

    @abstractmethod
    def is_available(self) -> bool:
        """True if the backend can run right now. Cheap-ish, may cache, never raises."""

    @abstractmethod
    def available_languages(self) -> list[str]:
        """Language codes this engine can use (Tesseract-style codes, e.g. ``eng``, ``fra``)."""

    @abstractmethod
    def recognize(self, image: np.ndarray, options: OcrOptions) -> list[Block]:
        """OCR one page. ``image`` is uint8 BGR (HxWx3) or grayscale (HxW)."""

    def unavailable_reason(self) -> str | None:
        """Short human-readable reason when ``is_available()`` is False (for the UI)."""
        return None

    def version(self) -> str | None:
        return None

    def __repr__(self) -> str:
        return f"<{type(self).__name__} name={getattr(self, 'name', '?')!r}>"
