"""Left sidebar, LTB ``Sidebar``: wordmark, search with ⌘K pill, grouped navigation.

200 px on ``surface_1`` with a right hairline. Top: the uppercase tracked wordmark
"QUARRY" (goes to Import) and the collapse chevron. A search field whose ⌘K pill
(Ctrl K on Windows/Linux) opens the command palette; typing in it opens the palette
with that text. Nav rows sit in collapsible uppercase groups: EXTRACT (Import,
Queue), LIBRARY (Library, History) and RECENT (recent files). Settings, the theme
toggle and the version are at the bottom. The active row gets the ``active`` fill
and no accent bar. Collapsed, the sidebar is 64 px of icons and group dividers.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QWidget,
)

from quarry import __version__
from quarry.core import platform
from quarry.ui import motion
from quarry.ui.app_state import bind_icon
from quarry.ui.theme import SPACING, current_theme, restyle
from quarry.ui.widgets.common import (
    ICON_ACTIVE,
    ICON_IDLE,
    ClickableFrame,
    hbox,
    label,
    set_tool_icon,
    shortcut_text,
    tool_button,
    vbox,
)

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow

GROUPS: list[tuple[str, list[tuple[str, str, str, str]]]] = [
    ("Extract", [("home", "Import", "import", "Ctrl+1"),
                 ("queue", "Queue", "queue", "Ctrl+2")]),
    ("Library", [("library", "Library", "library", "Ctrl+3"),
                 ("history", "History", "history", "Ctrl+4")]),
]
NAV = [row for _g, rows in GROUPS for row in rows]
RECENT_GROUP = "Recent"
COLLAPSED_W = 64


def kbd_hint() -> str:
    """The palette shortcut as LTB writes it: ⌘K on macOS, "Ctrl K" elsewhere."""
    return "⌘K" if platform.IS_MAC else "Ctrl K"


class NavButton(QPushButton):
    """A 36 px sidebar row: 16 px icon (text_5, text_1 when active) and a 13 px label."""

    def __init__(self, key: str, text: str, icon_name: str, shortcut: str) -> None:
        super().__init__(text)
        self.key, self.full_text, self.icon_name = key, text, icon_name
        self.setProperty("role", "nav")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(16, 16))
        self.setAccessibleName(text)
        self.shortcut_hint = shortcut
        self.setToolTip(f"{text} ({shortcut_text(shortcut)})" if shortcut else text)
        self.toggled.connect(self._tint)
        self._tint(False)
        self.count = QLabel(self)
        self.count.setObjectName("NavCount")
        self.count.hide()

    def _tint(self, on: bool) -> None:
        bind_icon(self, self.icon_name, ICON_ACTIVE if on else ICON_IDLE, 16)

    def set_icon_name(self, name: str) -> None:
        self.icon_name = name
        self._tint(self.isChecked())

    def set_count(self, n: int) -> None:
        self.count.setText(str(n) if n else "")
        self.count.setVisible(bool(n) and bool(self.text()))
        self.setAccessibleName(f"{self.full_text}, {n} active" if n else self.full_text)
        self._place_count()

    def _place_count(self) -> None:
        self.count.adjustSize()
        self.count.move(self.width() - self.count.width() - 12,
                        (self.height() - self.count.height()) // 2)

    def resizeEvent(self, e: object) -> None:  # noqa: N802
        super().resizeEvent(e)  # type: ignore[arg-type]
        self._place_count()

    def set_collapsed(self, on: bool) -> None:
        self.setText("" if on else self.full_text)
        restyle(self, collapsed=on)
        self.count.setVisible(not on and bool(self.count.text()))


class GroupHeader(ClickableFrame):
    """LTB group header: uppercase tracked label and a chevron; toggles its group."""

    def __init__(self, name: str) -> None:
        super().__init__()
        self.name = name
        self.setObjectName("NavGroup")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        lay = hbox(self, (12, 6, 10, 6), 6)
        self.text = label(name, "label")
        lay.addWidget(self.text)
        lay.addStretch(1)
        self.chevron = QLabel()
        lay.addWidget(self.chevron)
        self.set_open(True)

    def set_open(self, on: bool) -> None:
        self.open = on
        bind_icon(self.chevron, "chevron-down" if on else "chevron-right", ICON_IDLE, 12,
                  setter=lambda ic: self.chevron.setPixmap(ic.pixmap(12, 12)))
        state = "expanded" if on else "collapsed"
        self.setAccessibleName(f"{self.name} group, {state}")


class NavGroup(QWidget):
    def __init__(self, sidebar: Sidebar, name: str) -> None:
        super().__init__()
        self.sidebar = sidebar
        self.name = name
        lay = vbox(self, (0, 8, 0, 0), 2)
        self.header = GroupHeader(name)
        self.header.clicked.connect(self.toggle)
        lay.addWidget(self.header)
        self.rule = QFrame()
        self.rule.setObjectName("SidebarDivider")
        self.rule.hide()
        rule_wrap = hbox(spacing=0)
        rule_wrap.setContentsMargins(8, 4, 8, 4)
        rule_wrap.addWidget(self.rule)
        lay.addLayout(rule_wrap)
        self.rows = vbox(spacing=2)
        self.body = QWidget()
        self.body.setLayout(self.rows)
        lay.addWidget(self.body)
        self.open = name not in (sidebar.win.state.ui("sidebar_groups_collapsed") or [])
        self._apply()

    def toggle(self) -> None:
        self.open = not self.open
        closed = set(self.sidebar.win.state.ui("sidebar_groups_collapsed") or [])
        closed.discard(self.name) if self.open else closed.add(self.name)
        self.sidebar.win.state.set_ui("sidebar_groups_collapsed", sorted(closed))
        self._apply()

    def _apply(self) -> None:
        collapsed = self.sidebar.collapsed
        self.header.setVisible(not collapsed)
        self.rule.setVisible(collapsed)
        self.header.set_open(self.open)
        self.body.setVisible(self.open or collapsed)


class Sidebar(QWidget):
    navigate = Signal(str)
    recentClicked = Signal(str)  # noqa: N815

    def __init__(self, win: MainWindow) -> None:
        super().__init__()
        self.win = win
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setProperty("role", "sidebar")
        self.setAccessibleName("Sidebar")
        self.collapsed = False
        lay = vbox(self, (8, 28, 9, 14), 0)

        # header: wordmark + collapse chevron (LTB "LIFE TOOLBOX  ‹")
        top = hbox(spacing=4)
        top.setContentsMargins(12, 0, 0, 0)
        self.title_btn = ClickableFrame()
        self.title_btn.setObjectName("NavGroup")
        self.title_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.title_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.title_btn.setAccessibleName("Quarry, go to Import")
        self.title_btn.setToolTip("Import")
        tl = hbox(self.title_btn, (0, 4, 4, 4))
        self.logo = label("Quarry", "label")
        self.logo.setObjectName("SidebarTitle")
        self.logo.setAccessibleName("Quarry")
        tl.addWidget(self.logo)
        self.title_btn.clicked.connect(lambda: self.navigate.emit("home"))
        top.addWidget(self.title_btn)
        top.addStretch(1)
        self.toggle = tool_button("chevron-left", "Collapse sidebar", shortcut="Ctrl+\\",
                                  on_click=self.toggle_collapsed)
        self.toggle.setProperty("btnSize", "sm")
        top.addWidget(self.toggle)
        self.top = top
        lay.addLayout(top)
        lay.addSpacing(16)

        # search field with the ⌘K pill (LTB)
        self.search = QLineEdit()
        self.search.setProperty("role", "search")
        self.search.setPlaceholderText("Search…")
        self.search.setAccessibleName("Search library and actions")
        self.search.setToolTip(f"Search library and actions ({shortcut_text('Ctrl+K')})")
        self.search.textEdited.connect(self._typed)
        self.search.returnPressed.connect(lambda: self._typed(self.search.text()))
        self.kbd = QPushButton(kbd_hint(), self.search)
        self.kbd.setObjectName("KbdButton")
        self.kbd.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.kbd.setCursor(Qt.CursorShape.PointingHandCursor)
        self.kbd.setAccessibleName("Open command palette")
        self.kbd.setToolTip(f"Open command palette ({shortcut_text('Ctrl+K')})")
        self.kbd.clicked.connect(lambda *_: win.open_palette())
        self.search.setTextMargins(0, 0, 44, 0)
        self.search_wrap = QWidget()
        sw = hbox(self.search_wrap, (4, 0, 4, 0))
        sw.addWidget(self.search)
        lay.addWidget(self.search_wrap)
        lay.addSpacing(8)

        # navigation groups
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, NavButton] = {}
        self.groups: list[NavGroup] = []
        for gname, rows in GROUPS:
            g = NavGroup(self, gname)
            for key, text, ic, sc in rows:
                b = NavButton(key, text, ic, sc)
                b.clicked.connect(lambda _=False, k=key: self.navigate.emit(k))
                self.group.addButton(b)
                g.rows.addWidget(b)
                self.buttons[key] = b
            lay.addWidget(g)
            self.groups.append(g)
        self.recent_group = NavGroup(self, RECENT_GROUP)
        self.recent_box = self.recent_group.rows
        self.recent_label = self.recent_group.header  # kept for older callers
        lay.addWidget(self.recent_group)
        self.groups.append(self.recent_group)
        lay.addStretch(1)

        # footer: settings, theme toggle, version
        self.settings_btn = NavButton("settings", "Settings", "settings", "Ctrl+,")
        self.settings_btn.clicked.connect(lambda: self.navigate.emit("settings"))
        self.group.addButton(self.settings_btn)
        self.buttons["settings"] = self.settings_btn
        lay.addWidget(self.settings_btn)
        lay.addSpacing(2)
        self.theme_btn = NavButton("theme", "Light mode", "sun", "Ctrl+Shift+L")
        self.theme_btn.setCheckable(False)
        self.theme_btn.clicked.connect(lambda: win.toggle_theme())
        lay.addWidget(self.theme_btn)
        lay.addSpacing(10)
        self.version = label(f"v{__version__}", "caption")
        self.version.setObjectName("SidebarVersion")
        self.version.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.version.setToolTip(f"Quarry {__version__}")
        lay.addWidget(self.version)
        self.setFixedWidth(SPACING.sidebar_width)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Preferred)
        self.refresh_logo()
        self.refresh_recent()

    # ---------------------------------------------------------------- search
    def resizeEvent(self, e: object) -> None:  # noqa: N802
        super().resizeEvent(e)  # type: ignore[arg-type]
        self._place_kbd()

    def _place_kbd(self) -> None:
        self.kbd.adjustSize()
        s = self.search
        self.kbd.move(s.width() - self.kbd.width() - 6, (s.height() - self.kbd.height()) // 2)

    def showEvent(self, e: object) -> None:  # noqa: N802
        super().showEvent(e)  # type: ignore[arg-type]
        self._place_kbd()

    def _typed(self, text: str) -> None:
        if not text.strip():
            return
        self.search.clear()
        self.win.open_palette(text)

    # ---------------------------------------------------------------- theme
    def refresh_logo(self) -> None:
        dark = current_theme() == "dark"
        self.theme_btn.full_text = "Light mode" if dark else "Dark mode"
        if not self.collapsed:
            self.theme_btn.setText(self.theme_btn.full_text)
        self.theme_btn.set_icon_name("sun" if dark else "moon")
        self.theme_btn.setAccessibleName(f"Switch to {self.theme_btn.full_text.lower()}")
        self.theme_btn.setToolTip(f"{self.theme_btn.full_text} "
                                  f"({shortcut_text('Ctrl+Shift+L')})")

    # ---------------------------------------------------------------- recent
    def refresh_recent(self) -> None:
        while self.recent_box.count():
            it = self.recent_box.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        files = self.win.state.settings.recent_files[:5]
        for f in files:
            p = Path(f)
            ic = "pdf" if p.suffix.lower() == ".pdf" else ("folder" if not p.suffix else "file")
            b = NavButton("recent", p.name or str(p), ic, "")
            b.setCheckable(False)
            b.setToolTip(str(p))
            b.setAccessibleName(f"Recent: {p.name}")
            fm = b.fontMetrics()
            b.full_text = fm.elidedText(p.name or str(p), Qt.TextElideMode.ElideMiddle,
                                        SPACING.sidebar_width - 76)
            b.setText(b.full_text)
            b.set_collapsed(self.collapsed)
            b.clicked.connect(lambda _=False, f=f: self.recentClicked.emit(f))
            self.recent_box.addWidget(b)
        self.recent_group.setVisible(bool(files))

    # ---------------------------------------------------------------- state
    def set_current(self, key: str) -> None:
        b = self.buttons.get(key)
        if b is not None:
            b.setChecked(True)
        else:
            self.group.setExclusive(False)
            for x in self.buttons.values():
                x.setChecked(False)
            self.group.setExclusive(True)

    def set_queue_count(self, n: int) -> None:
        self.buttons["queue"].set_count(n)

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self.collapsed)

    def set_collapsed(self, on: bool, animate: bool = True) -> None:
        self.collapsed = on
        self.win.state.set_ui("sidebar_collapsed", on)
        for i in range(self.recent_box.count()):
            w = self.recent_box.itemAt(i).widget()
            if isinstance(w, NavButton):
                w.set_collapsed(on)
        for b in (*self.buttons.values(), self.theme_btn):
            b.set_collapsed(on)
        for g in self.groups:
            g._apply()
        self.title_btn.setVisible(not on)
        self.search_wrap.setVisible(not on)
        self.version.setText(".".join(__version__.split(".")[:2]) if on else f"v{__version__}")
        self.top.setContentsMargins(0 if on else 12, 0, 0, 0)
        set_tool_icon(self.toggle, "chevron-right" if on else "chevron-left")
        sc = shortcut_text("Ctrl+\\")
        self.toggle.setToolTip(f"Expand sidebar ({sc})" if on else f"Collapse sidebar ({sc})")
        self.toggle.setAccessibleName("Expand sidebar" if on else "Collapse sidebar")
        self.refresh_logo()
        start, end = self.width(), COLLAPSED_W if on else SPACING.sidebar_width
        if animate:
            motion.animate_value(self, start, end, lambda v: self.setFixedWidth(int(v)), "base")
        else:
            self.setFixedWidth(end)
