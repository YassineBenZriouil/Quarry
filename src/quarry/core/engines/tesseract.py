"""Tesseract 5 engine (external binary).

Tesseract is driven through its command line directly (``subprocess`` with an argument
list) rather than through ``pytesseract``: pytesseract builds its own Popen kwargs and
writes temp files, while Quarry must pass :func:`quarry.core.platform.subprocess_kwargs`
to every subprocess (``CREATE_NO_WINDOW`` on Windows) and never relies on ``PATH``. The
image is piped to ``tesseract stdin stdout ...`` as PNG bytes, so no temp files are
created and non-ASCII paths never reach the binary.

Besides the :class:`~quarry.core.engines.base.OcrEngine` API the engine offers helpers
used by other stages:

* :meth:`TesseractEngine.detect_orientation` — 0/90/180/270 via OSD (+ OCR fallback)
* :meth:`TesseractEngine.render_searchable_pdf` — one-page PDF (image + invisible text)
* :meth:`TesseractEngine.render_hocr` — hOCR (XHTML) bytes
"""

from __future__ import annotations

import os
import re
import subprocess
import threading
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, ClassVar

from quarry.core import platform
from quarry.core.engines.base import EngineUnavailableError, OcrEngine, OcrOptions, PageLayout
from quarry.core.engines.languages import (
    NON_TEXT_MODELS,
    LanguageNotInstalledError,
    join_languages,
    parse_languages,
)
from quarry.core.models import BBox, Block, Line, Word

if TYPE_CHECKING:
    import numpy as np

__all__ = ["TesseractEngine", "TesseractError", "PSM_FOR_LAYOUT", "parse_tsv"]

PSM_FOR_LAYOUT: dict[PageLayout, int] = {
    PageLayout.AUTO: 3,
    PageLayout.SINGLE_COLUMN: 4,
    PageLayout.SINGLE_BLOCK: 6,
    PageLayout.SINGLE_LINE: 7,
    PageLayout.SPARSE: 11,
}

DEFAULT_TIMEOUT_S = 300.0


class TesseractError(RuntimeError):
    """The tesseract process failed (non-zero exit, timeout, unreadable output)."""


def _settings_overrides() -> tuple[str | None, str | None]:
    try:
        from quarry.core import settings

        s = settings.load()
        return s.tesseract_cmd, s.tessdata_dir
    except Exception:
        return None, None


def _encode_png(image: np.ndarray) -> bytes:
    import cv2
    import numpy as np

    img = image
    if img.dtype != np.uint8:
        img = np.clip(img, 0, 255).astype(np.uint8)
    if img.ndim == 3 and img.shape[2] == 4:
        img = cv2.cvtColor(img, cv2.COLOR_BGRA2BGR)
    ok, buf = cv2.imencode(".png", img, [cv2.IMWRITE_PNG_COMPRESSION, 1])
    if not ok:
        raise TesseractError("could not encode image as PNG for tesseract")
    return buf.tobytes()


def parse_tsv(tsv: str, min_confidence: float = 0.0) -> list[Block]:
    """Turn Tesseract TSV output into Blocks (one per paragraph) -> Lines -> Words.

    Rows with ``conf == -1`` (page/block/par/line rows) and empty words are skipped;
    confidences are normalized to 0..1 and words below ``min_confidence`` are dropped.
    Block order follows Tesseract's own reading order.
    """
    lines: dict[tuple[int, int, int, int], list[Word]] = {}
    for row in tsv.splitlines()[1:]:
        cols = row.split("\t", 11)
        if len(cols) < 12 or cols[0] != "5":
            continue
        try:
            conf = float(cols[10])
            page, block, par, line = (int(c) for c in cols[1:5])
            left, top, width, height = (int(c) for c in cols[6:10])
        except ValueError:
            continue
        text = cols[11].strip()
        if conf < 0 or not text:
            continue
        conf01 = max(0.0, min(1.0, conf / 100.0))
        if conf01 < min_confidence:
            continue
        word = Word(text, BBox.from_xywh(left, top, width, height), conf01)
        lines.setdefault((page, block, par, line), []).append(word)

    blocks: list[Block] = []
    current_key: tuple[int, int, int] | None = None
    current: list[Line] = []
    for key, words in lines.items():  # dict preserves TSV (reading) order
        bkey = key[:3]
        if bkey != current_key and current:
            blocks.append(Block.from_lines(current))
            current = []
        current_key = bkey
        current.append(Line.from_words(words))
    if current:
        blocks.append(Block.from_lines(current))
    return blocks


