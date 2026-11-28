"""Shared view chrome: the per-view top toolbar with global search."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from quarry.core import platform
from quarry.ui.app_state import bind_icon
from quarry.ui.widgets.common import hbox, label, tool_button, vbox

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow


def palette_shortcut_label() -> str:
    return "⌘K" if platform.IS_MAC else "Ctrl+K"


class SearchPill(QPushButton):
    """Looks like a search field; opens the command palette."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("SearchPill")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.IBeamCursor)
        self.setAccessibleName("Search library and actions")
        self.setToolTip(f"Search library and actions ({palette_shortcut_label()})")
        bind_icon(self, "search", "text_muted", 16)
        self.setIconSize(QSize(16, 16))
        self.setText(f"  Search library and actions        {palette_shortcut_label()}")
        self.setMinimumWidth(260)


class ViewToolbar(QWidget):
    def __init__(self, win: MainWindow, title: str, subtitle: str = "",
                 parent: QWidget | None = None, search: bool = True) -> None:
        super().__init__(parent)
        self.win = win
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("role", "toolbar")
        lay = hbox(self, (20, 6, 12, 6), 8)
        self.leading = hbox(spacing=4)
        lay.addLayout(self.leading)
        self.title = label(title, "title")
        self.title.setAccessibleName(title)
        lay.addWidget(self.title)
        self.subtitle = label(subtitle, "muted")
        lay.addWidget(self.subtitle)
        lay.addStretch(1)
        self.actions: QHBoxLayout = hbox(spacing=6)
        lay.addLayout(self.actions)
        if search:
            lay.addSpacing(6)
            self.search = SearchPill()
            self.search.clicked.connect(win.open_palette)
            lay.addWidget(self.search)
        self.theme_btn = tool_button("moon", "Switch light/dark theme",
                                     on_click=win.toggle_theme)
        win.register_theme_button(self.theme_btn)
        lay.addWidget(self.theme_btn)

    def set_title(self, title: str, subtitle: str | None = None) -> None:
        self.title.setText(title)
        if subtitle is not None:
            self.subtitle.setText(subtitle)

    def add_action(self, w: QWidget) -> None:
        self.actions.addWidget(w)

    def add_leading(self, w: QWidget) -> None:
        self.leading.addWidget(w)


class View(QWidget):
    """Base for main-window pages: a toolbar on top and a body below."""

    nav_key = ""
    title_text = ""

    def __init__(self, win: MainWindow, title: str, subtitle: str = "") -> None:
        super().__init__()
        self.win = win
        self.setAccessibleName(f"{title} view")
        outer = vbox(self)
        self.toolbar = ViewToolbar(win, title, subtitle)
        outer.addWidget(self.toolbar)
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

