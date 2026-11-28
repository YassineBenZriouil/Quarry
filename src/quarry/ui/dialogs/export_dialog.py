"""Export dialog: formats, per-format options, destination, naming template preview,
merge, open-after, and "Apply field template…" (template rows -> CSV/XLSX).

Per-format option controls are built from each format's ``fields``
(``export.OptionSpec``: bool -> checkbox, choice -> combo, int -> spin box,
str -> line edit). Last-used values persist per format id in
``Settings.extra["ui"]["export_options"]``.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QLineEdit,
    QScrollArea,
    QSpinBox,
    QWidget,
)

from quarry.core.models import ExtractionResult
from quarry.core.pipeline_types import ExportTarget
from quarry.ui.services import FormatInfo, OptionField
from quarry.ui.theme import restyle
from quarry.ui.views.inspector import default_output_dir, render_template
from quarry.ui.widgets.common import ClickableFrame, IconTile, button, hbox, label, vbox
from quarry.ui.workers import run_task

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow


class FormatCard(ClickableFrame):
    def __init__(self, info: FormatInfo) -> None:
        super().__init__()
        self.info = info
        self.setObjectName("PresetCard")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{info.label} ({info.extension})")
        self.setAccessibleDescription(info.description)
        self.setToolTip(info.description)
        lay = hbox(self, (10, 8, 10, 8), 10)
        lay.addWidget(IconTile(info.icon, 28, 16, "accent"))
        col = vbox(spacing=0)
        col.addWidget(label(info.label, "body"))
        col.addWidget(label(info.extension, "caption"))
        lay.addLayout(col, 1)
        self.check = QCheckBox()
        self.check.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.check.setAccessibleName(info.label)
        lay.addWidget(self.check)
        self.clicked.connect(lambda: self.check.setChecked(not self.check.isChecked()))
        self.check.toggled.connect(lambda on: restyle(self, selected=on))

    def checked(self) -> bool:
        return self.check.isChecked()


class OptionsGroup(QFrame):
    """Controls for one format's option fields."""

    def __init__(self, info: FormatInfo, saved: dict[str, Any]) -> None:
        super().__init__()
        self.info = info
        self.setAccessibleName(f"{info.label} options")
        lay = vbox(self, (0, 4, 0, 4), 6)
        lay.addWidget(label(info.label, "body"))
        form = QFormLayout()
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(8)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        lay.addLayout(form)
        self.controls: dict[str, tuple[OptionField, QWidget]] = {}
        for f in info.fields:
            w = self._control(f, saved.get(f.key, f.default))
            w.setAccessibleName(f"{info.label}: {f.label}")
            if f.help:
                w.setToolTip(f.help)
            self.controls[f.key] = (f, w)
            if isinstance(w, QCheckBox):
                form.addRow("", w)
            else:
                form.addRow(f.label, w)

    @staticmethod
    def _control(f: OptionField, value: Any) -> QWidget:
        if f.type == "bool":
            cb = QCheckBox(f.label)
            cb.setChecked(bool(value))
            return cb
        if f.type == "choice":
            combo = QComboBox()
            for c in f.choices:
                combo.addItem(str(c).replace("_", " ").capitalize(), c)
            i = combo.findData(value)
            combo.setCurrentIndex(i if i >= 0 else max(0, combo.findData(f.default)))
            return combo
        if f.type == "int":
            sp = QSpinBox()
            sp.setRange(0, 1_000_000)
            try:
                sp.setValue(int(value))
            except (TypeError, ValueError):
                sp.setValue(int(f.default or 0))
            return sp
        le = QLineEdit("" if value is None else str(value))
        return le

    def values(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        for key, (_f, w) in self.controls.items():
            if isinstance(w, QCheckBox):
                out[key] = w.isChecked()
            elif isinstance(w, QComboBox):
                out[key] = w.currentData()
            elif isinstance(w, QSpinBox):
                out[key] = w.value()
            elif isinstance(w, QLineEdit):
                out[key] = w.text()
        return out

    def control(self, key: str) -> QWidget:
        return self.controls[key][1]


class ExportDialog(QDialog):
    def __init__(self, win: MainWindow, results: list[ExtractionResult],
                 parent: QWidget | None = None) -> None:
        super().__init__(parent or win)
        self.win = win
        self.results = results
        n = len(results)
        self.setWindowTitle("Export")
        self.setModal(True)
        self.setMinimumWidth(640)
        self.setAccessibleName("Export dialog")
        lay = vbox(self, (24, 20, 24, 20), 14)
        lay.addWidget(label(f"Export {n} document{'s' if n != 1 else ''}", "heading"))
        lay.addWidget(label("Choose one or more formats.", "muted"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.cards: list[FormatCard] = []
        chosen = set(win.state.ui("export_formats") or ["txt"])
        for i, f in enumerate(win.services.export_formats()):
            card = FormatCard(f)
            card.check.setChecked(f.id in chosen)
            card.check.toggled.connect(lambda *_: self._update())
            grid.addWidget(card, i // 2, i % 2)
            self.cards.append(card)
        lay.addLayout(grid)

        saved_all = win.state.ui("export_options") or {}
        self.options_title = label("Format options", "overline")
        lay.addWidget(self.options_title)
        holder = QWidget()
        hl = vbox(holder, (0, 0, 0, 0), 8)
        self.option_groups: dict[str, OptionsGroup] = {}
        for card in self.cards:
            if not card.info.fields:
                continue
            saved = saved_all.get(card.info.id) if isinstance(saved_all, dict) else None
            group = OptionsGroup(card.info, saved if isinstance(saved, dict) else {})
            self.option_groups[card.info.id] = group
            hl.addWidget(group)
        hl.addStretch(1)
        self.options_area = QScrollArea()
        self.options_area.setWidgetResizable(True)
        self.options_area.setFrameShape(QFrame.Shape.NoFrame)
        self.options_area.setWidget(holder)
        self.options_area.setMinimumHeight(170)
        self.options_area.setMaximumHeight(280)
        lay.addWidget(self.options_area)

        sep = QFrame()
        sep.setProperty("role", "divider")
        lay.addWidget(sep)
        lay.addWidget(label("Destination", "overline"))
        row = hbox(spacing=6)
        self.dest = QLineEdit(str(default_output_dir(win.state.settings.last_export_dir)))
        self.dest.setAccessibleName("Destination folder")
        self.dest.textChanged.connect(lambda *_: self._update())
        row.addWidget(self.dest, 1)
        row.addWidget(button("Browse…", "folder", on_click=self._browse,
                             accessible="Choose destination folder"))
        lay.addLayout(row)
        lay.addWidget(label("File names", "overline"))
        self.template = QLineEdit(str(win.state.ui("name_template") or "{name}"))
        self.template.setAccessibleName("File name template")
        self.template.setToolTip("Tokens: {name} original name, {date} today, {format}")
        self.template.textChanged.connect(lambda *_: self._update())
        lay.addWidget(self.template)
        self.preview = label("", "caption", wrap=True)
        self.preview.setAccessibleName("File name preview")
        lay.addWidget(self.preview)
        self.merge = QCheckBox("Merge all documents into one file per format")
        self.merge.setChecked(bool(win.state.ui("merge_exports")) and n > 1)
        self.merge.setEnabled(n > 1)
        self.merge.toggled.connect(lambda *_: self._update())
        lay.addWidget(self.merge)
        self.open_after = QCheckBox("Open the folder when done")
        self.open_after.setChecked(bool(win.state.ui("open_after_export")))
        lay.addWidget(self.open_after)
        self.error = label("", "caption", tone="danger", wrap=True)
        lay.addWidget(self.error)
        btns = hbox(spacing=8)
        self.template_btn = button(
            "Apply field template…", "table", on_click=self.choose_template,
            accessible="Apply a field template and save the fields as CSV or Excel",
            tooltip="Extract your own fields (e.g. Invoice total) from every document "
                    "with a template file, one row per document")
        btns.addWidget(self.template_btn)
        btns.addStretch(1)
        btns.addWidget(button("Cancel", on_click=self.reject))
        self.ok = button("Export", "export", variant="primary", on_click=self.accept)
        self.ok.setDefault(True)
        btns.addWidget(self.ok)
        lay.addLayout(btns)
        self._update()

    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Choose destination", self.dest.text())
        if d:
            self.dest.setText(str(Path(d)))

    def selected_formats(self) -> list[FormatInfo]:
        return [c.info for c in self.cards if c.checked()]

    def format_options(self, fmt_id: str) -> dict[str, Any]:
        """Current values of one format's option controls (empty when it has none)."""
        g = self.option_groups.get(fmt_id)
        return g.values() if g is not None else {}

    def _update(self) -> None:
        fmts = self.selected_formats()
        shown = 0
        for fid, g in self.option_groups.items():
            on = any(f.id == fid for f in fmts)
            g.setVisible(on)
            shown += on
        self.options_title.setVisible(bool(shown))
        self.options_area.setVisible(bool(shown))
        sample = Path(self.results[0].document.source_path).name if self.results else "document"
        names = []
        for f in fmts[:4]:
            if self.merge.isChecked() or f.options.get("single_file"):
                names.append("extracted_text.txt" if f.id == "classic"
                             else f"quarry-merged{f.extension}")
            else:
                names.append(render_template(self.template.text(), sample, f.id) + f.extension)
        self.preview.setText(("Example: " + ", ".join(names)) if names else "")
        ok = bool(fmts) and bool(self.dest.text().strip())
        self.ok.setEnabled(ok)
        self.error.setText("" if fmts else "Pick at least one format.")

    def targets(self) -> list[ExportTarget]:
        out = Path(self.dest.text().strip())
        targets = []
        for f in self.selected_formats():
            opts = {**self.format_options(f.id), **f.options}  # fixed choice options win
            opts["name_template"] = self.template.text() or "{name}"
            if self.merge.isChecked() or opts.get("single_file"):
                opts["single_file"] = True
                name = "extracted_text.txt" if f.id == "classic" else f"quarry-merged{f.extension}"
                targets.append(ExportTarget(f.format, out / name, opts))
            else:
                targets.append(ExportTarget(f.format, out, opts))
        return targets

    def accept(self) -> None:
        st = self.win.state
        st.set_ui("export_formats", [f.id for f in self.selected_formats()])
        saved = dict(st.ui("export_options") or {})
        for fid in self.option_groups:
            saved[fid] = self.format_options(fid)
        st.set_ui("export_options", saved)
        st.set_ui("name_template", self.template.text() or "{name}")
        st.set_ui("merge_exports", self.merge.isChecked())
        st.set_ui("open_after_export", self.open_after.isChecked())
        st.set("last_export_dir", self.dest.text().strip())
        super().accept()

    # ---------------------------------------------------------------- field template
    def choose_template(self) -> None:
        """Pick a template JSON, then where to save the rows (CSV or Excel)."""
        start = str(self.win.state.ui("last_template") or "")
        tpl, _ = QFileDialog.getOpenFileName(self, "Choose a field template", start,
                                             "Field templates (*.json);;All files (*)")
        if not tpl:
            return
        dest_dir = self.dest.text().strip() or str(Path.home())
        out, _ = QFileDialog.getSaveFileName(
            self, "Save fields as", str(Path(dest_dir) / "fields.csv"),
            "CSV (*.csv);;Excel workbook (*.xlsx);;JSON (*.json)")
        if not out:
            return
        self.apply_template(Path(tpl), Path(out))

    def apply_template(self, template: Path, out: Path,
                       on_done: Any = None) -> None:
        """Run ``template`` over the dialog's documents in the background and write
        ``out`` (format from its suffix; ``.csv`` when it has none)."""
        if out.suffix.lower() not in (".csv", ".xlsx", ".json"):
            out = out.with_suffix(".csv")
        self.win.state.set_ui("last_template", str(template))
        results, svc = list(self.results), self.win.services
        self.template_btn.setEnabled(False)

        def done(path: Path) -> None:
            self.template_btn.setEnabled(True)
            self.error.setText("")
            self.win.toast(f"Fields saved to {path.name}", "success",
                           action=("Show", lambda: _reveal(path)))
            if on_done is not None:
                on_done(path)

        def failed(err: str) -> None:
            self.template_btn.setEnabled(True)
            self.error.setText(f"Field template failed: {err}")

        run_task(lambda: svc.apply_template(results, template, out), done, failed)


def _reveal(path: Path) -> None:
    from quarry.core import platform

    platform.open_in_file_manager(path)
