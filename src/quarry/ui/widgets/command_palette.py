"""⌘K / Ctrl+K command palette (LTB ``CommandPalette``): filter actions, search the library.

A 520 px ``surface_1`` panel (``border_main``, radius 16) at 12 % from the top over
the scrim. The input row is 52 px with a search glyph and an ``esc`` key hint; rows
are 44 px, radius 8, with uppercase section labels. The active row gets the
``active`` fill and a ``text_1`` label; shortcuts sit on the right. It appears
instantly (no entrance animation).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import (
    QEvent,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    QRect,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QFont, QKeyEvent, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from quarry.ui.app_state import bind_icon, color, themed_icon
from quarry.ui.services import LibraryEntry
from quarry.ui.theme import current_theme, get_theme, ui_font
from quarry.ui.widgets.common import hbox, kbd, vbox

ROLE_KIND = Qt.ItemDataRole.UserRole
ROLE_SHORTCUT = Qt.ItemDataRole.UserRole + 1
ROLE_ICON = Qt.ItemDataRole.UserRole + 2
ROLE_DETAIL = Qt.ItemDataRole.UserRole + 3
ROLE_HEADER = Qt.ItemDataRole.UserRole + 4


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
        h = get_theme(current_theme()).palette.scrim.lstrip("#")
        c = QColor("#" + h[:6])
        c.setAlpha(int(h[6:8], 16) if len(h) == 8 else 150)
        p = QPainter(self)
        p.fillRect(self.rect(), c)
        p.end()

    def mousePressEvent(self, _e: object) -> None:  # noqa: N802
        self.clicked.emit()


class _RowDelegate(QStyledItemDelegate):
    ROW_H = 44
    HEAD_H = 30

    def sizeHint(self, option: QStyleOptionViewItem,  # noqa: N802
                 index: QModelIndex | QPersistentModelIndex) -> QSize:
        h = self.HEAD_H if index.data(ROLE_HEADER) else self.ROW_H
        return QSize(option.rect.width(), h)

    def paint(self, p: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex | QPersistentModelIndex) -> None:
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = option.rect
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        if index.data(ROLE_HEADER):
            f = QFont(ui_font(10))
            f.setWeight(QFont.Weight.DemiBold)
            f.setCapitalization(QFont.Capitalization.AllUppercase)
            f.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
            p.setFont(f)
            p.setPen(QColor(color("text_4")))
            p.drawText(r.adjusted(12, 8, -12, 0), Qt.AlignmentFlag.AlignLeft
                       | Qt.AlignmentFlag.AlignVCenter, text)
            p.restore()
            return
        active = bool(option.state & QStyle.StateFlag.State_Selected)
        if active:
            path = QPainterPath()
            path.addRoundedRect(r.adjusted(0, 0, 0, 0), 8, 8)
            p.fillPath(path, QColor(color("active")))
        x = r.x() + 12
        icon_name = index.data(ROLE_ICON)
        if icon_name:
            ic = themed_icon(str(icon_name), "text" if active else "text_5", 16)
            ic.paint(p, x, r.center().y() - 8, 16, 16)
            x += 28
        right = r.right() - 12
        shortcut = str(index.data(ROLE_SHORTCUT) or "")
        if shortcut:
            f = QFont(ui_font(12))
            p.setFont(f)
            w = p.fontMetrics().horizontalAdvance(shortcut)
            p.setPen(QColor(color("text_4")))
            p.drawText(QRect(right - w, r.y(), w, r.height()), Qt.AlignmentFlag.AlignVCenter,
                       shortcut)
            right -= w + 16
        f = QFont(ui_font(14))
        f.setWeight(QFont.Weight.Medium if active else QFont.Weight.Normal)
        p.setFont(f)
        fm = p.fontMetrics()
        detail = str(index.data(ROLE_DETAIL) or "")
        title_w = min(fm.horizontalAdvance(text), right - x)
        p.setPen(QColor(color("text" if active else "text_2")))
        p.drawText(QRect(x, r.y(), title_w, r.height()), Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(text, Qt.TextElideMode.ElideRight, title_w))
        if detail and right - x - title_w > 40:
            f = QFont(ui_font(12))
            p.setFont(f)
            dx = x + title_w + 12
            dw = right - dx
            p.setPen(QColor(color("text_4")))
            p.drawText(QRect(dx, r.y(), dw, r.height()), Qt.AlignmentFlag.AlignVCenter,
                       p.fontMetrics().elidedText(detail, Qt.TextElideMode.ElideRight, dw))
        p.restore()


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
        lay = vbox(self.panel, (1, 1, 1, 1), 0)
        row_frame = QFrame()
        row_frame.setObjectName("PaletteInputRow")
        row = hbox(row_frame, (16, 0, 12, 0), 10)
        glyph = QLabel()
        bind_icon(glyph, "search", "text_5", 16, setter=lambda ic: glyph.setPixmap(ic.pixmap(16)))
        row.addWidget(glyph)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText("Search the library or type a command…")
        self.edit.setAccessibleName("Command palette search")
        self.edit.installEventFilter(self)
        row.addWidget(self.edit, 1)
        self.esc = kbd("esc")
        self.esc.setToolTip("Close (Esc)")
        row.addWidget(self.esc)
        lay.addWidget(row_frame)
        self.list = QListWidget()
        self.list.setAccessibleName("Results")
        self.list.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.list.setItemDelegate(_RowDelegate(self.list))
        self.list.setUniformItemSizes(False)
        self.list.itemActivated.connect(self._activate)
        self.list.itemClicked.connect(self._activate)
        self.list.setContentsMargins(0, 0, 0, 0)
        self.list.setViewportMargins(0, 0, 0, 0)
        self.list.setSpacing(0)
        lw = QWidget()
        ll = vbox(lw, (8, 8, 8, 8))
        ll.addWidget(self.list)
        lay.addWidget(lw, 1)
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
        self.panel.show()
        self.panel.raise_()
        self.edit.setText(text)
        self._refresh()
        self.edit.setFocus()
        if text:
            self.edit.end(False)
        else:
            self.edit.selectAll()

    def close(self) -> None:
        self.panel.hide()
        self.backdrop.hide()

    def _geometry(self) -> None:
        h = self.host
        self.backdrop.setGeometry(h.rect())
        w = min(520, h.width() - 32)
        top = int(h.height() * 0.12)
        self.panel.setGeometry((h.width() - w) // 2, top, w,
                               min(560, int(h.height() * 0.76), h.height() - top - 16))
        if self.list.count():
            self._fit_height()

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
        it.setData(ROLE_HEADER, True)
        self.list.addItem(it)

    def _refresh(self) -> None:
        q = self.edit.text().strip()
        self.list.clear()
        scored = [(c, _score(q, c.title + " " + c.keywords)) for c in self.commands]
        cmds = [c for c, s in sorted(scored, key=lambda x: -x[1]) if s >= 0][:8]
        if q:
            try:
                docs = self.search_fn(q)[:8]
            except Exception:
                docs = []
            if docs:
                self._header("Library")
                for d in docs:
                    snippet = (d.snippet or "").replace("<b>", "").replace("</b>", "")
                    it = QListWidgetItem(d.title)
                    it.setData(ROLE_KIND, ("doc", d.doc_id))
                    it.setData(ROLE_ICON, "pdf" if d.kind == "pdf" else "image")
                    it.setData(ROLE_DETAIL, " ".join(snippet.split())[:120])
                    it.setToolTip(d.source_path)
                    self.list.addItem(it)
        if cmds:
            self._header("Actions")
            for c in cmds:
                it = QListWidgetItem(c.title)
                it.setData(ROLE_KIND, ("cmd", c))
                it.setData(ROLE_ICON, c.icon)
                it.setData(ROLE_SHORTCUT, c.shortcut)
                it.setToolTip(c.title)
                self.list.addItem(it)
        if not self.list.count():
            self._header("No matches. Try fewer words.")
        if self.list.currentRow() < 0:
            self._move(1)
        self._fit_height()

    def _fit_height(self) -> None:
        """Grow to the content like LTB's palette (max 560 px / 76 % of the window)."""
        if not self.panel.isVisible() and not self.panel.geometry().isValid():
            return
        rows = sum(_RowDelegate.HEAD_H if self.list.item(i).data(ROLE_HEADER)
                   else _RowDelegate.ROW_H for i in range(self.list.count()))
        h = self.host.height()
        top = self.panel.y()
        want = 52 + 16 + rows + 4
        self.panel.resize(self.panel.width(), max(120, min(want, 560, int(h * 0.76),
                                                            h - top - 16)))

    def _activate(self, it: QListWidgetItem) -> None:
        data = it.data(ROLE_KIND)
        if not data:
            return
        kind, payload = data
        self.close()
        if kind == "cmd":
            payload.callback()
        else:
            self.openDocument.emit(payload)
