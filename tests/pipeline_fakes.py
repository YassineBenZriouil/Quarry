"""Fake stage modules (ingest/enhance/layout/extract/export) and a fake OCR engine, so the
pipeline and CLI can be tested without depending on the other agents' implementations.

Fake input files are small UTF-8 text files, e.g. ``pages=3`` or ``pages=2 textlayer``;
content containing ``BROKEN`` makes ``load`` raise. Install with :func:`install_fakes`.
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
import threading
import types
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import pytest

from quarry.core.engines import registry
from quarry.core.engines.base import OcrEngine, OcrOptions
from quarry.core.models import (
    BBox,
    Block,
    DocumentKind,
    Entity,
    EntityKind,
    Line,
    PageImage,
    Table,
    TableCell,
    Word,
)
from quarry.core.pipeline_types import PdfMode

EXTS = frozenset({".png", ".jpg", ".pdf"})
PAGE_W, PAGE_H = 200, 100


def write_fake(path: Path, content: str = "pages=1") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _spec_of(path: Path) -> tuple[int, bool, bool]:
    text = path.read_text(encoding="utf-8")
    m = re.search(r"pages=(\d+)", text)
    return (int(m.group(1)) if m else 1, "textlayer" in text, "BROKEN" in text)


# ------------------------------------------------------------------ ingest


def make_ingest() -> types.ModuleType:
    mod = types.ModuleType("quarry.core.ingest")
    mod.SUPPORTED_EXTENSIONS = EXTS  # type: ignore[attr-defined]
    mod.load_calls = []  # type: ignore[attr-defined]

    def discover(inputs: list[Path], recursive: bool = False) -> list[Path]:
        out: set[Path] = set()
        for p in inputs:
            p = Path(p)
            if p.is_dir():
                it = p.rglob("*") if recursive else p.iterdir()
                out.update(f for f in it if f.is_file() and f.suffix.lower() in EXTS)
            elif p.suffix.lower() in EXTS:
                out.add(p)
        return sorted(out)

    def detect_kind(path: Path) -> DocumentKind:
        return DocumentKind.PDF if Path(path).suffix.lower() == ".pdf" else DocumentKind.IMAGE

    def page_count(path: Path) -> int:
        return _spec_of(Path(path))[0]

    def sha256_file(path: Path) -> str:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()

    def load(path: Path, pdf_mode: PdfMode = PdfMode.AUTO, dpi: int = 300, cancel=None):
        path = Path(path)
        mod.load_calls.append(path)  # type: ignore[attr-defined]
        n, text_layer, broken = _spec_of(path)
        if broken:
            raise ValueError(f"cannot decode {path.name}")
        kind = detect_kind(path)
        for i in range(n):
            if cancel is not None:
                cancel.raise_if_cancelled()
            img = np.full((PAGE_H, PAGE_W, 3), 255, np.uint8)
            cv2.rectangle(img, (0, PAGE_H - 20), (20, PAGE_H - 1), (0, 0, 0), -1)
            layer = None
            if kind == DocumentKind.PDF and text_layer and pdf_mode != PdfMode.OCR:
                w = Word(f"layer{i}", BBox(1, 2, 30, 12))
                layer = [Block.from_lines([Line.from_words([w])])]
            yield PageImage(
                index=i,
                image=img,
                dpi=dpi,
                source_path=str(path),
                kind=kind,
                page_count=n,
                text_layer=layer,
            )

    for fn in (discover, detect_kind, page_count, sha256_file, load):
        setattr(mod, fn.__name__, fn)
    return mod


# ------------------------------------------------------------------ enhance


@dataclass
class FakeReport:
    steps: list[str] = field(default_factory=list)
    skew_deg: float = 0.0
    rotation: int = 0
    scale: float = 1.0


def make_enhance(rotation: int = 0, scale: float = 1.0) -> types.ModuleType:
    mod = types.ModuleType("quarry.core.enhance")
    mod.calls = 0  # type: ignore[attr-defined]

    def apply_with_report(image: np.ndarray, options: Any):
        mod.calls += 1  # type: ignore[attr-defined]
        out = image
        if rotation == 90:
            out = cv2.rotate(out, cv2.ROTATE_90_CLOCKWISE)
        elif rotation == 180:
            out = cv2.rotate(out, cv2.ROTATE_180)
        elif rotation == 270:
            out = cv2.rotate(out, cv2.ROTATE_90_COUNTERCLOCKWISE)
        if scale != 1.0:
            out = cv2.resize(out, None, fx=scale, fy=scale, interpolation=cv2.INTER_NEAREST)
        return out, FakeReport(["fake"], 0.0, rotation, scale)

    def apply(image: np.ndarray, options: Any) -> np.ndarray:
        return apply_with_report(image, options)[0]

    mod.apply_with_report = apply_with_report  # type: ignore[attr-defined]
    mod.apply = apply  # type: ignore[attr-defined]
    return mod


# ------------------------------------------------------------------ layout / extract / export


def make_order() -> types.ModuleType:
    mod = types.ModuleType("quarry.core.layout.order")

    def sort_blocks(blocks: list[Block], page_width: int) -> list[Block]:
        return sorted(blocks, key=lambda b: (b.bbox.y0, b.bbox.x0) if b.bbox else (0, 0))

    mod.sort_blocks = sort_blocks  # type: ignore[attr-defined]
    return mod


def make_tables() -> types.ModuleType:
    mod = types.ModuleType("quarry.core.layout.tables")

    def detect(image: np.ndarray, blocks: list[Block]) -> list[Table]:
        h, w = image.shape[:2]
        cell = TableCell(0, 0, "cell", BBox(0, 0, w / 2, h / 2))
        return [Table(1, 1, [cell], BBox(0, 0, w / 2, h / 2), 0.9, "fake")]

    mod.detect = detect  # type: ignore[attr-defined]
    return mod


def make_extract() -> types.ModuleType:
    mod = types.ModuleType("quarry.core.extract")

    def entities(document) -> list[Entity]:
        out = []
        for p in document.pages:
            for m in re.finditer(r"\S+@\S+", p.text):
                out.append(Entity(EntityKind.EMAIL, m.group(0), m.group(0).lower(), page=p.index))
        return out

    mod.entities = entities  # type: ignore[attr-defined]
    return mod


def make_export() -> types.ModuleType:
    mod = types.ModuleType("quarry.core.export")
    mod.calls = []  # type: ignore[attr-defined]

    def write_many(results, target) -> list[Path]:
        mod.calls.append((list(results), target))  # type: ignore[attr-defined]
        if target.options.get("fail"):
            raise OSError("disk full")
        if target.options.get("single_file"):
            out = Path(target.path)
            out.parent.mkdir(parents=True, exist_ok=True)
            payload = [r.document.name for r in results]
            out.write_text(json.dumps(payload), encoding="utf-8")
            return [out]
        Path(target.path).mkdir(parents=True, exist_ok=True)
        paths = []
        for r in results:
            out = Path(target.path) / (Path(r.document.source_path).stem + target.format.extension)
            out.write_text(r.text, encoding="utf-8")
            paths.append(out)
        return paths

    mod.write_many = write_many  # type: ignore[attr-defined]
    return mod


# ------------------------------------------------------------------ engine


class FakeEngine(OcrEngine):
    """Returns one block at the top-left of the OCR image: ``(0, 0, w/10, h/5)``."""

    name = "fake"
    display_name = "Fake OCR"
    supports_handwriting = False

    def __init__(self, text: str = "hello world@example.com", delay: float = 0.0) -> None:
        self.text = text
        self.delay = delay
        self.calls = 0
        self.threads: set[int] = set()
        self.last_options: OcrOptions | None = None
        self._lock = threading.Lock()

    def is_available(self) -> bool:
        return True

    def available_languages(self) -> list[str]:
        return ["eng", "fra"]

    def recognize(self, image: np.ndarray, options: OcrOptions) -> list[Block]:
        import time

        with self._lock:
            self.calls += 1
            self.threads.add(threading.get_ident())
            self.last_options = options
        if self.delay:
            time.sleep(self.delay)
        h, w = image.shape[:2]
        words = [Word(t, BBox(0, 0, w / 10, h / 5), 0.9) for t in self.text.split()]
        return [Block.from_lines([Line.from_words(words)])]


class UnavailableEngine(FakeEngine):
    name = "broken"

    def is_available(self) -> bool:
        return False

    def unavailable_reason(self) -> str | None:
        return "not installed"


@dataclass
class Fakes:
    ingest: types.ModuleType
    enhance: types.ModuleType
    order: types.ModuleType
    tables: types.ModuleType
    extract: types.ModuleType
    export: types.ModuleType
    engine: FakeEngine


def install_fakes(
    monkeypatch: pytest.MonkeyPatch,
    *,
    rotation: int = 0,
    scale: float = 1.0,
    engine: FakeEngine | None = None,
) -> Fakes:
    """Install all fake stages into ``sys.modules`` and register the fake engine as
    ``fake`` (and make "auto" pick it)."""
    fakes = Fakes(
        ingest=make_ingest(),
        enhance=make_enhance(rotation, scale),
        order=make_order(),
        tables=make_tables(),
        extract=make_extract(),
        export=make_export(),
        engine=engine or FakeEngine(),
    )
    monkeypatch.setitem(sys.modules, "quarry.core.ingest", fakes.ingest)
    monkeypatch.setitem(sys.modules, "quarry.core.enhance", fakes.enhance)
    monkeypatch.setitem(sys.modules, "quarry.core.layout.order", fakes.order)
    monkeypatch.setitem(sys.modules, "quarry.core.layout.tables", fakes.tables)
    monkeypatch.setitem(sys.modules, "quarry.core.extract", fakes.extract)
    monkeypatch.setitem(sys.modules, "quarry.core.export", fakes.export)
    registry.register("fake", fakes.engine)
    monkeypatch.setattr(registry, "AUTO_PREFERENCE", ["fake"])
    monkeypatch.setattr(registry, "HANDWRITING_PREFERENCE", [])
    from quarry.core import pipeline

    pipeline.RESULT_CACHE.clear()
    return fakes


def uninstall_engine() -> None:
    registry.unregister("fake")
    registry.unregister("broken")
