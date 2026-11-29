"""Job setup side sheet: engine, languages, enhancement (live preview), PDF, extraction,
export targets, library. Builds the JobSpec for the queue."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QImage, QPixmap, QStandardItemModel
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QScrollArea,
    QSizePolicy,
    QWidget,
)

from quarry.core import platform
from quarry.core.engines.base import OcrOptions
from quarry.core.pipeline_types import (
    EnhanceOptions,
    EnhancePreset,
    ExportTarget,
    JobSpec,
    PdfMode,
)
from quarry.ui import motion
from quarry.ui.presets import JobPreset, preset
from quarry.ui.services import FormatInfo, is_classic
from quarry.ui.theme import restyle
from quarry.ui.views.base import PAD_X
from quarry.ui.widgets.common import Card, button, field, hbox, label, vbox
from quarry.ui.widgets.language_picker import LanguagePicker
from quarry.ui.workers import run_task

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow

ENHANCE_LABELS = {
    EnhancePreset.AUTO: "Automatic",
    EnhancePreset.DOCUMENT: "Clean scan",
    EnhancePreset.PHOTO: "Phone photo",
    EnhancePreset.RECEIPT: "Receipt",
    EnhancePreset.HANDWRITING: "Handwriting",
    EnhancePreset.NONE: "None (original image)",
}
FLAG_LABELS = {
    "deskew": "Straighten (deskew)",
    "auto_rotate": "Fix rotation",
    "denoise": "Remove noise",
    "contrast": "Boost contrast",
    "binarize": "Black and white",
    "upscale": "Upscale small text",
}
PDF_LABELS = {
    PdfMode.AUTO: "Use text layer when present",
    PdfMode.TEXT_LAYER: "Text layer only (fastest)",
    PdfMode.OCR: "Always OCR (ignore text layer)",
}


def default_output_dir(last: str | None) -> Path:
    if last:
        return Path(last)
    return Path.home() / "Documents" / "Quarry"


TEMPLATE_TOKENS = ("{name}", "{date}", "{format}")


def render_template(template: str, name: str, fmt: str) -> str:
    stem = Path(name).stem
    out = (template or "{name}").replace("{name}", stem)
    out = out.replace("{date}", datetime.now().strftime("%Y-%m-%d"))
    out = out.replace("{format}", fmt)
    return platform.sanitize_filename(out) or stem


def template_problem(template: str) -> str | None:
    """Why a file name template can't be used, or None when it's fine."""
    t = template.strip()
    if not t:
        return None  # empty means "{name}"
    if "/" in t or "\\" in t:
        return "File names can't contain / or \\."
    unknown = [m for m in re.findall(r"\{[^{}]*\}", t) if m not in TEMPLATE_TOKENS]
    if unknown:
        return f"Unknown token {unknown[0]}. Use {{name}}, {{date}} or {{format}}."
    if t.count("{") != t.count("}"):
        return "A { or } is missing."
    return None


class PreviewWell(QFrame):
    def __init__(self, caption: str) -> None:
        super().__init__()
        self.setObjectName("PreviewWell")
        self.setProperty("role", "well")
        lay = vbox(self, (8, 8, 8, 6), 4)
        self.img = QLabel()
        self.img.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.img.setMinimumSize(110, 140)
        self.img.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.img.setAccessibleName(f"{caption} preview")
        lay.addWidget(self.img, 1)
        cap = label(caption, "caption")
        cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(cap)

    def set_image(self, img: QImage | None) -> None:
        if img is None or img.isNull():
            self.img.setPixmap(QPixmap())
            self.img.setText("")
            return
        pm = QPixmap.fromImage(img)
        w = max(60, self.img.width() - 4)
        h = max(60, self.img.height() - 4)
        self.img.setPixmap(pm.scaled(QSize(w, h), Qt.AspectRatioMode.KeepAspectRatio,
                                     Qt.TransformationMode.SmoothTransformation))


class Section(Card):
    """A settings card with an uppercase label (LTB card + field label)."""

    def __init__(self, title: str, hint: str = "") -> None:
        super().__init__(title, spacing=16)
        self.lay = self.body
        if hint:
            self.lay.addWidget(label(hint, "body", wrap=True))


class JobSetupPanel(QWidget):
    """The job settings column on the Import page (cards with uppercase field labels)."""

    startRequested = Signal()  # noqa: N815
    changed = Signal()

    def __init__(self, win: MainWindow) -> None:
        super().__init__()
        self.win = win
        self.state = win.state
        self.services = win.services
        self.setAccessibleName("Job setup")
        self.setMinimumWidth(340)
        self.setMaximumWidth(460)
        self._files: list[Path] = []
        self._preview_src: QImage | None = None
        self._preview_token = 0
        self._formats: list[FormatInfo] = []
        self.current_preset = "quick"

        outer = vbox(self)
        scroll = QScrollArea()
        scroll.setObjectName("ViewScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content = QWidget()
        self.form = vbox(content, (12, 0, PAD_X, PAD_X), 16)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

        # the summary line is shown in the Import page header
        self.summary = label("", "body", parent=self)
        self.summary.hide()
        self.start = button("Extract text", variant="primary",
                            shortcut="Ctrl+Return", accessible="Start extraction",
                            on_click=self.startRequested.emit)

        self._build_engine()
        self._build_enhance()
        self._build_extract()
        self._build_export()
        self.form.addStretch(1)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(250)
        self._preview_timer.timeout.connect(self._update_preview)
        self.load_defaults()

    # ------------------------------------------------------------------ building
    def _combo(self, name: str) -> QComboBox:
        c = QComboBox()
        c.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        c.setMinimumContentsLength(8)
        c.setAccessibleName(name)
        c.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        c.currentIndexChanged.connect(lambda *_: self._on_changed())
        return c

    def _build_engine(self) -> None:
        sec = Section("Recognition")
        self.engine = self._combo("OCR engine")
        self.engine.setToolTip("Which recognizer reads the text")
        self.engine.currentIndexChanged.connect(lambda *_: self._refresh_languages())
        sec.lay.addLayout(field("Engine", self.engine))
        self.langs = LanguagePicker()
        self.langs.set_help(self.services.language_install_help())
        self.langs.changed.connect(lambda *_: self._on_changed())
        sec.lay.addLayout(field("Languages", self.langs))
        self.pdf_mode = self._combo("PDF handling")
        for m, t in PDF_LABELS.items():
            self.pdf_mode.addItem(t, m.value)
        sec.lay.addLayout(field("PDFs", self.pdf_mode))
        self.form.addWidget(sec)
        self.populate_engines()

    def populate_engines(self) -> None:
        current = self.engine.currentData()
        self.engine.blockSignals(True)
        self.engine.clear()
        self.engine.addItem("Automatic (best available)", "auto")
        model = self.engine.model()
        assert isinstance(model, QStandardItemModel)
        for e in self.services.engines():
            label_ = e.display_name if e.available else f"{e.display_name} (unavailable)"
            self.engine.addItem(label_, e.name)
            item = model.item(self.engine.count() - 1)
            if not e.available:
                item.setEnabled(False)
                item.setToolTip(e.reason or "Not available on this computer")
            else:
                item.setToolTip(e.display_name)
        idx = self.engine.findData(current) if current else -1
        self.engine.setCurrentIndex(max(0, idx))
        self.engine.blockSignals(False)
        self._refresh_languages()

    def _refresh_languages(self) -> None:
        eng = self.engine.currentData() or "auto"
        self.langs.set_available(self.services.engine_languages(eng) or ["eng"])

    def _build_enhance(self) -> None:
        sec = Section("Image clean-up")
        self.enhance = self._combo("Enhancement preset")
        for p, t in ENHANCE_LABELS.items():
            self.enhance.addItem(t, p.value)
        self.enhance.currentIndexChanged.connect(lambda *_: self._sync_flags())
        sec.lay.addWidget(self.enhance)
        wells = hbox(spacing=12)
        self.before = PreviewWell("Before")
        self.after = PreviewWell("After")
        wells.addWidget(self.before)
        wells.addWidget(self.after)
        self.preview_box = QWidget()
        self.preview_box.setLayout(wells)
        self.preview_empty = label("Add a file to preview the clean-up on its first page.",
                                   "body", wrap=True)
        sec.lay.addWidget(self.preview_box)
        sec.lay.addWidget(self.preview_empty)
        self.hints = label("", "body", wrap=True)
        self.hints.setAccessibleName("Image quality hints")
        self.hints.hide()
        sec.lay.addWidget(self.hints)
        self.preview_box.hide()
        self.adv_toggle = button("Advanced", "chevron-right", variant="ghost", size="sm",
                                 accessible="Show advanced clean-up options", checkable=True)
        self.adv_toggle.toggled.connect(self._toggle_adv)
        sec.lay.addWidget(self.adv_toggle, 0, Qt.AlignmentFlag.AlignLeft)
        self.adv = QWidget()
        grid = QGridLayout(self.adv)
        grid.setContentsMargins(4, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(6)
        self.flags: dict[str, QCheckBox] = {}
        for i, (k, t) in enumerate(FLAG_LABELS.items()):
            cb = QCheckBox(t)
            cb.setAccessibleName(t)
            cb.toggled.connect(lambda *_: self._on_changed(preview=True))
            self.flags[k] = cb
            grid.addWidget(cb, i // 2, i % 2)
        self.adv.hide()
        sec.lay.addWidget(self.adv)
        self.form.addWidget(sec)

    def _toggle_adv(self, on: bool) -> None:
        self.adv.setVisible(on)
        from quarry.ui.app_state import bind_icon

        bind_icon(self.adv_toggle, "chevron-down" if on else "chevron-right", "text_muted", 16,
                  active_role="text")
        self.adv_toggle.setAccessibleName(
            "Hide advanced clean-up options" if on else "Show advanced clean-up options")

    def _sync_flags(self) -> None:
        p = EnhancePreset(self.enhance.currentData() or "auto")
        opts = EnhanceOptions(p)
        for k, cb in self.flags.items():
            cb.blockSignals(True)
            cb.setChecked(opts.effective(k))
            cb.blockSignals(False)
        self._on_changed(preview=True)

    def _build_extract(self) -> None:
        sec = Section("Structure and data")
        sec.lay.setSpacing(8)
        self.tables = QCheckBox("Detect tables")
        self.tables.setToolTip("Find ruled and aligned tables and keep their rows and columns")
        self.entities = QCheckBox("Extract data (dates, totals, emails)")
        self.entities.setToolTip("Find structured values in the text")
        self.handwriting = QCheckBox("Contains handwriting")
        for cb in (self.tables, self.entities, self.handwriting):
            cb.setAccessibleName(cb.text())
            cb.toggled.connect(lambda *_: self._on_changed())
            sec.lay.addWidget(cb)
        self.form.addWidget(sec)

    def _build_export(self) -> None:
        sec = Section("Output")
        self.formats = QListWidget()
        self.formats.setAccessibleName("Export formats")
        self.formats.setIconSize(QSize(16, 16))
        self.formats.itemChanged.connect(lambda *_: self._on_changed())
        sec.lay.addLayout(field("Formats", self.formats))
        row = hbox(spacing=8)
        self.out_dir = QLineEdit()
        self.out_dir.setAccessibleName("Output folder")
        self.out_dir.setPlaceholderText("Output folder")
        self.out_dir.textChanged.connect(lambda *_: self._on_changed())
        row.addWidget(self.out_dir, 1)
        row.addWidget(button("Browse…", on_click=self._browse,
                             accessible="Choose output folder"))
        sec.lay.addLayout(field("Folder", row))
        self.template = QLineEdit()
        self.template.setAccessibleName("File name template")
        self.template.setToolTip("Use {name}, {date} and {format}")
        self.template.textChanged.connect(lambda *_: self._on_changed())
        self.name_preview = label("", "body", wrap=True)
        self.name_preview.setAccessibleName("File name preview")
        sec.lay.addLayout(field("File name", self.template, hint=self.name_preview))
        self.merge = QCheckBox("Merge into one file")
        self.merge.setAccessibleName("Merge into one file")
        self.merge.toggled.connect(lambda *_: self._on_changed())
        self.save_lib = QCheckBox("Save to library (searchable later)")
        self.save_lib.setAccessibleName("Save to library")
        self.save_lib.toggled.connect(lambda *_: self._on_changed())
        checks = vbox(spacing=8)
        checks.addWidget(self.merge)
        checks.addWidget(self.save_lib)
        sec.lay.addLayout(checks)
        self.form.addWidget(sec)
        self._formats = self.services.export_formats()
        self.formats.blockSignals(True)
        for f in self._formats:
            it = QListWidgetItem(f.label)
            it.setData(Qt.ItemDataRole.UserRole, f.id)
            it.setToolTip(f"{f.description} ({f.extension})")
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Unchecked)
            self.formats.addItem(it)
        self.formats.blockSignals(False)
        self.formats.setMaximumHeight(min(9, len(self._formats)) * 32 + 10)

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose output folder", self.out_dir.text())
        if d:
            self.out_dir.setText(str(Path(d)))

    # ------------------------------------------------------------------ state
    def load_defaults(self) -> None:
        s = self.state.settings
        idx = self.engine.findData(s.engine)
        self.engine.setCurrentIndex(max(0, idx))
        self._refresh_languages()
        self.langs.set_selected(s.languages)
        self.pdf_mode.setCurrentIndex(max(0, self.pdf_mode.findData(s.pdf_mode)))
        self.enhance.setCurrentIndex(max(0, self.enhance.findData(s.enhance_preset)))
        self._sync_flags()
        self.tables.setChecked(s.detect_tables)
        self.entities.setChecked(s.extract_entities)
        self.handwriting.setChecked(s.handwriting)
        self.save_lib.setChecked(s.save_to_library)
        self.out_dir.setText(str(default_output_dir(s.last_export_dir)))
        self.template.setText(str(self.state.ui("name_template")))
        self.merge.setChecked(bool(self.state.ui("merge_exports")))
        self.set_checked_formats(list(self.state.ui("export_formats") or []))
        self.apply_preset(preset(str(self.state.ui("active_preset"))), remember=False)

    def set_checked_formats(self, ids: list[str]) -> None:
        self.formats.blockSignals(True)
        for i in range(self.formats.count()):
            it = self.formats.item(i)
            on = it.data(Qt.ItemDataRole.UserRole) in ids
            it.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self.formats.blockSignals(False)
        self._on_changed()

    def checked_formats(self) -> list[str]:
        return [self.formats.item(i).data(Qt.ItemDataRole.UserRole)
                for i in range(self.formats.count())
                if self.formats.item(i).checkState() == Qt.CheckState.Checked]

    def apply_preset(self, p: JobPreset, remember: bool = True) -> None:
        self.current_preset = p.id
        eng = p.engine
        idx = self.engine.findData(eng)
        model = self.engine.model()
        if idx < 0 or (isinstance(model, QStandardItemModel)
                       and not model.item(idx).isEnabled()):
            idx = self.engine.findData("auto")
        self.engine.setCurrentIndex(max(0, idx))
        self.enhance.setCurrentIndex(max(0, self.enhance.findData(p.enhance.value)))
        self.pdf_mode.setCurrentIndex(max(0, self.pdf_mode.findData(p.pdf_mode.value)))
        self.tables.setChecked(p.detect_tables)
        self.entities.setChecked(p.extract_entities)
        self.handwriting.setChecked(p.handwriting)
        self.set_checked_formats(list(p.formats))
        if remember:
            self.state.set_ui("active_preset", p.id)
        self._on_changed(preview=True)

    def set_files(self, files: list[Path]) -> None:
        first_changed = (files[:1] != self._files[:1])
        self._files = list(files)
        if first_changed:
            self._load_preview_source()
        self._on_changed()

    def _on_changed(self, preview: bool = False) -> None:
        if not hasattr(self, "save_lib"):  # still building
            return
        n = len(self._files)
        self.start.setEnabled(n > 0 and template_problem(self.template.text()) is None)
        self.start.setText(f"Extract {n} file{'s' if n != 1 else ''}" if n else "Extract text")
        fmts = self.checked_formats()
        sample = self._files[0].name if self._files else "invoice-0412.pdf"
        problem = template_problem(self.template.text())
        was_invalid = self.template.property("invalid") == "true"
        restyle(self.template, invalid=problem is not None)
        if problem is not None and not was_invalid:
            motion.shake(self.template)
        if problem is not None:
            self.name_preview.setText(problem)
            restyle(self.name_preview, tone="danger")
        elif fmts:
            restyle(self.name_preview, tone="")
            info = {f.id: f for f in self._formats}
            names = []
            for fid in fmts[:3]:
                f = info.get(fid)
                ext = f.extension if f else ""
                if self.merge.isChecked() or (f and f.options.get("single_file")):
                    names.append("extracted_text.txt" if fid == "classic"
                                 else f"quarry-merged{ext}")
                else:
                    names.append(render_template(self.template.text(), sample, fid) + ext)
            self.name_preview.setText("Saves as " + ", ".join(names))
        else:
            restyle(self.name_preview, tone="")
            self.name_preview.setText("No files are written. Results stay in Quarry.")
        engine = self.engine.currentText().replace(" (unavailable)", "")
        self.summary.setText(
            f"{engine} · {self.langs.currentText()} · "
            f"{self.enhance.currentText()} clean-up"
            + (f" · {len(fmts)} format{'s' if len(fmts) != 1 else ''}" if fmts else ""))
        if preview:
            self._preview_timer.start()
        self.changed.emit()

    # ------------------------------------------------------------------ preview
    def _load_preview_source(self) -> None:
        self._preview_token += 1
        token = self._preview_token
        if not self._files:
            self._preview_src = None
            self.preview_box.hide()
            self.preview_empty.show()
            return
        path = self._files[0]
        svc = self.services

        def work() -> tuple[QImage, list[str]]:
            img = svc.render_page(path, 0, 420)
            hints = svc.quality_hints(svc.render_page(path, 0, 1600)) if not img.isNull() \
                else []
            return img, hints

        def done(res: tuple[QImage, list[str]]) -> None:
            img, hints = res
            self.hints.setText("\n".join(hints[:3]))
            self.hints.setVisible(bool(hints))
            if token != self._preview_token:
                return
            self._preview_src = img if not img.isNull() else None
            self.preview_box.setVisible(self._preview_src is not None)
            self.preview_empty.setVisible(self._preview_src is None)
            if self._preview_src is None:
                self.preview_empty.setText("No preview for this file type.")
            self.before.set_image(self._preview_src)
            self._update_preview()

        run_task(work, done)

    def enhance_options(self) -> EnhanceOptions:
        p = EnhancePreset(self.enhance.currentData() or "auto")
        opts = EnhanceOptions(p)
        for k, cb in self.flags.items():
            if cb.isChecked() != opts.effective(k):
                setattr(opts, k, cb.isChecked())
        return opts

    def _update_preview(self) -> None:
        src = self._preview_src
        if src is None:
            return
        self._preview_token += 1
        token = self._preview_token
        opts = self.enhance_options()
        svc = self.services
        run_task(lambda: svc.enhance_preview(src, opts),
                 lambda img: self.after.set_image(img) if token == self._preview_token
                 else None)

    # ------------------------------------------------------------------ output
    def build(self) -> tuple[JobSpec, list[ExportTarget]]:
        """The JobSpec template (no inputs) and batch-level (merged) export targets."""
        s = self.state.settings
        ocr = OcrOptions(languages=self.langs.selected(), handwriting=self.handwriting.isChecked(),
                         dpi=s.dpi, min_confidence=s.min_confidence)
        out_dir = Path(self.out_dir.text().strip() or default_output_dir(s.last_export_dir))
        info = {f.id: f for f in self._formats}
        per_file: list[ExportTarget] = []
        merged: list[ExportTarget] = []
        for fid in self.checked_formats():
            f = info.get(fid)
            if f is None:
                continue
            opts = dict(f.options)
            opts["name_template"] = self.template.text() or "{name}"
            if self.merge.isChecked() or opts.get("single_file"):
                opts["single_file"] = True
                name = "extracted_text.txt" if fid == "classic" else f"quarry-merged{f.extension}"
                merged.append(ExportTarget(f.format, out_dir / name, opts))
            else:
                per_file.append(ExportTarget(f.format, out_dir, opts))
        spec = JobSpec(
            inputs=[],
            engine=self.engine.currentData() or "auto",
            ocr=ocr,
            enhance=self.enhance_options(),
            pdf_mode=PdfMode(self.pdf_mode.currentData() or "auto"),
            detect_tables=self.tables.isChecked(),
            extract_entities=self.entities.isChecked(),
            exports=per_file,
            save_to_library=self.save_lib.isChecked(),
            recursive=True,
        )
        # remember choices for next time
        self.state.set_ui("export_formats", self.checked_formats())
        self.state.set_ui("name_template", self.template.text() or "{name}")
        self.state.set_ui("merge_exports", self.merge.isChecked())
        if self.checked_formats():
            self.state.set("last_export_dir", str(out_dir))
        return spec, merged

    def apply_spec(self, spec: JobSpec) -> None:
        """Load an existing spec (History re-run with edits)."""
        self.engine.setCurrentIndex(max(0, self.engine.findData(spec.engine)))
        self._refresh_languages()
        self.langs.set_selected(list(spec.ocr.languages))
        self.enhance.setCurrentIndex(max(0, self.enhance.findData(spec.enhance.preset.value)))
        for k, cb in self.flags.items():
            cb.setChecked(spec.enhance.effective(k))
        self.pdf_mode.setCurrentIndex(max(0, self.pdf_mode.findData(spec.pdf_mode.value)))
        self.tables.setChecked(spec.detect_tables)
        self.entities.setChecked(spec.extract_entities)
        self.save_lib.setChecked(spec.save_to_library)
        ids = []
        for t in spec.exports:
            ids.append("classic" if is_classic(t) else t.format.value)
            self.out_dir.setText(str(t.path if t.path.suffix == "" else t.path.parent))
        self.set_checked_formats(ids)

