"""Background thumbnail rendering with a small in-memory LRU cache."""

from __future__ import annotations

import contextlib
from collections import OrderedDict
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QImage, QPixmap

from quarry.ui.services import Services
from quarry.ui.workers import run_task

Key = tuple[str, int, int]


class ThumbnailCache(QObject):
    ready = Signal(object, QPixmap)  # key, pixmap

    def __init__(self, services: Services, capacity: int = 400,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.services = services
        self.capacity = capacity
        self._cache: OrderedDict[Key, QPixmap] = OrderedDict()
        self._pending: dict[Key, list[Callable[[QPixmap], None]]] = {}

    def get(self, path: Path | str, page: int = 0, size: int = 160,
            callback: Callable[[QPixmap], None] | None = None,
            doc_id: str | None = None) -> QPixmap | None:
        """Cached pixmap now, or None and ``callback(pixmap)`` later. With ``doc_id`` the
        library's stored thumbnail is tried first (works when the original moved)."""
        key = (f"doc:{doc_id}" if doc_id else str(path), page, size)
        pm = self._cache.get(key)
        if pm is not None:
            self._cache.move_to_end(key)
            return pm
        waiters = self._pending.get(key)
        if waiters is not None:
            if callback:
                waiters.append(callback)
            return None
        self._pending[key] = [callback] if callback else []
        svc = self.services

        def work() -> QImage:
            img = svc.library_thumbnail(doc_id, page) if doc_id else QImage()
            if img.isNull():
                img = svc.render_page(Path(path), page, size * 2)
            if img.isNull():
                return img
            return img.scaled(size * 2, size * 2, Qt.AspectRatioMode.KeepAspectRatio,
                              Qt.TransformationMode.SmoothTransformation)

        run_task(work, lambda img: self._done(key, img), lambda _e: self._done(key, QImage()))
        return None

    def _done(self, key: Key, img: QImage) -> None:
        pm = QPixmap.fromImage(img) if not img.isNull() else QPixmap()
        if not pm.isNull():
            pm.setDevicePixelRatio(2.0)
            self._cache[key] = pm
            while len(self._cache) > self.capacity:
                self._cache.popitem(last=False)
        for cb in self._pending.pop(key, []):
            with contextlib.suppress(RuntimeError):  # receiver deleted
                cb(pm)
        self.ready.emit(key, pm)

    def invalidate(self, path: str | None = None) -> None:
        if path is None:
            self._cache.clear()
            return
        for k in [k for k in self._cache if k[0] == path]:
            del self._cache[k]
