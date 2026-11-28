"""macOS "open document" events (Dock drops, Finder "Open With", double-click).

Qt delivers them to the QApplication as ``QEvent.FileOpen``. They can arrive before the
main window exists (launch by opening a file), so paths are buffered until
:meth:`FileOpenFilter.set_target` is called. On Windows/Linux these events never occur;
files come in through ``argv`` instead.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QObject
from PySide6.QtGui import QFileOpenEvent

__all__ = ["FileOpenFilter", "install_file_open_filter"]


class FileOpenFilter(QObject):
    """Application event filter turning ``FileOpen`` events into ``add_paths`` calls."""

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.pending: list[Path] = []
        self._target: Callable[[list[Path]], object] | None = None

    def set_target(self, add_paths: Callable[[list[Path]], object]) -> None:
        """Route paths to ``add_paths`` (e.g. ``MainWindow.add_paths``) and flush."""
        self._target = add_paths
        self.flush()

    def flush(self) -> None:
        if self._target is None or not self.pending:
            return
        paths, self.pending = self.pending, []
        self._target(paths)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:  # noqa: N802 - Qt API
        if event.type() == QEvent.Type.FileOpen and isinstance(event, QFileOpenEvent):
            name = event.file() or event.url().toLocalFile()
            if name:
                self.pending.append(Path(name))
                self.flush()
            return True
        return super().eventFilter(watched, event)


def install_file_open_filter(app: QObject) -> FileOpenFilter:
    """Install (once) and return the filter on ``app``."""
    f = app.findChild(FileOpenFilter)
    if not isinstance(f, FileOpenFilter):
        f = FileOpenFilter(app)
    app.installEventFilter(f)  # re-installing the same filter does not duplicate it
    return f
