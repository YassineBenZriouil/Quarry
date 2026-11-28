"""Cmd/Ctrl+K command palette: fuzzy-filter actions and search the library."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QKeyEvent, QPainter
from PySide6.QtWidgets import QFrame, QLineEdit, QListWidget, QListWidgetItem, QWidget

from quarry.ui import motion
from quarry.ui.app_state import color, themed_icon
from quarry.ui.services import LibraryEntry
from quarry.ui.widgets.common import apply_shadow, label, vbox


@dataclass
class Command:
    title: str
    callback: Callable[[], object]
    icon: str = "chevron-right"
    shortcut: str = ""
    keywords: str = ""


def _score(query: str, text: str) -> int:
    """Subsequence match score; -1 when no match."""
    q, t = query.lower().strip(), text.lower()
    if not q:
        return 0
    if q in t:
        # earlier and word-start matches rank higher
        i = t.index(q)
        return 200 - i + (50 if i == 0 or t[i - 1] in " :/-" else 0)
    words = q.split()
    if all(w in t for w in words):
        return 50
    return -1


class _Backdrop(QWidget):
    clicked = Signal()

    def paintEvent(self, _e: object) -> None:  # noqa: N802
        p = QPainter(self)
        c = QColor(color("scrim")[:7])
        c.setAlpha(50)
        p.fillRect(self.rect(), c)
        p.end()

    def mousePressEvent(self, _e: object) -> None:  # noqa: N802
        self.clicked.emit()


class CommandPalette(QObject):
    openDocument = Signal(str)  # noqa: N815  doc id

    def __init__(self, host: QWidget, search_fn: Callable[[str], list[LibraryEntry]]) -> None:
        super().__init__(host)
        self.host = host
        self.search_fn = search_fn
        self.commands: list[Command] = []
        self.backdrop = _Backdrop(host)
        self.backdrop.hide()
        self.backdrop.clicked.connect(self.close)
        self.panel = QFrame(host)
        self.panel.setObjectName("CommandPalette")
        self.panel.setAccessibleName("Command palette")
        self.panel.hide()
        lay = vbox(self.panel, (0, 0, 0, 8), 0)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Search the library or type a command")
        self.edit.setAccessibleName("Command palette search")
        self.edit.installEventFilter(self)
        lay.addWidget(self.edit)
        self.list = QListWidget()
        self.list.setAccessibleName("Results")
        self.list.setIconSize(QSize(16, 16))
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.itemActivated.connect(self._activate)
        self.list.itemClicked.connect(self._activate)
        lay.addWidget(self.list)
        self.hint = label("↑↓ to move · Enter to open · Esc to close", "caption")
        self.hint.setContentsMargins(14, 6, 14, 0)
        lay.addWidget(self.hint)
        apply_shadow(self.panel, 3)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(120)
        self._timer.timeout.connect(self._refresh)
        self.edit.textChanged.connect(lambda _t: self._timer.start())
        host.installEventFilter(self)

    def set_commands(self, commands: list[Command]) -> None:
        self.commands = commands

    def is_open(self) -> bool:
        return self.panel.isVisible()

    def open(self, text: str = "") -> None:
        self._geometry()
        self.backdrop.show()
        self.backdrop.raise_()
        self.panel.raise_()
        self.edit.setText(text)
        self._refresh()
        motion.fade_in(self.panel, "fast")
        self.edit.setFocus()
        self.edit.selectAll()

    def close(self) -> None:
        self.panel.hide()
        self.backdrop.hide()

    def _geometry(self) -> None:
        h = self.host
        self.backdrop.setGeometry(h.rect())
        w = min(620, h.width() - 48)
        self.panel.setGeometry((h.width() - w) // 2, 72, w, min(440, h.height() - 120))

    def eventFilter(self, obj: QObject, e: QEvent) -> bool:  # noqa: N802
        if obj is self.host and e.type() == QEvent.Type.Resize and self.is_open():
            self._geometry()
        if obj is self.edit and e.type() == QEvent.Type.KeyPress:
            ke: QKeyEvent = e  # type: ignore[assignment]
            k = ke.key()
            if k == Qt.Key.Key_Escape:
                self.close()
                return True
            if k in (Qt.Key.Key_Down, Qt.Key.Key_Up):
                self._move(1 if k == Qt.Key.Key_Down else -1)
                return True
            if k in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                it = self.list.currentItem()
                if it is not None:
                    self._activate(it)
                return True
        return False

    def _move(self, d: int) -> None:
        n = self.list.count()
        if not n:
            return
        r = self.list.currentRow()
        for _ in range(n):
            r = (r + d) % n
            it = self.list.item(r)
            if it.flags() & Qt.ItemFlag.ItemIsSelectable:
                self.list.setCurrentRow(r)
                return

    def _header(self, text: str) -> None:
        it = QListWidgetItem(text)
        it.setFlags(Qt.ItemFlag.NoItemFlags)
        f = it.font()
        f.setBold(True)
        f.setPixelSize(11)
        it.setFont(f)
        it.setForeground(QColor(color("text_muted")))
        self.list.addItem(it)

    def _refresh(self) -> None:
        q = self.edit.text().strip()
        self.list.clear()
        scored = [(c, _score(q, c.title + " " + c.keywords)) for c in self.commands]
        cmds = [c for c, s in sorted(scored, key=lambda x: -x[1]) if s >= 0][:8]
        if cmds:
            self._header("Actions")
            for c in cmds:
                text = c.title + (f"    {c.shortcut}" if c.shortcut else "")
                it = QListWidgetItem(themed_icon(c.icon, "text_muted", 16), text)
                it.setData(Qt.ItemDataRole.UserRole, ("cmd", c))
                it.setToolTip(c.title)
                self.list.addItem(it)
        if q:
            try:
                docs = self.search_fn(q)[:8]
            except Exception:
                docs = []
            if docs:
                self._header("Library")
                for d in docs:
                    snippet = (d.snippet or "").replace("<b>", "").replace("</b>", "")
                    text = d.title + (f"  —  {snippet[:70]}" if snippet else "")
                    icon = "pdf" if d.kind == "pdf" else "image"
                    it = QListWidgetItem(themed_icon(icon, "text_muted", 16), text)
                    it.setData(Qt.ItemDataRole.UserRole, ("doc", d.doc_id))
                    self.list.addItem(it)
        if not self.list.count():
            self._header("No matches. Try fewer words.")
        if self.list.currentRow() < 0:
            self._move(1)

    def _activate(self, it: QListWidgetItem) -> None:
        data = it.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        kind, payload = data
        self.close()
        if kind == "cmd":
            payload.callback()
        else:
            self.openDocument.emit(payload)
