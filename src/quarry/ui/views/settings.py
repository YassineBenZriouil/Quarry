"""Settings, laid out like FlipClock's Options dialog.

Sections (DISPLAY, OCR, PROCESSING, LIBRARY, PRIVACY, ABOUT) are cards with an
uppercase section label. Each row has an uppercase label on the left and its
control on the right, with hairlines between rows. Mode switches (theme Dark /
Light / Auto, interface size, On / Off) are segmented. Everything saves as you go.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QLabel,
    QLayout,
    QLineEdit,
    QSizePolicy,
    QSpinBox,
    QWidget,
)

from quarry import __version__
from quarry.core import platform
from quarry.core import settings as core_settings
from quarry.ui import motion
from quarry.ui.dialogs.sheet import confirm
from quarry.ui.theme import restyle
from quarry.ui.views.base import View, scroll_column
from quarry.ui.views.home import WINDOWS_TESSERACT_URL
from quarry.ui.widgets.common import (
    Card,
    CopyButton,
    OnOff,
    ResultRow,
    Segmented,
    button,
    divider,
    hbox,
    label,
    vbox,
)
from quarry.ui.widgets.language_picker import LanguagePicker

# Canonical core key (quarry.core.engines.trocr.DOWNLOAD_SETTING) in Settings.extra.
DOWNLOAD_SETTING = "allow_model_downloads"

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow

SECTIONS = ["Display", "OCR", "Processing", "Library", "Privacy", "About"]
SCALES = [(0.9, "90%"), (1.0, "100%"), (1.1, "110%"), (1.25, "125%"), (1.5, "150%")]
LABEL_W = 156  # FlipClock row-label column
CONTROL_W = 300  # comfortable width for combos and path fields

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


class SettingsSection(Card):
    """A card with an uppercase section label and FlipClock option rows."""

    def __init__(self, title: str) -> None:
        super().__init__(title, spacing=0)
        self.body.addSpacing(8)
        self._rows = 0

    def row(self, text: str, control: QWidget | QLayout | None = None, *,
            note: QWidget | None = None, full: bool = False) -> QWidget:
        """``text`` on the left (uppercase micro-label), ``control`` right-aligned."""
        if self._rows:
            self.body.addWidget(divider())
        self._rows += 1
        w = QWidget()
        col = vbox(w, (0, 12, 0, 12), 8)
        line = hbox(spacing=16)
        lb = label(text, "label")
        lb.setFixedWidth(LABEL_W)
        lb.setWordWrap(True)
        line.addWidget(lb, 0, Qt.AlignmentFlag.AlignVCenter)
        if control is not None:
            if not full:
                line.addStretch(1)
            if isinstance(control, QLayout):
                line.addLayout(control, 1 if full else 0)
            else:
                line.addWidget(control, 1 if full else 0)
                lb.setBuddy(control)
        else:
            line.addStretch(1)
        col.addLayout(line)
        if note is not None:
            col.addWidget(note)
        self.body.addWidget(w)
        return w

    def text(self, w: QWidget) -> None:
        """A full-width paragraph row (no label)."""
        if self._rows:
            self.body.addWidget(divider())
        self._rows += 1
        holder = QWidget()
        vbox(holder, (0, 12, 0, 12)).addWidget(w)
        self.body.addWidget(holder)


def _sized(w: QWidget, width: int = CONTROL_W) -> QWidget:
    w.setFixedWidth(width)
    return w


class SettingsView(View):
    nav_key = "settings"

    def __init__(self, win: MainWindow) -> None:
        super().__init__(win, "Settings", "Saved automatically")
        self.state = win.state
        self.scroll, self.col, _content = scroll_column(680, spacing=16)
        self.body_layout.addWidget(self.scroll)
        self.cards: list[SettingsSection] = []
        self._build_display()
        self._build_ocr()
        self._build_processing()
        self._build_library()
        self._build_privacy()
        self._build_about()
        self.col.addStretch(1)

    def _card(self, title: str, hint: str = "") -> SettingsSection:
        c = SettingsSection(title)
        if hint:
            c.body.addWidget(label(hint, "body", wrap=True))
            c.body.addSpacing(4)
        self.col.addWidget(c)
        self.cards.append(c)
        return c

    # ------------------------------------------------------------------ display
    def _build_display(self) -> None:
        c = self._card("Display")
        self.theme_switch = Segmented([("dark", "Dark"), ("light", "Light"), ("system", "Auto")],
                                      accessible="Theme")
        self.theme_switch.changed.connect(lambda k: self.state.apply_theme(k))
        self.theme_buttons = self.theme_switch.buttons
        c.row("Theme", self.theme_switch)
        self.scale_switch = Segmented([(t, t) for _v, t in SCALES], accessible="Interface size")
        self.scale_switch.changed.connect(lambda _t: self._scale_changed())
        c.row("Interface size", self.scale_switch)
        self.reduce_motion = OnOff("Reduce motion")
        self.reduce_motion.setToolTip("Turn off the remaining small animations")
        self.reduce_motion.toggled.connect(self._motion_changed)
        os_note = label("Your system asks for reduced motion, so Quarry already uses it.",
                        "body", wrap=True)
        os_note.setVisible(motion.os_prefers_reduced_motion())
        c.row("Reduce motion", self.reduce_motion, note=os_note)

    @property
    def scale(self) -> Segmented:  # older name
        return self.scale_switch

    def _scale_changed(self) -> None:
        text = self.scale_switch.value()
        v = next((v for v, t in SCALES if t == text), 1.0)
        if abs(v - float(self.state.ui("ui_scale") or 1.0)) > 1e-6:
            self.state.set_ui("ui_scale", v)
            self.state.apply_theme()

    def _motion_changed(self, on: bool) -> None:
        self.state.set_ui("reduce_motion", on)
        motion.set_reduced_motion(on)

    # ------------------------------------------------------------------ OCR
    def _build_ocr(self) -> None:
        c = self._card("OCR", "Used for new jobs. Each job can override them.")
        self.engine = QComboBox()
        self.engine.setAccessibleName("Default engine")
        self.engine.currentIndexChanged.connect(self._engine_changed)
        c.row("Engine", _sized(self.engine))
        self.langs = LanguagePicker()
        self.langs.set_help(self.win.services.language_install_help())
        self.langs.changed.connect(lambda codes: self.state.set("languages", list(codes)))
        c.row("Languages", _sized(self.langs))

        path_row = hbox(spacing=8)
        self.tess_path = QLineEdit()
        self.tess_path.setAccessibleName("Tesseract path")
        self.tess_path.setPlaceholderText("Detected automatically")
        self.tess_path.textChanged.connect(lambda *_: self._validate_timer.start())
        path_row.addWidget(self.tess_path, 1)
        path_row.addWidget(button("Detect", on_click=self.detect_tesseract,
                                  accessible="Detect Tesseract automatically"))
        path_row.addWidget(button("Browse…", on_click=self.browse_tesseract,
                                  accessible="Browse for the Tesseract program"))
        self.tess_status = label("", "body", wrap=True)
        self.tess_status.setAccessibleName("Tesseract status")
        c.row("Tesseract", path_row, note=self.tess_status, full=True)

        data_row = hbox(spacing=8)
        self.tessdata = QLineEdit()
        self.tessdata.setAccessibleName("Tessdata folder")
        self.tessdata.setPlaceholderText("Tesseract's own folder")
        self.tessdata.setToolTip("Folder with the *.traineddata language files. Leave empty "
                                 "to use the one that comes with Tesseract.")
        self.tessdata.editingFinished.connect(self.apply_tessdata)
        data_row.addWidget(self.tessdata, 1)
        data_row.addWidget(button("Browse…", on_click=self.browse_tessdata,
                                  accessible="Browse for the tessdata folder"))
        self.tessdata_status = label("", "body", wrap=True)
        self.tessdata_status.setAccessibleName("Tessdata folder status")
        self.tessdata_status.hide()
        c.row("Tessdata folder", data_row, note=self.tessdata_status, full=True)

        if platform.IS_MAC:
            hint = "Install with Homebrew: brew install tesseract tesseract-lang"
        elif platform.IS_WINDOWS:
            hint = "Install with the UB Mannheim installer and tick the languages you need."
        else:
            hint = "Install the tesseract-ocr package and the language packs you need."
        hl = label(hint, "body", wrap=True, selectable=True)
        if platform.IS_WINDOWS:
            box = QWidget()
            bl = vbox(box, spacing=10)
            bl.addWidget(hl)
            bl.addWidget(button("Open installer page", size="sm",
                                on_click=lambda: QDesktopServices.openUrl(
                                    QUrl(WINDOWS_TESSERACT_URL))), 0, Qt.AlignmentFlag.AlignLeft)
            c.text(box)
        else:
            c.text(hl)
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

    def _mark_invalid(self, edit: QLineEdit, invalid: bool) -> None:
        """Red border plus LTB's error shake when a field turns invalid."""
        was = edit.property("invalid") == "true"
        restyle(edit, invalid=invalid)
        if invalid and not was:
            motion.shake(edit)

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
                self.tessdata_status.show()
                restyle(self.tessdata_status, tone="danger")
                self._mark_invalid(self.tessdata, True)
                return
            new = str(folder)
            self.tessdata_status.setText(f"{n} language file{'s' if n != 1 else ''} found.")
            self.tessdata_status.show()
            restyle(self.tessdata_status, tone="")
        else:
            self.tessdata_status.setText("")
            self.tessdata_status.hide()
        self._mark_invalid(self.tessdata, False)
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
            restyle(self.tess_status, tone="")
            self._mark_invalid(self.tess_path, False)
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
            self._mark_invalid(self.tess_path, bool(text))

    # ------------------------------------------------------------------ processing
    def _build_processing(self) -> None:
        c = self._card("Processing")
        self.parallel = QSpinBox()
        self.parallel.setRange(1, max(1, min(8, os.cpu_count() or 1)))
        self.parallel.setAccessibleName("Files processed at the same time")
        self.parallel.setToolTip("More is faster on big batches but uses more memory")
        self.parallel.valueChanged.connect(self._parallel_changed)
        c.row("Files at once", _sized(self.parallel, 120))
        self.dpi = QSpinBox()
        self.dpi.setRange(72, 600)
        self.dpi.setSingleStep(50)
        self.dpi.setSuffix(" dpi")
        self.dpi.setAccessibleName("Render PDFs at")
        self.dpi.valueChanged.connect(lambda v: self.state.set("dpi", int(v)))
        c.row("Render PDFs at", _sized(self.dpi, 120))
        self.cache = OnOff("Keep a cache of rendered pages")
        self.cache.toggled.connect(lambda on: self.state.set_ui("cache_enabled", on))
        cache_row = hbox(spacing=8)
        cache_row.addWidget(button("Clear cache", variant="ghost", size="sm",
                                   on_click=self.clear_cache))
        cache_row.addWidget(self.cache)
        c.row("Page cache", cache_row)

    def _parallel_changed(self, v: int) -> None:
        self.state.set_ui("parallel_jobs", int(v))
        self.win.queue.set_parallel(int(v))

    def clear_cache(self) -> None:
        d = core_settings.cache_dir()
        for child in d.iterdir():
            try:
                if child.is_dir():
                    shutil.rmtree(child)
                else:
                    child.unlink()
            except OSError:
                continue
        self.win.thumbs.invalidate()
        self.win.toast("Cache cleared", "success", timeout_ms=2500)

    # ------------------------------------------------------------------ library
    def _build_library(self) -> None:
        c = self._card("Library")
        loc = hbox(spacing=8)
        self.lib_path = label(str(core_settings.library_db_path()), "mono", selectable=True)
        self.lib_path.setWordWrap(True)
        self.lib_path.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        loc.addWidget(self.lib_path, 1)
        loc.addWidget(button("Show", variant="ghost", size="sm",
                             on_click=lambda: platform.open_in_file_manager(
                                 core_settings.data_dir(), reveal=False),
                             accessible="Show library folder"))
        c.row("Location", loc, full=True)
        self.save_lib = OnOff("Save new results to the library")
        self.save_lib.toggled.connect(lambda on: self.state.set("save_to_library", on))
        c.row("Save new results", self.save_lib)
        acts = hbox(spacing=8)
        acts.addWidget(button("Back up…", size="sm", on_click=self.backup))
        acts.addWidget(button("Compact", size="sm", on_click=self.vacuum,
                              tooltip="Reclaim space after deleting documents"))
        acts.addWidget(button("Clear library…", variant="danger", size="sm",
                              on_click=self.clear))
        c.row("Maintenance", acts)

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
        if confirm(self, "Clear library", "Delete every document from the library?",
                   "Your original files and exported files are not touched. This can't be "
                   "undone; make a backup first if unsure.", action="Delete all"):
            self.win.services.library_clear()
            self.win.toast("Library cleared", "success")

    # ------------------------------------------------------------------ privacy
    def _build_privacy(self) -> None:
        c = self._card("Privacy")
        c.text(label("Quarry runs on this computer. Images, PDFs and extracted text are never "
                     "uploaded. There is no telemetry and no update check.", "value", wrap=True))
        self.downloads = OnOff("Allow downloading OCR models when I ask for them")
        self.downloads.setToolTip("Off by default. Quarry never downloads anything on its own.")
        self.downloads.toggled.connect(lambda on: self.state.set_core_extra(DOWNLOAD_SETTING, on))
        models = label(f"Models folder: {core_settings.models_dir()}", "body", wrap=True,
                       selectable=True)
        c.row("Model downloads", self.downloads, note=models)

    # ------------------------------------------------------------------ about
    def _build_about(self) -> None:
        c = self._card("About")
        top = hbox(spacing=14)
        self.lockup = QLabel()
        self.lockup.setFixedSize(40, 40)
        top.addWidget(self.lockup)
        col = vbox(spacing=2)
        col.addWidget(label("Quarry", "title"))
        col.addWidget(label(f"Version {__version__}", "label"))
        top.addLayout(col, 1)
        top.addWidget(CopyButton(self.win.diagnostics_text, "Copy diagnostics",
                                 accessible="Copy diagnostics report",
                                 tooltip="Copy a diagnostics report for a bug report"),
                      0, Qt.AlignmentFlag.AlignVCenter)
        holder = QWidget()
        hl = vbox(holder, (0, 4, 0, 12), 12)
        hl.addLayout(top)
        hl.addWidget(label("Get the text out. Text and tables from any image or PDF, on your "
                           "own machine.", "value", wrap=True))
        c.body.addWidget(holder)
        c.body.addWidget(divider())
        lic = QWidget()
        ll = vbox(lic, (0, 12, 0, 0), 10)
        ll.addWidget(label("Open-source components", "label"))
        for name, text, url in LICENSES:
            row = ResultRow(name, text + (f' · <a href="{url}">website</a>' if url else ""))
            row.value.setTextFormat(Qt.TextFormat.RichText)
            row.value.setOpenExternalLinks(True)
            row.value.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
            row.label.setMinimumWidth(row.label.sizeHint().width())
            ll.addWidget(row)
        c.body.addWidget(lic)
        self._paint_lockup()

    def _paint_lockup(self) -> None:
        from quarry.ui.theme import current_theme
        from quarry.ui.theme.icons import brand_dir

        name = "quarry-mark-dark.svg" if current_theme() == "dark" else "quarry-mark.svg"
        r = QSvgRenderer(str(brand_dir() / name))
        dpr = 2.0
        pm = QPixmap(int(40 * dpr), int(40 * dpr))
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        r.render(p, QRectF(0, 0, 40 * dpr, 40 * dpr))
        p.end()
        pm.setDevicePixelRatio(dpr)
        self.lockup.setPixmap(pm)

    # ------------------------------------------------------------------ nav / load
    def scroll_to(self, i: int) -> None:
        self.scroll.verticalScrollBar().setValue(max(0, self.cards[i].y() - 16))

    def load(self) -> None:
        s = self.state.settings
        self.theme_switch.set_value(s.theme if s.theme in self.theme_switch.buttons
                                    else "system")
        cur = float(self.state.ui("ui_scale") or 1.0)
        i = min(range(len(SCALES)), key=lambda i: abs(SCALES[i][0] - cur))
        self.scale_switch.set_value(SCALES[i][1])
        self.reduce_motion.set_value("on" if self.state.ui("reduce_motion") else "off")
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
        self.cache.set_value("on" if self.state.ui("cache_enabled") else "off")
        self.save_lib.set_value("on" if s.save_to_library else "off")
        self.downloads.set_value("on" if self.state.core_extra(DOWNLOAD_SETTING, False)
                                 else "off")
        self._paint_lockup()

    def on_shown(self) -> None:
        self.load()

    def focus_target(self) -> QWidget | None:
        return self.theme_switch.buttons[self.theme_switch.value()]

    def show_section(self, name: str) -> None:
        names = [n.lower() for n in SECTIONS]
        if name.lower() in names:
            QTimer.singleShot(0, lambda: self.scroll_to(names.index(name.lower())))
