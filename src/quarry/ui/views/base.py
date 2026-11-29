"""Shared page chrome: LTB ``ToolPanel``.

Each view is a page: a 32 px bold headline (−0.04em) at LTB's 48 px top and 40 px
horizontal padding, an optional one-line subtitle in ``text_4`` below it, and an
actions slot on the right. Content sits below in cards, left-aligned, optionally
capped at a reading width (LTB ``panel`` 400 / ``panelWide`` 560; Quarry's wider
workspaces use larger caps or none).
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from quarry.core import platform
from quarry.ui.theme import SPACING
from quarry.ui.widgets.common import hbox, label, vbox

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow

PAD_X = SPACING.panel_padding_x  # 40
PAD_TOP = SPACING.panel_padding_top  # 48
HEAD_GAP = 32  # LTB heading mb-8


def palette_shortcut_label() -> str:
    return "⌘K" if platform.IS_MAC else "Ctrl K"


class PageHeader(QWidget):
    """Headline + subtitle on the left, actions on the right (LTB ToolPanel)."""

    def __init__(self, win: MainWindow, title: str, subtitle: str = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.win = win
        self.setObjectName("PageHeader")
        lay = hbox(self, (PAD_X, PAD_TOP, PAD_X, HEAD_GAP), 12)
        self.leading = hbox(spacing=4)
        lay.addLayout(self.leading)
        col = vbox(spacing=6)
        self._full_title = title
        self.title = label(title, "headline")
        self.title.setAccessibleName(title)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.title.setMinimumWidth(120)
        col.addWidget(self.title)
        self.subtitle = label(subtitle, "body")
        self.subtitle.setVisible(bool(subtitle))
        col.addWidget(self.subtitle)
        lay.addLayout(col, 1)
        self.actions: QHBoxLayout = hbox(spacing=8)
        lay.addLayout(self.actions)
        lay.setAlignment(self.actions, Qt.AlignmentFlag.AlignTop)
        lay.setAlignment(self.leading, Qt.AlignmentFlag.AlignTop)

    def set_title(self, title: str, subtitle: str | None = None) -> None:
        self._full_title = title
        self.title.setAccessibleName(title)
        self.title.setToolTip(title)
        self._elide()
        if subtitle is not None:
            self.set_subtitle(subtitle)

    def set_subtitle(self, text: str) -> None:
        self.subtitle.setText(text)
        self.subtitle.setVisible(bool(text))

    def full_title(self) -> str:
        return self._full_title

    def _elide(self) -> None:
        w = max(60, self.title.width())
        self.title.setText(self.title.fontMetrics().elidedText(
            self._full_title, Qt.TextElideMode.ElideMiddle, w))

    def resizeEvent(self, e: object) -> None:  # noqa: N802
        super().resizeEvent(e)  # type: ignore[arg-type]
        self._elide()

    def add_action(self, w: QWidget) -> None:
        self.actions.addWidget(w)

    def add_leading(self, w: QWidget) -> None:
        self.leading.addWidget(w)


# Older name kept for code that still refers to the per-view toolbar.
ViewToolbar = PageHeader


def scroll_column(max_width: int | None = None, margins: tuple[int, int, int, int] = (
        PAD_X, 0, PAD_X, PAD_X), spacing: int = 16) -> tuple[QScrollArea, QVBoxLayout, QWidget]:
    """A vertically scrolling, left-aligned content column (LTB ``panel``)."""
    scroll = QScrollArea()
    scroll.setObjectName("ViewScroll")
    scroll.setWidgetResizable(True)
    scroll.setFrameShape(QFrame.Shape.NoFrame)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    outer = QWidget()
    row = hbox(outer, margins, 0)
    content = QWidget()
    if max_width:
        content.setMaximumWidth(max_width)
    col = vbox(content, (0, 0, 0, 0), spacing)
    if max_width:
        content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        row.addWidget(content, 1)
        row.addStretch(0)  # left-aligned: the spacer takes what the capped column leaves
    else:
        row.addWidget(content, 1)
    scroll.setWidget(outer)
    return scroll, col, content


class View(QWidget):
    """Base for main-window pages: a page header on top and a body below."""

    nav_key = ""
    title_text = ""

    def __init__(self, win: MainWindow, title: str, subtitle: str = "") -> None:
        super().__init__()
        self.win = win
        self.setAccessibleName(f"{title} view")
        outer = vbox(self)
        self.header = PageHeader(win, title, subtitle)
        self.toolbar = self.header  # compatibility alias
        outer.addWidget(self.header)
        self.body = QWidget()
        self.body_layout = vbox(self.body)
        outer.addWidget(self.body, 1)

    def shortcut(self, seq: str, fn: object) -> None:
        """A shortcut active while this view (or a child) has focus."""
        from PySide6.QtGui import QKeySequence, QShortcut

        sc = QShortcut(QKeySequence(seq), self)
        sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        sc.activated.connect(fn)  # type: ignore[arg-type]

    def on_shown(self) -> None:
        """Called when the view becomes current."""

    def focus_target(self) -> QWidget | None:
        return None
