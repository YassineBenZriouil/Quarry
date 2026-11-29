"""FlipClock-style dialogs: a ``surface_2`` card (radius 16) over a scrim.

Bold title, a small bordered close × at the top right, content, and a footer with
Cancel (secondary) and the one primary action on the right. The window is
frameless and translucent so the card can draw its own rounded corners; while it is
open the parent window is dimmed with the theme's scrim (dark 60 %, light 25 %).
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QLineEdit,
    QPushButton,
    QWidget,
)

from quarry.ui.theme import current_theme, get_theme
from quarry.ui.widgets.common import button, hbox, kbd, label, tool_button, vbox


class _Scrim(QWidget):
    """Dims the parent window while a sheet is open; clicks are swallowed."""

    def __init__(self, host: QWidget) -> None:
        super().__init__(host)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, False)
        self.setGeometry(host.rect())

    def paintEvent(self, _e: object) -> None:  # noqa: N802
        h = get_theme(current_theme()).palette.scrim.lstrip("#")
        c = QColor("#" + h[:6])
        c.setAlpha(int(h[6:8], 16) if len(h) == 8 else 150)
        p = QPainter(self)
        p.fillRect(self.rect(), c)
        p.end()


class Sheet(QDialog):
    """Base dialog. Add content to ``self.body`` and buttons to ``self.footer``."""

    def __init__(self, parent: QWidget | None, title: str, *, width: int = 480,
                 closable: bool = True) -> None:
        super().__init__(parent)
        self.setObjectName("Sheet")
        self.setWindowTitle(title)
        self.setAccessibleName(title)
        self.setModal(True)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._scrim: _Scrim | None = None
        outer = vbox(self)
        self.frame = QFrame()
        self.frame.setObjectName("SheetFrame")
        outer.addWidget(self.frame)
        lay = vbox(self.frame, (24, 20, 24, 24), 16)
        head = hbox(spacing=12)
        self.title = label(title, "heading")
        self.title.setWordWrap(True)
        head.addWidget(self.title, 1)
        if closable:
            self.close_btn = tool_button("close", "Close", on_click=self.reject)
            self.close_btn.setProperty("variant", "secondary")
            self.close_btn.setProperty("btnSize", "sm")
            head.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignTop)
        lay.addLayout(head)
        self.body = vbox(spacing=16)
        lay.addLayout(self.body, 1)
        self.footer = hbox(spacing=8)
        self.footer_wrap = QWidget()
        self.footer_wrap.setLayout(self.footer)
        lay.addSpacing(4)
        lay.addWidget(self.footer_wrap)
        self.frame.setMinimumWidth(width)

    # ---------------------------------------------------------------- footer helpers
    def add_cancel(self, text: str = "Cancel") -> QPushButton:
        b = button(text, on_click=self.reject)
        self.footer.addWidget(b)
        return b

    def add_primary(self, text: str, on_click: Callable[[], object] | None = None,
                    variant: str = "primary") -> QPushButton:
        b = button(text, variant=variant, on_click=on_click or self.accept)
        b.setDefault(True)
        b.setAutoDefault(True)
        self.footer.addWidget(b)
        return b

    # ---------------------------------------------------------------- placement / scrim
    def _host(self) -> QWidget | None:
        p = self.parentWidget()
        return p.window() if p is not None else None

    def showEvent(self, e: object) -> None:  # noqa: N802
        super().showEvent(e)  # type: ignore[arg-type]
        host = self._host()
        self.adjustSize()
        if host is not None:
            if self._scrim is None:
                self._scrim = _Scrim(host)
            self._scrim.setGeometry(host.rect())
            self._scrim.show()
            self._scrim.raise_()
            c = host.mapToGlobal(host.rect().center())
            self.move(c - QPoint(self.width() // 2, self.height() // 2))
        else:
            screen = QApplication.primaryScreen()
            if screen is not None:
                g = screen.availableGeometry()
                self.move(g.center() - QPoint(self.width() // 2, self.height() // 2))

    def done(self, r: int) -> None:
        if self._scrim is not None:
            with contextlib.suppress(RuntimeError):
                self._scrim.hide()
                self._scrim.deleteLater()
            self._scrim = None
        super().done(r)


def confirm(parent: QWidget | None, title: str, text: str, detail: str = "",
            action: str = "Delete", danger: bool = True) -> bool:
    """A confirm sheet. Destructive actions use the outlined danger button."""
    dlg = Sheet(parent, title, width=420)
    dlg.body.addWidget(label(text, "value", wrap=True))
    if detail:
        dlg.body.addWidget(label(detail, "body", wrap=True))
    dlg.footer.addStretch(1)
    cancel = dlg.add_cancel()
    cancel.setDefault(True)
    dlg.add_primary(action, variant="danger" if danger else "primary").setDefault(False)
    cancel.setFocus()
    return dlg.exec() == QDialog.DialogCode.Accepted


def ask_text(parent: QWidget | None, title: str, prompt: str, text: str = "",
             action: str = "Save") -> tuple[str, bool]:
    """A one-field sheet (replaces QInputDialog)."""
    dlg = Sheet(parent, title, width=420)
    edit = QLineEdit(text)
    edit.setAccessibleName(prompt)
    lb = label(prompt, "label")
    lb.setBuddy(edit)
    dlg.body.addWidget(lb)
    dlg.body.addWidget(edit)
    dlg.footer.addStretch(1)
    dlg.add_cancel()
    dlg.add_primary(action)
    edit.setFocus()
    edit.selectAll()
    ok = dlg.exec() == QDialog.DialogCode.Accepted
    return edit.text(), ok


def info_rows(parent: QWidget | None, title: str, rows: list[tuple[str, str]], *,
              intro: str = "", keys: bool = False, footer_text: str = "",
              width: int = 460) -> Sheet:
    """A read-only sheet of label/value rows (FlipClock About / "How to use")."""
    from quarry.ui.widgets.common import ResultRow, divider

    dlg = Sheet(parent, title, width=width)
    if intro:
        dlg.body.addWidget(label(intro, "value", wrap=True))
        dlg.body.addWidget(divider())
    box = vbox(spacing=10)
    for a, b in rows:
        box.addWidget(ResultRow(a, kbd(b) if keys and b else b))
    dlg.body.addLayout(box)
    if footer_text:
        dlg.body.addWidget(label(footer_text, "caption", wrap=True))
    dlg.footer.addStretch(1)
    dlg.add_primary("Done")
    return dlg