class TesseractEngine(OcrEngine):
    """Tesseract via its CLI. Thread-safe: each call is an independent subprocess."""

    name: ClassVar[str] = "tesseract"
    display_name: ClassVar[str] = "Tesseract 5 (LSTM)"
    supports_handwriting: ClassVar[bool] = False

    def __init__(self, tesseract_cmd: str | None = None, tessdata: str | None = None) -> None:
        """``tesseract_cmd`` / ``tessdata`` override auto-detection and the settings."""
        self._cmd_override = tesseract_cmd
        self._tessdata_override = tessdata
        self._lock = threading.Lock()
        self._resolved = False
        self._cmd: str | None = None
        self._tessdata: str | None = None
        self._version: str | None = None
        self._reason: str | None = None
        self._langs: list[str] | None = None

    # ------------------------------------------------------------------ discovery

    def refresh(self) -> None:
        """Forget the cached binary/version/languages (e.g. after settings changed)."""
        with self._lock:
            self._resolved = False
            self._langs = None

    def _resolve(self) -> None:
        with self._lock:
            if self._resolved:
                return
            cmd_setting, tessdata_setting = _settings_overrides()
            cmd = platform.find_tesseract(self._cmd_override or cmd_setting, use_settings=False)
            self._cmd, self._version, self._tessdata, self._reason = cmd, None, None, None
            if cmd is None:
                self._reason = (
                    "Tesseract was not found. Install it (Windows: UB Mannheim installer; "
                    "macOS: `brew install tesseract`) or set its path in Settings."
                )
            else:
                self._tessdata = platform.tessdata_dir(
                    cmd, override=self._tessdata_override or tessdata_setting
                )
                try:
                    proc = self._run_raw([cmd, "--version"], timeout=20)
                    out = (proc.stdout or b"") + (proc.stderr or b"")
                    m = re.search(rb"tesseract\s+v?(\d+(?:\.\d+)*\S*)", out, re.IGNORECASE)
                    self._version = m.group(1).decode("ascii", "replace") if m else "unknown"
                    major = int(self._version.split(".")[0]) if m else 0
                    if major and major < 4:
                        self._reason = f"Tesseract {self._version} is too old (need 4 or 5)."
                except (OSError, subprocess.SubprocessError) as exc:
                    self._reason = f"Tesseract at {cmd} could not be run: {exc}"
            self._resolved = True

    @property
    def tesseract_cmd(self) -> str | None:
        """Path of the tesseract binary in use, or None."""
        self._resolve()
        return self._cmd

    @property
    def tessdata(self) -> str | None:
        """tessdata folder passed with ``--tessdata-dir`` (None = compiled-in default)."""
        self._resolve()
        return self._tessdata

    def is_available(self) -> bool:
        try:
            self._resolve()
        except Exception:
            return False
        return self._cmd is not None and self._reason is None

    def unavailable_reason(self) -> str | None:
        self._resolve()
        return self._reason

    def version(self) -> str | None:
        self._resolve()
        return self._version

    def _require(self) -> str:
        if not self.is_available():
            raise EngineUnavailableError(self._reason or "Tesseract is not available")
        assert self._cmd is not None
        return self._cmd

    def _tessdata_args(self) -> list[str]:
        return ["--tessdata-dir", self._tessdata] if self._tessdata else []

    # ------------------------------------------------------------------ process

    @staticmethod
    def _run_raw(
        args: Sequence[str], input_bytes: bytes | None = None, timeout: float = DEFAULT_TIMEOUT_S
    ) -> subprocess.CompletedProcess[bytes]:
        env = dict(os.environ)
        # One tesseract per page is our unit of parallelism; OpenMP threads inside each
        # process only oversubscribe the CPU.
        env.setdefault("OMP_THREAD_LIMIT", "1")
        return subprocess.run(  # noqa: S603 - argument list, no shell
            list(args),
            input=input_bytes,
            capture_output=True,
            timeout=timeout,
            check=False,
            env=env,
            **platform.subprocess_kwargs(),  # type: ignore[arg-type]
        )

    def _run(self, args: list[str], image: np.ndarray, timeout: float) -> bytes:
        try:
            proc = self._run_raw(args, _encode_png(image), timeout=timeout)
        except subprocess.TimeoutExpired as exc:
            raise TesseractError(f"tesseract timed out after {timeout:.0f}s") from exc
        except OSError as exc:
            raise EngineUnavailableError(f"could not start tesseract: {exc}") from exc
        if proc.returncode != 0:
            err = (proc.stderr or b"").decode("utf-8", "replace").strip()
            raise TesseractError(f"tesseract failed (exit {proc.returncode}): {err[-500:]}")
        return proc.stdout

    # ------------------------------------------------------------------ languages

    def _installed_models(self) -> list[str]:
        """All installed traineddata names (cached), including ``osd``."""
        with self._lock:
            if self._langs is not None:
                return list(self._langs)
        if not self.is_available():
            return []
        args = [self._require(), *self._tessdata_args(), "--list-langs"]
        try:
            proc = self._run_raw(args, timeout=30)
        except (OSError, subprocess.SubprocessError):
            return []
        out = (proc.stdout or b"").decode("utf-8", "replace").splitlines()
        models = sorted({ln.strip() for ln in out[1:] if ln.strip() and " " not in ln.strip()})
        with self._lock:
            self._langs = models
        return list(models)

    def available_languages(self) -> list[str]:
        """Installed recognition languages (``osd``/``equ`` excluded), sorted."""
        return [m for m in self._installed_models() if m not in NON_TEXT_MODELS]

    def has_osd(self) -> bool:
        """True if ``osd.traineddata`` is installed (needed for orientation detection)."""
        return "osd" in self._installed_models()

    def _lang_arg(self, languages: Sequence[str]) -> str:
        langs = parse_languages(list(languages)) or ["eng"]
        installed = set(self.available_languages())
        if installed:
            missing = [c for c in langs if c not in installed]
            if missing:
                raise LanguageNotInstalledError(missing, self.name)
        return join_languages(langs)

    # ------------------------------------------------------------------ OCR

    @staticmethod
    def psm_for(options: OcrOptions) -> int:
        """``options.psm`` if set, else the psm for ``options.layout``."""
        if options.psm is not None:
            return int(options.psm)
        return PSM_FOR_LAYOUT.get(options.layout, 3)

    def _ocr_args(
        self, languages: Sequence[str], psm: int, dpi: int, extra: dict[str, Any] | None = None
    ) -> list[str]:
        extra = extra or {}
        args = [
            self._require(),
            "stdin",
            "stdout",
            *self._tessdata_args(),
            "-l",
            self._lang_arg(languages),
            "--psm",
            str(psm),
            "--dpi",
            str(max(70, int(dpi or 300))),
        ]
        if extra.get("oem") is not None:
            args += ["--oem", str(int(extra["oem"]))]
        for key, value in dict(extra.get("config", {})).items():
            if re.fullmatch(r"[A-Za-z0-9_]+", str(key)):
                args += ["-c", f"{key}={value}"]
        return args

    def recognize(self, image: np.ndarray, options: OcrOptions) -> list[Block]:
        """OCR ``image``; returns paragraphs as Blocks with word boxes and confidences.

        ``options.extra`` understands ``oem`` (int), ``config`` (dict of ``-c`` variables)
        and ``timeout`` (seconds, default 300). Raises :class:`LanguageNotInstalledError`
        for missing languages and :class:`TesseractError` if the process fails.
        """
        args = self._ocr_args(options.languages, self.psm_for(options), options.dpi, options.extra)
        args += ["-c", "tessedit_create_tsv=1", "-c", "tessedit_create_txt=0"]
        timeout = float(options.extra.get("timeout", DEFAULT_TIMEOUT_S))
        out = self._run(args, image, timeout)
        return parse_tsv(out.decode("utf-8", "replace"), options.min_confidence)

    # ------------------------------------------------------------------ helpers

    def detect_orientation(
        self, image: np.ndarray, *, fallback: bool = True, languages: Sequence[str] = ("eng",)
    ) -> tuple[int, float]:
        """Clockwise rotation (0/90/180/270) that makes the text upright, and a 0..1 confidence.

        Uses Tesseract OSD (``--psm 0``, needs ``osd.traineddata``). OSD refuses images with
        little text ("Too few characters"); then, if ``fallback``, the image is OCRed at the
        four orientations and the most confident reading wins. Returns ``(0, 0.0)`` when
        nothing can be decided. Raises EngineUnavailableError if Tesseract is missing.
        """
        cmd = self._require()
        small = _downscale(image, 2000)
        if self.has_osd():
            args = [cmd, "stdin", "stdout", *self._tessdata_args(), "--psm", "0", "--dpi", "300"]
            try:
                out = self._run(args, small, 60).decode("utf-8", "replace")
                rot = re.search(r"Rotate:\s*(\d+)", out)
                conf = re.search(r"Orientation confidence:\s*([\d.]+)", out)
                if rot:
                    c = float(conf.group(1)) if conf else 0.0
                    if c >= 1.0 or not fallback:
                        return int(rot.group(1)) % 360, min(1.0, c / 10.0)
            except TesseractError:
                pass
        if not fallback:
            return 0, 0.0
        return self._orientation_by_ocr(_downscale(image, 1200), languages)

    def _orientation_by_ocr(self, image: np.ndarray, languages: Sequence[str]) -> tuple[int, float]:
        import cv2

        rotations = {
            0: None,
            90: cv2.ROTATE_90_CLOCKWISE,
            180: cv2.ROTATE_180,
            270: cv2.ROTATE_90_COUNTERCLOCKWISE,
        }
        try:
            lang_arg = self._lang_arg(languages)
        except LanguageNotInstalledError:
            lang_arg = "eng"
        scores: dict[int, float] = {}
        for deg, code in rotations.items():
            img = image if code is None else cv2.rotate(image, code)
            opts = OcrOptions(languages=lang_arg.split("+"), layout=PageLayout.SINGLE_BLOCK)
            try:
                blocks = self.recognize(img, opts)
            except (TesseractError, LanguageNotInstalledError):
                continue
            score = 0.0
            for b in blocks:
                for w in b.words:
                    alnum = sum(ch.isalnum() for ch in w.text)
                    if alnum and w.confidence is not None:
                        score += (w.confidence**2) * alnum
            scores[deg] = score
        if not scores or max(scores.values()) <= 0:
            return 0, 0.0
        ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
        best, best_score = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        return best, max(0.0, min(1.0, (best_score - second) / best_score))

    def render_searchable_pdf(
        self,
        image: np.ndarray,
        languages: Sequence[str] = ("eng",),
        *,
        dpi: int = 300,
        psm: int = 3,
        text_only: bool = False,
    ) -> bytes:
        """One-page PDF of ``image`` with Tesseract's invisible text layer.

        ``dpi`` sets the physical page size (pixels / dpi inches). With ``text_only`` the
        PDF contains only the invisible text (Tesseract ``textonly_pdf``), useful to overlay
        onto an existing page with PyMuPDF ``show_pdf_page``. Needs ``pdf.ttf`` in tessdata
        (shipped with every Tesseract install).
        """
        args = self._ocr_args(languages, psm, dpi)
        args += ["-c", "tessedit_create_pdf=1", "-c", "tessedit_create_txt=0"]
        if text_only:
            args += ["-c", "textonly_pdf=1"]
        out = self._run(args, image, DEFAULT_TIMEOUT_S)
        if not out.startswith(b"%PDF"):
            raise TesseractError("tesseract did not produce a PDF")
        return out

    def render_hocr(
        self,
        image: np.ndarray,
        languages: Sequence[str] = ("eng",),
        *,
        dpi: int = 300,
        psm: int = 3,
    ) -> bytes:
        """hOCR (XHTML, UTF-8) for ``image``, word boxes in image pixels."""
        args = self._ocr_args(languages, psm, dpi)
        args += ["-c", "tessedit_create_hocr=1", "-c", "tessedit_create_txt=0"]
        return self._run(args, image, DEFAULT_TIMEOUT_S)


def _downscale(image: np.ndarray, max_side: int) -> np.ndarray:
    import cv2

    h, w = image.shape[:2]
    m = max(h, w)
    if m <= max_side:
        return image
    f = max_side / m
    return cv2.resize(
        image, (max(1, round(w * f)), max(1, round(h * f))), interpolation=cv2.INTER_AREA
    )
