"""Import: drop zone, staged files, preset switch, recent documents, onboarding.

Two calm, left-aligned columns under the "Import" headline. Left: the dashed drop
zone, the staged files card (LTB Result rows with hairlines), the PRESET segmented
switch and recent documents. Right: the job settings cards (``JobSetupPanel``). The
one primary action, "Extract N files", sits in the page header.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QPixmap
from PySide6.QtWidgets import (
    QFileDialog,
    QFrame,
    QLabel,
    QScrollArea,
    QSplitter,
    QWidget,
)

from quarry.core import platform
from quarry.ui.app_state import bind_icon
from quarry.ui.presets import PRESETS, JobPreset, preset
from quarry.ui.services import LibraryEntry
from quarry.ui.views.base import PAD_X, View, scroll_column
from quarry.ui.views.inspector import JobSetupPanel
from quarry.ui.widgets.common import (
    ICON_IDLE,
    Card,
    ClickableFrame,
    Segmented,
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

#: Short labels for the PRESET switch (the full titles are in the descriptions).
PRESET_SHORT = {"quick": "Text", "searchable": "Searchable PDF", "tables": "Tables",
                "receipts": "Receipts", "handwriting": "Handwriting"}


class StagedRow(QFrame):
    """One staged file: icon, name (text_2), size (text_4), remove ×; hairline below."""

    def __init__(self, path: Path, on_remove: object) -> None:
        super().__init__()
        self.setObjectName("StagedRow")
        lay = hbox(self, (0, 8, 0, 8), 10)
        ic = QLabel()
        icon_name = "pdf" if path.suffix.lower() == ".pdf" else (
            "folder" if path.is_dir() else "image")
        bind_icon(ic, icon_name, ICON_IDLE, 16, setter=lambda i: ic.setPixmap(i.pixmap(16, 16)))
        lay.addWidget(ic)
        name = label(path.name, "value")
        name.setToolTip(str(path))
        lay.addWidget(name, 1)
        size = ""
        try:
            if path.is_file():
                size = human_size(path.stat().st_size)
        except OSError:
            pass
        lay.addWidget(label(size or path.suffix.upper().lstrip(".") or "Folder", "body"))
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
        self.setFixedWidth(156)
        lay = vbox(self, (10, 10, 10, 12), 6)
        self.thumb = QLabel()
        self.thumb.setFixedSize(134, 96)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.thumb.setProperty("role", "well")
        lay.addWidget(self.thumb)
        lay.addSpacing(2)
        t = label(entry.title, "value")
        t.setToolTip(entry.title)
        fm = t.fontMetrics()
        t.setText(fm.elidedText(entry.title, Qt.TextElideMode.ElideMiddle, 134))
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
        w = self.thumb.width() - 16
        dpr = pm.devicePixelRatio()
        scaled = pm.scaledToWidth(int(w * dpr), Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(dpr)
        h = int((self.thumb.height() - 8) * dpr)
        self.thumb.setPixmap(scaled.copy(0, 0, scaled.width(), min(h, scaled.height())))
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom)


class OnboardingCard(Card):
    """Shown when Tesseract is missing: platform-specific fix plus a neural fallback."""

    def __init__(self, win: MainWindow) -> None:
        super().__init__("Tesseract")
        self.win = win
        self.setAccessibleName("Tesseract is not installed")
        self.add(label("Tesseract isn't installed", "title"))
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
        self.add(label(body, "body", wrap=True))
        if platform.IS_MAC:
            cmd = label("brew install tesseract tesseract-lang", "mono", selectable=True)
            cmd.setProperty("role", "kbd")
            cmd.setAccessibleName("Command: brew install tesseract tesseract-lang")
            self.add(cmd)
            self.body.setAlignment(cmd, Qt.AlignmentFlag.AlignLeft)
        row = hbox(spacing=8)
        if platform.IS_WINDOWS:
            row.addWidget(button("Download installer", on_click=lambda: QDesktopServices.openUrl(
                QUrl(WINDOWS_TESSERACT_URL))))
            row.addWidget(button("Locate tesseract.exe…", on_click=self._locate))
            row.addWidget(button("Check again", on_click=win.refresh_environment))
        else:
            row.addWidget(button("Check again", on_click=win.refresh_environment))
            row.addWidget(button("Locate tesseract…", on_click=self._locate))
        row.addWidget(button("Use neural engine instead", variant="ghost",
                             on_click=self._use_neural))
        row.addStretch(1)
        self.add(row)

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

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("HomeSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(1)
        self.body_layout.addWidget(self.splitter)

        scroll, col, content = scroll_column(None, (PAD_X, 0, 12, PAD_X), 16)
        self.content = content
        self.splitter.addWidget(scroll)

        self.onboarding = OnboardingCard(win)
        col.addWidget(self.onboarding)

        self.drop = DropZone(win.services.supported_extensions())
        self.drop.pathsDropped.connect(win.add_paths)
        self.drop.imageDropped.connect(win.add_image)
        self.drop.addFilesRequested.connect(win.add_files_dialog)
        self.drop.addFolderRequested.connect(win.add_folder_dialog)
        col.addWidget(self.drop)

        # staged files (LTB Result card)
        self.staged_box = Card("Files", padding=24, spacing=4)
        self.staged_title = self.staged_box.title_label
        self.staged_box.head.addWidget(button(
            "Clear", variant="ghost", size="sm", on_click=self.clear_staged,
            accessible="Clear the list of files"))
        self.staged_box.body.addSpacing(4)
        self.staged_list = vbox(spacing=0)
        self.staged_box.add(self.staged_list)
        self.staged_more = label("", "body")
        self.staged_box.add(self.staged_more)
        col.addWidget(self.staged_box)
        self.staged_box.hide()

        # preset switch (LTB TabSwitcher)
        self.preset_card = Card("Preset")
        self.preset_switch = Segmented([(p.id, PRESET_SHORT.get(p.id, p.title)) for p in PRESETS],
                                       expand=True, accessible="Preset")
        self.preset_switch.changed.connect(lambda pid: self.choose_preset(preset(pid)))
        self.preset_card.add(self.preset_switch)
        self.preset_hint = label("", "body", wrap=True)
        self.preset_card.add(self.preset_hint)
        col.addWidget(self.preset_card)

        # recent documents
        col.addSpacing(8)
        head = hbox(spacing=8)
        head.addWidget(label("Recent documents", "label"))
        head.addStretch(1)
        self.see_all = button("Open library", variant="ghost", size="sm",
                              on_click=lambda: win.navigate("library"))
        head.addWidget(self.see_all)
        col.addLayout(head)
        self.recent_row = hbox(spacing=12)
        inner = QWidget()
        inner.setLayout(self.recent_row)
        self.recent_wrap = QScrollArea()
        self.recent_wrap.setObjectName("ViewScroll")
        self.recent_wrap.setWidget(inner)
        self.recent_wrap.setWidgetResizable(True)
        self.recent_wrap.setFrameShape(QFrame.Shape.NoFrame)
        self.recent_wrap.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.recent_wrap.setFixedHeight(190)
        col.addWidget(self.recent_wrap)
        self.recent_empty = label("Documents you extract and save to the library show up here.",
                                  "body", wrap=True)
        col.addWidget(self.recent_empty)
        col.addStretch(1)
        privacy = label("Runs on this computer. Nothing is uploaded.", "caption")
        col.addWidget(privacy)

        self.inspector = JobSetupPanel(win)
        self.inspector.startRequested.connect(self.start)
        self.inspector.changed.connect(self._sync_header)
        self.splitter.addWidget(self.inspector)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setSizes([720, 420])
        self.toolbar.add_action(self.inspector.start)
        self._sync_preset_cards()
        self._sync_header()
        self.shortcut("Ctrl+Return", self.start)
        self.shortcut("Ctrl+Enter", self.start)

    def _sync_header(self) -> None:
        if self.staged:
            self.header.set_subtitle(self.inspector.summary.text())
        else:
            self.header.set_subtitle("Add images or PDFs to extract text")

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
        shown = self.staged[:6]
        for i, p in enumerate(shown):
            row = StagedRow(p, lambda p=p: self.unstage(p))
            row.setProperty("last", "true" if i == len(shown) - 1 else "false")
            self.staged_list.addWidget(row)
        extra = len(self.staged) - 6
        self.staged_more.setText(f"and {extra} more" if extra > 0 else "")
        self.staged_more.setVisible(extra > 0)
        n = len(self.staged)
        if self.staged_title is not None:
            self.staged_title.setText(f"Files · {n}")
        self.staged_box.setAccessibleName(f"Ready to extract, {n} item{'s' if n != 1 else ''}")
        self.staged_box.setVisible(bool(self.staged))
        self.inspector.set_files(self.staged)
        self._sync_header()

    # ---------------------------------------------------------------- presets / start
    def choose_preset(self, p: JobPreset) -> None:
        if p.id != self.inspector.current_preset:
            self.inspector.apply_preset(p)
        self._sync_preset_cards()

    def _sync_preset_cards(self) -> None:
        pid = self.inspector.current_preset
        self.preset_switch.set_value(pid)
        self.preset_hint.setText(f"{preset(pid).title}. {preset(pid).description}.")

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
