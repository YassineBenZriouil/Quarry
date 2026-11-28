"""Left sidebar: logo lockup, navigation, recent files, settings; collapsible to icons."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QButtonGroup, QLabel, QPushButton, QWidget

from quarry.ui import motion
from quarry.ui.app_state import bind_icon
from quarry.ui.theme import SPACING, current_theme
from quarry.ui.theme.icons import brand_dir
from quarry.ui.widgets.common import hbox, shortcut_text, tool_button, vbox

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow

NAV = [
    ("home", "Import", "import", "Ctrl+1"),
    ("queue", "Queue", "queue", "Ctrl+2"),
    ("library", "Library", "library", "Ctrl+3"),
    ("history", "History", "history", "Ctrl+4"),
]
COLLAPSED_W = 60


def svg_pixmap(path: Path, height: int, dpr: float = 2.0) -> QPixmap:
    r = QSvgRenderer(str(path))
    size = r.defaultSize()
    w = size.width() * height / max(1, size.height())
    pm = QPixmap(int(w * dpr), int(height * dpr))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    r.render(p, QRectF(0, 0, pm.width(), pm.height()))
    p.end()
    pm.setDevicePixelRatio(dpr)
    return pm


class NavButton(QPushButton):
    def __init__(self, key: str, text: str, icon_name: str, shortcut: str) -> None:
        super().__init__(text)
        self.key, self.full_text, self.icon_name = key, text, icon_name
        self.setProperty("role", "nav")
        self.setCheckable(True)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(18, 18))
        self.setAccessibleName(text)
        self.shortcut_hint = shortcut
        self.setToolTip(f"{text} ({shortcut_text(shortcut)})" if shortcut else text)
        self.toggled.connect(self._tint)
        self._tint(False)
        self.count = QLabel(self)
        self.count.setObjectName("NavCount")
        self.count.hide()

    def _tint(self, on: bool) -> None:
        bind_icon(self, self.icon_name, "accent" if on else "text_muted", 18)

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
        self.count.setVisible(not on and bool(self.count.text()))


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
        lay = vbox(self, (12, 14, 12, 12), 2)
        top = hbox(spacing=4)
        self.logo = QLabel()
        self.logo.setAccessibleName("Quarry")
        top.addWidget(self.logo)
        top.addStretch(1)
        self.toggle = tool_button("sidebar-toggle", "Collapse sidebar", shortcut="Ctrl+\\",
                                  on_click=self.toggle_collapsed)
        top.addWidget(self.toggle)
        self.top = top
        lay.addLayout(top)
        lay.addSpacing(18)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, NavButton] = {}
        for key, text, ic, sc in NAV:
            b = NavButton(key, text, ic, sc)
            b.clicked.connect(lambda _=False, k=key: self.navigate.emit(k))
            self.group.addButton(b)
            lay.addWidget(b)
            self.buttons[key] = b
        lay.addSpacing(16)
        self.recent_label = QLabel("Recent")
        self.recent_label.setObjectName("SectionLabel")
        lay.addWidget(self.recent_label)
        lay.addSpacing(4)
        self.recent_box = vbox(spacing=0)
        lay.addLayout(self.recent_box)
        lay.addStretch(1)
        self.settings_btn = NavButton("settings", "Settings", "settings", "Ctrl+,")
        self.settings_btn.clicked.connect(lambda: self.navigate.emit("settings"))
        self.group.addButton(self.settings_btn)
        self.buttons["settings"] = self.settings_btn
        lay.addWidget(self.settings_btn)
        self.setFixedWidth(SPACING.sidebar_width)
        self.refresh_logo()
        self.refresh_recent()

    def refresh_logo(self) -> None:
        dark = current_theme() == "dark"
        if self.collapsed:
            name = "quarry-mark-dark.svg" if dark else "quarry-mark.svg"
            pm = svg_pixmap(brand_dir() / name, 24)
        else:
            name = "quarry-lockup-dark.svg" if dark else "quarry-lockup.svg"
            pm = svg_pixmap(brand_dir() / name, 26)
        self.logo.setPixmap(pm)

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
                                        SPACING.sidebar_width - 70)
            b.setText(b.full_text)
            b.set_collapsed(self.collapsed)
            b.clicked.connect(lambda _=False, f=f: self.recentClicked.emit(f))
            self.recent_box.addWidget(b)
        self.recent_label.setVisible(bool(files) and not self.collapsed)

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
        for b in self.buttons.values():
            b.set_collapsed(on)
        self.recent_label.setVisible(not on and self.recent_box.count() > 0)
        self.toggle.setToolTip("Expand sidebar (Ctrl+\\)" if on else "Collapse sidebar (Ctrl+\\)")
        self.toggle.setAccessibleName("Expand sidebar" if on else "Collapse sidebar")
        self.logo.setVisible(not on)
        self.refresh_logo()
        start, end = self.width(), COLLAPSED_W if on else SPACING.sidebar_width
        if animate:
            motion.animate_value(self, start, end, lambda v: self.setFixedWidth(int(v)), "base")
        else:
            self.setFixedWidth(end)
