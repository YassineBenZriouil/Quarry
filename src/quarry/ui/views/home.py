"""Home / Import: drop zone, staged files, quick presets, recent documents, onboarding."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QGridLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QWidget,
)

from quarry.core import platform
from quarry.ui.app_state import bind_icon
from quarry.ui.presets import PRESETS, JobPreset
from quarry.ui.services import LibraryEntry
from quarry.ui.theme import restyle
from quarry.ui.views.base import View
from quarry.ui.views.inspector import JobSetupPanel
from quarry.ui.widgets.common import (
    ClickableFrame,
    IconTile,
    button,
    hbox,
    human_size,
    label,
    vbox,
)
from quarry.ui.widgets.dropzone import DropZone

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow

WINDOWS_TESSERACT_URL = "https://github.com/UB-Mannheim/tesseract/wiki"


class PresetCard(ClickableFrame):
    def __init__(self, p: JobPreset) -> None:
        super().__init__()
        self.preset = p
        self.setObjectName("PresetCard")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"Preset: {p.title}")
        self.setAccessibleDescription(p.description)
        self.setToolTip(p.description)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        lay = hbox(self, (12, 10, 12, 10), 10)
        self.tile = IconTile(p.icon, 32, 16, "accent")
        lay.addWidget(self.tile)
        col = vbox(spacing=1)
        col.addWidget(label(p.title, "body"))
        d = label(p.description, "caption", wrap=True)
        d.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        d.setMinimumHeight(d.fontMetrics().height() * 2)
        col.addWidget(d)
        lay.addLayout(col, 1)
        self.setMinimumHeight(60)

    def set_selected(self, on: bool) -> None:
        restyle(self, selected=on)


class StagedRow(QFrame):
    def __init__(self, path: Path, on_remove: object) -> None:
        super().__init__()
        lay = hbox(self, (4, 2, 0, 2), 8)
        ic = QLabel()
        icon_name = "pdf" if path.suffix.lower() == ".pdf" else (
            "folder" if path.is_dir() else "image")
        bind_icon(ic, icon_name, "text_muted", 16, setter=lambda i: ic.setPixmap(i.pixmap(16, 16)))
        lay.addWidget(ic)
        name = label(path.name, "body")
        name.setToolTip(str(path))
        lay.addWidget(name, 1)
        size = ""
        try:
            if path.is_file():
                size = human_size(path.stat().st_size)
        except OSError:
            pass
        lay.addWidget(label(size or path.suffix.upper().lstrip("."), "caption"))
        rm = button("", "close", variant="ghost", size="sm", tooltip=f"Remove {path.name}",
                    on_click=on_remove)  # type: ignore[arg-type]
        lay.addWidget(rm)


class RecentCard(ClickableFrame):
    def __init__(self, entry: LibraryEntry, win: MainWindow) -> None:
        super().__init__()
        self.entry = entry
        self.setProperty("role", "card")
        self.setProperty("interactive", "true")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"Open {entry.title}")
        self.setFixedWidth(148)
        lay = vbox(self, (8, 8, 8, 10), 6)
        self.thumb = QLabel()
        self.thumb.setFixedSize(130, 100)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.setStyleSheet("background: transparent;")
        lay.addWidget(self.thumb)
        t = label(entry.title, "body")
        t.setToolTip(entry.title)
        fm = t.fontMetrics()
        t.setText(fm.elidedText(entry.title, Qt.TextElideMode.ElideMiddle, 128))
        lay.addWidget(t)
        lay.addWidget(label(entry.created_at.strftime("%d %b") + f" · {entry.page_count} p",
                            "caption"))
        pm = win.thumbs.get(entry.source_path, 0, 120, self._set, doc_id=entry.doc_id)
        if pm is not None:
            self._set(pm)

    def _set(self, pm: QPixmap) -> None:
        if pm.isNull():
            return
        # crop the top of the page: the interesting part of most documents
        w = self.thumb.width()
        scaled = pm.scaledToWidth(int(w * pm.devicePixelRatio()),
                                  Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(pm.devicePixelRatio())
        h = int(self.thumb.height() * pm.devicePixelRatio())
        self.thumb.setPixmap(scaled.copy(0, 0, scaled.width(), min(h, scaled.height())))


class OnboardingCard(QFrame):
    """Shown when Tesseract is missing: platform-specific fix plus a neural fallback."""

    def __init__(self, win: MainWindow) -> None:
        super().__init__()
        self.win = win
        self.setProperty("role", "card")
        self.setAccessibleName("Tesseract is not installed")
        lay = hbox(self, (16, 16, 16, 16), 14)
        lay.addWidget(IconTile("warning", 40, 20, "warning"), 0, Qt.AlignmentFlag.AlignTop)
        col = vbox(spacing=6)
        col.addWidget(label("Tesseract isn't installed", "title"))
        if platform.IS_WINDOWS:
            body = ("Quarry uses Tesseract for the most accurate printed text. Install it with "
                    "the Windows installer, then come back here. If you installed it somewhere "
                    "unusual, point Quarry to tesseract.exe.")
        elif platform.IS_MAC:
            body = ("Quarry uses Tesseract for the most accurate printed text. Install it with "
                    "Homebrew in Terminal, then click Check again.")
        else:
            body = ("Quarry uses Tesseract for the most accurate printed text. Install the "
                    "tesseract-ocr package with your package manager, then click Check again.")
        col.addWidget(label(body, "muted", wrap=True))
        if platform.IS_MAC:
            cmd = label("brew install tesseract tesseract-lang", "mono", selectable=True)
            cmd.setProperty("role", "kbd")
            cmd.setAccessibleName("Command: brew install tesseract tesseract-lang")
            col.addWidget(cmd, 0, Qt.AlignmentFlag.AlignLeft)
        row = hbox(spacing=8)
        if platform.IS_WINDOWS:
            row.addWidget(button("Download installer", "globe", variant="primary",
                                 on_click=lambda: QDesktopServices.openUrl(
                                     QUrl(WINDOWS_TESSERACT_URL))))
            row.addWidget(button("Locate tesseract.exe…", "folder", on_click=self._locate))
        else:
            row.addWidget(button("Check again", "retry", variant="primary",
                                 on_click=win.refresh_environment))
            row.addWidget(button("Locate tesseract…", "folder", on_click=self._locate))
        if platform.IS_WINDOWS:
            row.addWidget(button("Check again", "retry", on_click=win.refresh_environment))
        row.addWidget(button("Use neural engine instead", variant="ghost",
                             on_click=self._use_neural))
        row.addStretch(1)
        col.addLayout(row)
        lay.addLayout(col, 1)

    def _locate(self) -> None:
        filt = "tesseract.exe (tesseract.exe)" if platform.IS_WINDOWS else "All files (*)"
        path, _ = QFileDialog.getOpenFileName(self, "Locate Tesseract", "", filt)
        if not path:
            return
        st = self.win.services.tesseract_status(path)
        if st.found:
            self.win.state.set("tesseract_cmd", str(Path(path)))
            self.win.refresh_environment()
            self.win.toast(f"Using Tesseract at {path}", "success")
        else:
            self.win.toast("That file isn't a working Tesseract. Pick tesseract"
                           + (".exe" if platform.IS_WINDOWS else "") + ".", "danger")

    def _use_neural(self) -> None:
        self.win.state.set("engine", "rapidocr")
        self.win.home.inspector.engine.setCurrentIndex(
            max(0, self.win.home.inspector.engine.findData("rapidocr")))
        self.win.state.set_ui("onboarding_dismissed", True)
        self.win.refresh_environment()
        self.win.toast("Using the neural engine. You can switch in Settings.", "info")


class HomeView(View):
    nav_key = "home"

    def __init__(self, win: MainWindow) -> None:
        super().__init__(win, "Import", "Add images or PDFs to extract text")
        self.staged: list[Path] = []
        self.toolbar.add_action(button("Add files…", "add", on_click=win.add_files_dialog,
                                       shortcut="Ctrl+O", accessible="Add files"))
        self.toolbar.add_action(button("Add folder…", "folder", on_click=win.add_folder_dialog,
                                       shortcut="Ctrl+Shift+O", accessible="Add folder"))

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("HomeSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.body_layout.addWidget(self.splitter)

        scroll = QScrollArea()
        scroll.setObjectName("ViewScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        self.content = content
        col = vbox(content, (28, 24, 28, 28), 20)
        scroll.setWidget(content)
        self.splitter.addWidget(scroll)

        self.onboarding = OnboardingCard(win)
        col.addWidget(self.onboarding)

        self.drop = DropZone(win.services.supported_extensions())
        self.drop.pathsDropped.connect(win.add_paths)
        self.drop.imageDropped.connect(win.add_image)
        self.drop.addFilesRequested.connect(win.add_files_dialog)
        self.drop.addFolderRequested.connect(win.add_folder_dialog)
        col.addWidget(self.drop)

        # staged files
        self.staged_box = QFrame()
        self.staged_box.setProperty("role", "card")
        sb = vbox(self.staged_box, (16, 12, 12, 12), 6)
        head = hbox(spacing=8)
        self.staged_title = label("Ready to extract", "title")
        head.addWidget(self.staged_title)
        head.addStretch(1)
        head.addWidget(button("Clear", variant="ghost", size="sm", on_click=self.clear_staged,
                              accessible="Clear the list of files"))
        sb.addLayout(head)
        self.staged_list = vbox(spacing=2)
        sb.addLayout(self.staged_list)
        self.staged_more = label("", "caption")
        sb.addWidget(self.staged_more)
        col.addWidget(self.staged_box)
        self.staged_box.hide()

        # presets
        col.addWidget(label("Start from a preset", "overline"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self.preset_grid = grid
        self._preset_cols = 0
        self.preset_cards: list[PresetCard] = []
        for p in PRESETS:
            card = PresetCard(p)
            card.clicked.connect(lambda p=p: self.choose_preset(p))
            self.preset_cards.append(card)
        self._reflow_presets(3)
        col.addLayout(grid)

        # recent documents
        head = hbox(spacing=8)
        head.addWidget(label("Recent documents", "overline"))
        head.addStretch(1)
        self.see_all = button("Open library", variant="ghost", size="sm",
                              on_click=lambda: win.navigate("library"))
        head.addWidget(self.see_all)
        col.addLayout(head)
        self.recent_row = hbox(spacing=10)
        inner = QWidget()
        inner.setLayout(self.recent_row)
        self.recent_wrap = QScrollArea()
        self.recent_wrap.setObjectName("ViewScroll")
        self.recent_wrap.setWidget(inner)
        self.recent_wrap.setWidgetResizable(True)
        self.recent_wrap.setFrameShape(QFrame.Shape.NoFrame)
        self.recent_wrap.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.recent_wrap.setFixedHeight(196)
        col.addWidget(self.recent_wrap)
        self.recent_empty = label("Documents you extract and save to the library show up here.",
                                  "muted", wrap=True)
        col.addWidget(self.recent_empty)
        col.addStretch(1)
        privacy = label("Runs on this computer. Nothing is uploaded.", "caption")
        col.addWidget(privacy)

        self.inspector = JobSetupPanel(win)
        self.inspector.startRequested.connect(self.start)
        self.splitter.addWidget(self.inspector)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setSizes([760, 360])
        self._sync_preset_cards()
        self.shortcut("Ctrl+Return", self.start)
        self.shortcut("Ctrl+Enter", self.start)

    def _reflow_presets(self, cols: int) -> None:
        if cols == self._preset_cols:
            return
        self._preset_cols = cols
        for c in self.preset_cards:
            self.preset_grid.removeWidget(c)
        for i, c in enumerate(self.preset_cards):
            self.preset_grid.addWidget(c, i // cols, i % cols)
        for i in range(3):
            self.preset_grid.setColumnStretch(i, 1 if i < cols else 0)

    def resizeEvent(self, e: object) -> None:  # noqa: N802
        super().resizeEvent(e)  # type: ignore[arg-type]
        w = self.content.width()
        self._reflow_presets(3 if w >= 820 else 2 if w >= 480 else 1)

    # ---------------------------------------------------------------- staged files
    def stage(self, paths: list[Path]) -> None:
        known = set(self.staged)
        for p in paths:
            if p not in known:
                self.staged.append(p)
                known.add(p)
        self._render_staged()

    def unstage(self, path: Path) -> None:
        if path in self.staged:
            self.staged.remove(path)
        self._render_staged()

    def clear_staged(self) -> None:
        self.staged = []
        self._render_staged()

    def _render_staged(self) -> None:
        while self.staged_list.count():
            it = self.staged_list.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        for p in self.staged[:6]:
            self.staged_list.addWidget(StagedRow(p, lambda p=p: self.unstage(p)))
        extra = len(self.staged) - 6
        self.staged_more.setText(f"and {extra} more" if extra > 0 else "")
        self.staged_more.setVisible(extra > 0)
        n = len(self.staged)
        self.staged_title.setText(f"Ready to extract · {n} item{'s' if n != 1 else ''}")
        self.staged_box.setVisible(bool(self.staged))
        self.inspector.set_files(self.staged)

    # ---------------------------------------------------------------- presets / start
    def choose_preset(self, p: JobPreset) -> None:
        self.inspector.apply_preset(p)
        self._sync_preset_cards()

    def _sync_preset_cards(self) -> None:
        for c in self.preset_cards:
            c.set_selected(c.preset.id == self.inspector.current_preset)

    def start(self) -> None:
        if not self.staged:
            self.win.add_files_dialog()
            return
        spec, merged = self.inspector.build()
        self.win.start_job(list(self.staged), spec, merged, self.inspector.current_preset)
        self.clear_staged()

    # ---------------------------------------------------------------- refresh
    def refresh(self) -> None:
        st = self.win.tesseract
        dismissed = bool(self.win.state.ui("onboarding_dismissed"))
        self.onboarding.setVisible(not st.found and not dismissed)
        self._load_recent()

    def _load_recent(self) -> None:
        while self.recent_row.count():
            it = self.recent_row.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        entries = self.win.services.library_list(limit=6)
        for e in entries:
            card = RecentCard(e, self.win)
            card.clicked.connect(lambda e=e: self.win.open_library_doc(e.doc_id))
            self.recent_row.addWidget(card)
        self.recent_row.addStretch(1)
        self.recent_wrap.setVisible(bool(entries))
        self.recent_empty.setVisible(not entries)

    def on_shown(self) -> None:
        self._load_recent()

    def focus_target(self) -> QWidget | None:
        return self.drop

