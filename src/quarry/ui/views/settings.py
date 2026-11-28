"""Settings: appearance, OCR defaults, processing, library, privacy, about."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QWidget,
)

from quarry import __version__
from quarry.core import platform
from quarry.core import settings as core_settings
from quarry.ui import motion
from quarry.ui.theme import restyle
from quarry.ui.views.base import View
from quarry.ui.views.home import WINDOWS_TESSERACT_URL
from quarry.ui.widgets.common import Card, button, hbox, label, vbox
from quarry.ui.widgets.language_picker import LanguagePicker

# Canonical core key (quarry.core.engines.trocr.DOWNLOAD_SETTING) in Settings.extra.
DOWNLOAD_SETTING = "allow_model_downloads"

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow

SECTIONS = ["Appearance", "OCR", "Processing", "Library", "Privacy", "About"]
SCALES = [(0.9, "90%"), (1.0, "100%"), (1.1, "110%"), (1.25, "125%"), (1.5, "150%")]

LICENSES = [
    ("Tesseract OCR", "Apache License 2.0", "https://github.com/tesseract-ocr/tesseract"),
    ("Qt / PySide6", "LGPL v3", "https://doc.qt.io/qtforpython-6/licenses.html"),
    ("PyMuPDF / MuPDF", "AGPL v3 (or commercial licence from Artifex). Quarry is distributed "
     "under terms compatible with it; if you redistribute Quarry, the AGPL applies to the "
     "combined work.", "https://pymupdf.readthedocs.io/en/latest/about.html#license-and-copyright"),
    ("RapidOCR", "Apache License 2.0", "https://github.com/RapidAI/RapidOCR"),
    ("OpenCV", "Apache License 2.0", "https://opencv.org/license/"),
    ("NumPy, Pillow, openpyxl, python-docx, platformdirs", "BSD / MIT-style", ""),
]


def _form() -> QFormLayout:
    f = QFormLayout()
    f.setHorizontalSpacing(16)
    f.setVerticalSpacing(12)
    f.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    f.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    return f


class SettingsView(View):
    nav_key = "settings"

    def __init__(self, win: MainWindow) -> None:
        super().__init__(win, "Settings", "Saved automatically")
        self.state = win.state
        row = hbox(spacing=0)
        self.body_layout.addLayout(row)

        nav = QWidget()
        nav.setObjectName("SettingsNav")
        nl = vbox(nav, (16, 20, 8, 16), 2)
        self.nav_buttons: list[QPushButton] = []
        group = QButtonGroup(self)
        group.setExclusive(True)
        for i, name in enumerate(SECTIONS):
            b = button(name, variant=None, checkable=True,
                       on_click=lambda i=i: self.scroll_to(i))
            b.setProperty("role", "nav")
            group.addButton(b)
            nl.addWidget(b)
            self.nav_buttons.append(b)
        nl.addStretch(1)
        nav.setFixedWidth(180)
        row.addWidget(nav)

        self.scroll = QScrollArea()
        self.scroll.setObjectName("ViewScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        content = QWidget()
        self.col = vbox(content, (12, 20, 32, 32), 16)
        self.scroll.setWidget(content)
        row.addWidget(self.scroll, 1)
        self.cards: list[Card] = []
        self._build_appearance()
        self._build_ocr()
        self._build_processing()
        self._build_library()
        self._build_privacy()
        self._build_about()
        self.col.addStretch(1)
        for c in self.cards:
            c.setMaximumWidth(760)
        self.scroll.verticalScrollBar().valueChanged.connect(self._sync_nav)
        self.nav_buttons[0].setChecked(True)

    def _card(self, title: str, hint: str = "") -> Card:
        c = Card(title)
        if hint:
            c.add(label(hint, "muted", wrap=True))
        self.col.addWidget(c)
        self.cards.append(c)
        return c

    # ------------------------------------------------------------------ appearance
    def _build_appearance(self) -> None:
        c = self._card("Appearance")
        f = _form()
        seg = hbox(spacing=0)
        self.theme_group = QButtonGroup(self)
        self.theme_buttons: dict[str, QPushButton] = {}
        for key, text, ic in (("light", "Light", "sun"), ("dark", "Dark", "moon"),
                              ("system", "System", "layers")):
            b = button(text, ic, checkable=True, size="sm",
                       on_click=lambda k=key: self.state.apply_theme(k),
                       accessible=f"{text} theme")
            self.theme_group.addButton(b)
            seg.addWidget(b)
            self.theme_buttons[key] = b
        seg.addStretch(1)
        f.addRow("Theme", seg)
        self.scale = QComboBox()
        self.scale.setAccessibleName("Interface size")
        for v, t in SCALES:
            self.scale.addItem(t, v)
        self.scale.currentIndexChanged.connect(self._scale_changed)
        f.addRow("Interface size", self.scale)
        self.reduce_motion = QCheckBox("Reduce motion")
        self.reduce_motion.setToolTip("Turn off fades and sliding animations")
        self.reduce_motion.toggled.connect(self._motion_changed)
        f.addRow("", self.reduce_motion)
        c.add(f)

    def _scale_changed(self) -> None:
        v = float(self.scale.currentData() or 1.0)
        if abs(v - float(self.state.ui("ui_scale") or 1.0)) > 1e-6:
            self.state.set_ui("ui_scale", v)
            self.state.apply_theme()

    def _motion_changed(self, on: bool) -> None:
        self.state.set_ui("reduce_motion", on)
        motion.set_reduced_motion(on)

    # ------------------------------------------------------------------ OCR
    def _build_ocr(self) -> None:
        c = self._card("OCR defaults", "Used for new jobs. Each job can override them.")
        f = _form()
        self.engine = QComboBox()
        self.engine.setAccessibleName("Default engine")
        self.engine.currentIndexChanged.connect(self._engine_changed)
        f.addRow("Engine", self.engine)
        self.langs = LanguagePicker()
        self.langs.set_help(self.win.services.language_install_help())
        self.langs.changed.connect(lambda codes: self.state.set("languages", list(codes)))
        f.addRow("Languages", self.langs)
        path_row = hbox(spacing=6)
        self.tess_path = QLineEdit()
        self.tess_path.setAccessibleName("Tesseract path")
        self.tess_path.setPlaceholderText("Detected automatically")
        self.tess_path.textChanged.connect(lambda *_: self._validate_timer.start())
        path_row.addWidget(self.tess_path, 1)
        path_row.addWidget(button("Detect", "scan", on_click=self.detect_tesseract,
                                  accessible="Detect Tesseract automatically"))
        path_row.addWidget(button("Browse…", "folder", on_click=self.browse_tesseract,
                                  accessible="Browse for the Tesseract program"))
        f.addRow("Tesseract", path_row)
        self.tess_status = label("", "caption", wrap=True)
        self.tess_status.setAccessibleName("Tesseract status")
        f.addRow("", self.tess_status)
        data_row = hbox(spacing=6)
        self.tessdata = QLineEdit()
        self.tessdata.setAccessibleName("Tessdata folder")
        self.tessdata.setPlaceholderText("Tesseract's own folder")
        self.tessdata.setToolTip("Folder with the *.traineddata language files. Leave empty "
                                 "to use the one that comes with Tesseract.")
        self.tessdata.editingFinished.connect(self.apply_tessdata)
        data_row.addWidget(self.tessdata, 1)
        data_row.addWidget(button("Browse…", "folder", on_click=self.browse_tessdata,
                                  accessible="Browse for the tessdata folder"))
        f.addRow("Tessdata folder", data_row)
        self.tessdata_status = label("", "caption", wrap=True)
        self.tessdata_status.setAccessibleName("Tessdata folder status")
        f.addRow("", self.tessdata_status)
        if platform.IS_MAC:
            hint = "Install with Homebrew: brew install tesseract tesseract-lang"
        elif platform.IS_WINDOWS:
            hint = "Install with the UB Mannheim installer and tick the languages you need."
        else:
            hint = "Install the tesseract-ocr package and the language packs you need."
        hl = label(hint, "caption", wrap=True, selectable=True)
        f.addRow("", hl)
        if platform.IS_WINDOWS:
            f.addRow("", button("Open installer page", "globe", size="sm",
                                on_click=lambda: QDesktopServices.openUrl(
                                    QUrl(WINDOWS_TESSERACT_URL))))
        c.add(f)
        self._validate_timer = QTimer(self)
        self._validate_timer.setSingleShot(True)
        self._validate_timer.setInterval(350)
        self._validate_timer.timeout.connect(self.validate_tesseract)

    def _engine_changed(self) -> None:
        name = self.engine.currentData() or "auto"
        self.state.set("engine", name)
        self.langs.set_available(self.win.services.engine_languages(name) or ["eng"])

    def detect_tesseract(self) -> None:
        self.tess_path.setText("")
        self.state.set("tesseract_cmd", None)
        self.state.save_now()
        self.win.services.reload_engines()
        self.validate_tesseract()
        self.win.refresh_environment()

    def browse_tesseract(self) -> None:
        filt = "tesseract.exe (tesseract.exe)" if platform.IS_WINDOWS else "All files (*)"
        path, _ = QFileDialog.getOpenFileName(self, "Locate Tesseract", "", filt)
        if path:
            self.tess_path.setText(str(Path(path)))

    def browse_tessdata(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose the tessdata folder",
                                             self.tessdata.text().strip())
        if d:
            self.tessdata.setText(str(Path(d)))
            self.apply_tessdata()

    def apply_tessdata(self) -> None:
        """Validate the tessdata field and store it as ``Settings.tessdata_dir``."""
        text = self.tessdata.text().strip()
        new: str | None = None
        if text:
            folder = Path(text).expanduser()
            n = len(list(folder.glob("*.traineddata"))) if folder.is_dir() else 0
            if n == 0:
                self.tessdata_status.setText("No *.traineddata files in this folder. "
                                             "The setting was not changed.")
                restyle(self.tessdata_status, tone="danger")
                restyle(self.tessdata, invalid=True)
                return
            new = str(folder)
            self.tessdata_status.setText(f"{n} language file{'s' if n != 1 else ''} found.")
            restyle(self.tessdata_status, tone="success")
        else:
            self.tessdata_status.setText("")
        restyle(self.tessdata, invalid=False)
        if new != self.state.settings.tessdata_dir:
            self.state.set("tessdata_dir", new)
            self.state.save_now()  # the engine reads the settings file
            self.win.services.reload_engines()
            self.langs.set_available(
                self.win.services.engine_languages(self.engine.currentData() or "auto")
                or ["eng"])
            self.validate_tesseract()
            self.win.refresh_environment()

    def validate_tesseract(self) -> None:
        text = self.tess_path.text().strip()
        st = self.win.services.tesseract_status(text or None)
        if st.found:
            ver = f" {st.version}" if st.version else ""
            n = len(st.languages)
            langs = f", {n} language{'s' if n != 1 else ''}" if n else ""
            self.tess_status.setText(f"Found Tesseract{ver} at {st.path}{langs}.")
            restyle(self.tess_status, tone="success")
            restyle(self.tess_path, invalid=False)
            new = text or None
            if new != self.state.settings.tesseract_cmd:
                self.state.set("tesseract_cmd", new)
                self.state.save_now()  # engines read the settings file on next use
                self.win.services.reload_engines()
                self.win.refresh_environment()
        else:
            if text:
                self.tess_status.setText("No working Tesseract at this path. Pick the "
                                         "tesseract program itself"
                                         + (" (tesseract.exe)." if platform.IS_WINDOWS else "."))
            else:
                self.tess_status.setText("Tesseract wasn't found. Install it, or use the "
                                         "neural engine.")
            restyle(self.tess_status, tone="danger")
            restyle(self.tess_path, invalid=bool(text))

    # ------------------------------------------------------------------ processing
    def _build_processing(self) -> None:
        c = self._card("Processing")
        f = _form()
        self.parallel = QSpinBox()
        self.parallel.setRange(1, max(1, min(8, os.cpu_count() or 1)))
        self.parallel.setAccessibleName("Files processed at the same time")
        self.parallel.setToolTip("More is faster on big batches but uses more memory")
        self.parallel.valueChanged.connect(self._parallel_changed)
        f.addRow("Files at once", self.parallel)
        self.dpi = QSpinBox()
        self.dpi.setRange(72, 600)
        self.dpi.setSingleStep(50)
        self.dpi.setSuffix(" dpi")
        self.dpi.setAccessibleName("Render PDFs at")
        self.dpi.valueChanged.connect(lambda v: self.state.set("dpi", int(v)))
        f.addRow("Render PDFs at", self.dpi)
        self.cache = QCheckBox("Keep a cache of rendered pages")
        self.cache.toggled.connect(lambda on: self.state.set_ui("cache_enabled", on))
        cache_row = hbox(spacing=8)
        cache_row.addWidget(self.cache)
        cache_row.addStretch(1)
        cache_row.addWidget(button("Clear cache", size="sm", on_click=self.clear_cache))
        f.addRow("", cache_row)
        c.add(f)

    def _parallel_changed(self, v: int) -> None:
        self.state.set_ui("parallel_jobs", int(v))
        self.win.queue.set_parallel(int(v))

    def clear_cache(self) -> None:
        d = core_settings.cache_dir()
        removed = 0
        for child in d.iterdir():
            try:
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
                removed += 1
            except OSError:
                continue
        self.win.thumbs.invalidate()
        self.win.toast("Cache cleared", "success", timeout_ms=2500)

    # ------------------------------------------------------------------ library
    def _build_library(self) -> None:
        c = self._card("Library")
        f = _form()
        loc = hbox(spacing=8)
        self.lib_path = label(str(core_settings.library_db_path()), "mono", selectable=True)
        self.lib_path.setWordWrap(True)
        loc.addWidget(self.lib_path, 1)
        loc.addWidget(button("Show", "folder", size="sm",
                             on_click=lambda: platform.open_in_file_manager(
                                 core_settings.data_dir(), reveal=False),
                             accessible="Show library folder"))
        f.addRow("Location", loc)
        self.save_lib = QCheckBox("Save new results to the library")
        self.save_lib.toggled.connect(lambda on: self.state.set("save_to_library", on))
        f.addRow("", self.save_lib)
        acts = hbox(spacing=8)
        acts.addWidget(button("Back up…", on_click=self.backup))
        acts.addWidget(button("Compact", on_click=self.vacuum,
                              tooltip="Reclaim space after deleting documents"))
        acts.addStretch(1)
        acts.addWidget(button("Clear library…", "trash", variant="danger", on_click=self.clear))
        f.addRow("", acts)
        c.add(f)

    def backup(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Back up library",
                                              str(Path.home() / "quarry-library.sqlite3"),
                                              "SQLite database (*.sqlite3)")
        if not path:
            return
        try:
            out = self.win.services.library_backup(Path(path))
        except Exception as exc:  # noqa: BLE001
            self.win.toast(f"Backup failed: {exc}", "danger")
            return
        self.win.toast(f"Saved backup to {out.name}", "success",
                       action=("Show", lambda: platform.open_in_file_manager(out)))

    def vacuum(self) -> None:
        try:
            self.win.services.library_vacuum()
        except Exception as exc:  # noqa: BLE001
            self.win.toast(f"Couldn't compact the library: {exc}", "danger")
            return
        self.win.toast("Library compacted", "success", timeout_ms=2500)

    def clear(self) -> None:
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Warning)
        box.setWindowTitle("Clear library")
        box.setText("Delete every document from the library?")
        box.setInformativeText("Your original files and exported files are not touched. "
                               "This can't be undone; make a backup first if unsure.")
        delete = box.addButton("Delete all", QMessageBox.ButtonRole.DestructiveRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        if box.clickedButton() is delete:
            self.win.services.library_clear()
            self.win.toast("Library cleared", "success")

    # ------------------------------------------------------------------ privacy
    def _build_privacy(self) -> None:
        c = self._card("Privacy")
        c.add(label("Quarry runs on this computer. Images, PDFs and extracted text are never "
                    "uploaded. There is no telemetry and no update check.", "body", wrap=True))
        self.downloads = QCheckBox("Allow downloading OCR models when I ask for them")
        self.downloads.setToolTip("Off by default. Quarry never downloads anything on its own.")
        self.downloads.toggled.connect(lambda on: self.state.set_core_extra(DOWNLOAD_SETTING, on))
        c.add(self.downloads)
        c.add(label(f"Models folder: {core_settings.models_dir()}", "caption", wrap=True,
                    selectable=True))

    # ------------------------------------------------------------------ about
    def _build_about(self) -> None:
        c = self._card("About")
        top = hbox(spacing=16)
        self.lockup = QLabel()
        self.lockup.setFixedSize(150, 40)
        top.addWidget(self.lockup)
        col = vbox(spacing=2)
        col.addWidget(label(f"Quarry {__version__}", "title"))
        col.addWidget(label("Get the text out.", "muted"))
        top.addLayout(col, 1)
        top.addWidget(button("Copy diagnostics", "copy", on_click=self.win.copy_diagnostics))
        c.add(top)
        c.add(label("Open-source components", "overline"))
        for name, lic, url in LICENSES:
            text = f"<b>{name}</b> — {lic}"
            if url:
                text += f' · <a href="{url}">website</a>'
            lb = label(text, "caption", wrap=True)
            lb.setTextFormat(Qt.TextFormat.RichText)
            lb.setOpenExternalLinks(True)
            c.add(lb)
        self._paint_lockup()

    def _paint_lockup(self) -> None:
        from quarry.ui.theme import current_theme
        from quarry.ui.theme.icons import brand_dir

        name = "quarry-lockup-dark.svg" if current_theme() == "dark" else "quarry-lockup.svg"
        r = QSvgRenderer(str(brand_dir() / name))
        dpr = 2.0
        pm = QPixmap(int(150 * dpr), int(40 * dpr))
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        size = r.defaultSize()
        h = 32 * dpr
        w = size.width() * h / max(1, size.height())
        r.render(p, QRectF(0, (40 * dpr - h) / 2, w, h))
        p.end()
        pm.setDevicePixelRatio(dpr)
        self.lockup.setPixmap(pm)

    # ------------------------------------------------------------------ nav / load
    def scroll_to(self, i: int) -> None:
        self.scroll.verticalScrollBar().setValue(self.cards[i].y() - 20)
        self.nav_buttons[i].setChecked(True)

    def _sync_nav(self, value: int) -> None:
        idx = 0
        for i, c in enumerate(self.cards):
            if c.y() - 40 <= value:
                idx = i
        if value >= self.scroll.verticalScrollBar().maximum() - 2:
            idx = len(self.cards) - 1
        self.nav_buttons[idx].setChecked(True)

    def load(self) -> None:
        s = self.state.settings
        for k, b in self.theme_buttons.items():
            b.setChecked(k == s.theme)
        self.scale.blockSignals(True)
        cur = float(self.state.ui("ui_scale") or 1.0)
        self.scale.setCurrentIndex(min(range(len(SCALES)),
                                       key=lambda i: abs(SCALES[i][0] - cur)))
        self.scale.blockSignals(False)
        self.reduce_motion.setChecked(bool(self.state.ui("reduce_motion")))
        self.engine.blockSignals(True)
        self.engine.clear()
        self.engine.addItem("Automatic (best available)", "auto")
        for e in self.win.services.engines():
            self.engine.addItem(e.display_name + ("" if e.available else " (unavailable)"),
                                e.name)
            if not e.available:
                self.engine.setItemData(self.engine.count() - 1, e.reason,
                                        Qt.ItemDataRole.ToolTipRole)
        self.engine.setCurrentIndex(max(0, self.engine.findData(s.engine)))
        self.engine.blockSignals(False)
        self.langs.set_available(self.win.services.engine_languages(s.engine) or ["eng"])
        self.langs.set_selected(list(s.languages))
        self.tess_path.blockSignals(True)
        self.tess_path.setText(s.tesseract_cmd or "")
        self.tess_path.blockSignals(False)
        self.tessdata.setText(s.tessdata_dir or "")
        self.validate_tesseract()
        self.parallel.blockSignals(True)
        self.parallel.setValue(int(self.state.ui("parallel_jobs") or 1))
        self.parallel.blockSignals(False)
        self.dpi.blockSignals(True)
        self.dpi.setValue(int(s.dpi))
        self.dpi.blockSignals(False)
        self.cache.setChecked(bool(self.state.ui("cache_enabled")))
        self.save_lib.setChecked(bool(s.save_to_library))
        self.downloads.setChecked(bool(self.state.core_extra(DOWNLOAD_SETTING, False)))
        self._paint_lockup()

    def on_shown(self) -> None:
        self.load()

    def focus_target(self) -> QWidget | None:
        return self.nav_buttons[0]

    def show_section(self, name: str) -> None:
        if name in SECTIONS:
            QTimer.singleShot(0, lambda: self.scroll_to(SECTIONS.index(name)))

