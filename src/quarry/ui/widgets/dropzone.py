"""Drop zone: drag files/folders in, or click to add files.

A dashed ``border_in`` frame, radius 16, with no fill; on drag-over the border turns
``text_1`` (it behaves like a focused input).
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QMimeData, Qt, Signal
from PySide6.QtGui import QDragEnterEvent, QDragLeaveEvent, QDropEvent, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QFrame, QLabel, QWidget

from quarry.ui.app_state import bind_icon
from quarry.ui.theme import restyle
from quarry.ui.widgets.common import button, hbox, label, vbox


def paths_from_mime(mime: QMimeData) -> list[Path]:
    out: list[Path] = []
    if mime.hasUrls():
        for url in mime.urls():
            if url.isLocalFile():
                out.append(Path(url.toLocalFile()))
    return out


class DropZone(QFrame):
    """``role=dropzone``; toggles ``active`` while a valid drag hovers."""

    pathsDropped = Signal(list)  # noqa: N815  list[Path]
    imageDropped = Signal(object)  # noqa: N815  QImage
    addFilesRequested = Signal()  # noqa: N815
    addFolderRequested = Signal()  # noqa: N815

    def __init__(self, extensions: frozenset[str], parent: QWidget | None = None,
                 compact: bool = False) -> None:
        super().__init__(parent)
        self.extensions = extensions
        self.setProperty("role", "dropzone")
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName("Drop zone")
        self.setAccessibleDescription(
            "Drop images, PDFs or folders here. Press Enter to choose files.")
        self.setMinimumHeight(150 if compact else 200)
        lay = vbox(self, (24, 28, 24, 28), 6)
        lay.addStretch(1)
        self.glyph = QLabel()
        self.glyph.setAlignment(Qt.AlignmentFlag.AlignCenter)
        bind_icon(self.glyph, "import", "text_muted", 24,
                  setter=lambda ic: self.glyph.setPixmap(ic.pixmap(24, 24)))
        lay.addWidget(self.glyph)
        lay.addSpacing(4)
        self.title = label("Drop images, PDFs or folders", "title")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(self.title)
        common = [e for e in (".png", ".jpg", ".tiff", ".webp", ".bmp", ".pdf")
                  if e in extensions]
        kinds = ", ".join(e.lstrip(".").upper() for e in common)
        self.hint = label(f"{kinds} · or paste an image from the clipboard", "body")
        self.hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hint.setWordWrap(True)
        lay.addWidget(self.hint)
        lay.addSpacing(10)
        row = hbox(spacing=8)
        row.addStretch(1)
        self.add_files = button("Add files…", on_click=self.addFilesRequested.emit,
                                accessible="Add files")
        self.add_folder = button("Add folder…", on_click=self.addFolderRequested.emit,
                                 accessible="Add folder")
        row.addWidget(self.add_files)
        row.addWidget(self.add_folder)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)
        self._default_title = self.title.text()

    # -- drag & drop ------------------------------------------------------------------------
    def _accepts(self, mime: QMimeData) -> int:
        """Number of acceptable entries (folders count as one each)."""
        if mime.hasImage() and not mime.hasUrls():
            return 1
        n = 0
        for p in paths_from_mime(mime):
            if p.is_dir() or p.suffix.lower() in self.extensions:
                n += 1
        return n

    def set_active(self, on: bool, count: int = 0) -> None:
        restyle(self, active=on)
        if on:
            self.title.setText(f"Release to add {count} item{'s' if count != 1 else ''}")
            restyle(self.title, tone="accent")
        else:
            self.title.setText(self._default_title)
            restyle(self.title, tone="")

    def dragEnterEvent(self, e: QDragEnterEvent) -> None:  # noqa: N802
        n = self._accepts(e.mimeData())
        if n:
            e.acceptProposedAction()
            self.set_active(True, n)
        else:
            e.ignore()

    def dragMoveEvent(self, e: object) -> None:  # noqa: N802
        e.acceptProposedAction()  # type: ignore[attr-defined]

    def dragLeaveEvent(self, e: QDragLeaveEvent) -> None:  # noqa: N802
        self.set_active(False)
        super().dragLeaveEvent(e)

    def dropEvent(self, e: QDropEvent) -> None:  # noqa: N802
        self.set_active(False)
        self.handle_mime(e.mimeData())
        e.acceptProposedAction()

    def handle_mime(self, mime: QMimeData) -> bool:
        paths = [p for p in paths_from_mime(mime)
                 if p.is_dir() or p.suffix.lower() in self.extensions]
        if paths:
            self.pathsDropped.emit(paths)
            return True
        if mime.hasImage():
            img = mime.imageData()
            if img is not None:
                self.imageDropped.emit(img)
                return True
        return False

    # -- click / keyboard -------------------------------------------------------------------
    def mouseReleaseEvent(self, e: QMouseEvent) -> None:  # noqa: N802
        if e.button() == Qt.MouseButton.LeftButton:
            self.addFilesRequested.emit()
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e: QKeyEvent) -> None:  # noqa: N802
        if e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.addFilesRequested.emit()
            return
        super().keyPressEvent(e)
