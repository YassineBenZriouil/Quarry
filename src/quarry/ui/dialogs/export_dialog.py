"""Export dialog: formats, per-format options, destination, naming template preview,
merge, open-after, and "Apply field template…" (template rows -> CSV/XLSX).

Per-format option controls are built from each format's ``fields``
(``export.OptionSpec``: bool -> checkbox, choice -> combo, int -> spin box,
str -> line edit). Last-used values persist per format id in
``Settings.extra["ui"]["export_options"]``.

The dialog is a FlipClock-style sheet: bold title, close ×, uppercase section labels,
and a footer with the field-template action on the left, Cancel and the primary
Export on the right.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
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
from quarry.ui import motion
from quarry.ui.dialogs.sheet import Sheet
from quarry.ui.services import FormatInfo, OptionField
from quarry.ui.theme import restyle
from quarry.ui.views.inspector import default_output_dir, render_template, template_problem
from quarry.ui.widgets.common import ClickableFrame, button, divider, field, hbox, label, vbox
from quarry.ui.workers import run_task

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow


class FormatCard(ClickableFrame):
    def __init__(self, info: FormatInfo) -> None:
        super().__init__()
        self.info = info
        self.setObjectName("FormatCard")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(f"{info.label} ({info.extension})")
        self.setAccessibleDescription(info.description)
        self.setToolTip(info.description)
        lay = hbox(self, (12, 8, 10, 8), 10)
        col = vbox(spacing=0)
        name, _, more = info.label.partition(" (")
        self.name = label(name, "value")
        col.addWidget(self.name)
        col.addWidget(label(info.extension + (f" · {more.rstrip(')')}" if more else ""),
                            "caption"))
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
        lay = vbox(self, (0, 4, 0, 8), 8)
        lay.addWidget(label(info.label, "title"))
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
                form.addRow(label(f.label, "label"), w)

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


class ExportDialog(Sheet):
    def __init__(self, win: MainWindow, results: list[ExtractionResult],
                 parent: QWidget | None = None) -> None:
        n = len(results)
        super().__init__(parent or win, f"Export {n} document{'s' if n != 1 else ''}",
                         width=640)
        self.win = win
        self.results = results
        self.setWindowTitle("Export")
        self.setAccessibleName("Export dialog")
        lay = self.body
        lay.setSpacing(12)
        lay.addWidget(label("Formats", "label"))
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.cards: list[FormatCard] = []
        chosen = set(win.state.ui("export_formats") or ["txt"])
        for i, f in enumerate(win.services.export_formats()):
            card = FormatCard(f)
            card.check.setChecked(f.id in chosen)
            card.check.toggled.connect(lambda *_: self._update())
            grid.addWidget(card, i // 3, i % 3)
            self.cards.append(card)
        lay.addLayout(grid)

        saved_all = win.state.ui("export_options") or {}
        self.options_title = label("Format options", "label")
        lay.addSpacing(4)
        lay.addWidget(self.options_title)
        holder = QWidget()
        hl = vbox(holder, (0, 0, 8, 0), 8)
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
        self.options_area.setObjectName("ViewScroll")
        self.options_area.setWidgetResizable(True)
        self.options_area.setFrameShape(QFrame.Shape.NoFrame)
        self.options_area.setWidget(holder)
        self.options_area.setMinimumHeight(150)
        self.options_area.setMaximumHeight(240)
        lay.addWidget(self.options_area)

        lay.addWidget(divider())
        row = hbox(spacing=8)
        self.dest = QLineEdit(str(default_output_dir(win.state.settings.last_export_dir)))
        self.dest.setAccessibleName("Destination folder")
        self.dest.textChanged.connect(lambda *_: self._update())
        row.addWidget(self.dest, 1)
        row.addWidget(button("Browse…", on_click=self._browse,
                             accessible="Choose destination folder"))
        lay.addLayout(field("Destination", row))
        self.template = QLineEdit(str(win.state.ui("name_template") or "{name}"))
        self.template.setAccessibleName("File name template")
        self.template.setToolTip("Tokens: {name} original name, {date} today, {format}")
        self.template.textChanged.connect(lambda *_: self._update())
        self.preview = label("", "body", wrap=True)
        self.preview.setAccessibleName("File name preview")
        lay.addLayout(field("File names", self.template, hint=self.preview))
        checks = hbox(spacing=24)
        self.merge = QCheckBox("Merge into one file per format")
        self.merge.setChecked(bool(win.state.ui("merge_exports")) and n > 1)
        self.merge.setEnabled(n > 1)
        self.merge.toggled.connect(lambda *_: self._update())
        checks.addWidget(self.merge)
        self.open_after = QCheckBox("Open the folder when done")
        self.open_after.setChecked(bool(win.state.ui("open_after_export")))
        checks.addWidget(self.open_after)
        checks.addStretch(1)
        lay.addLayout(checks)
        self.error = label("", "body", tone="danger", wrap=True)
        lay.addWidget(self.error)

        self.template_btn = button(
            "Apply field template…", variant="ghost", on_click=self.choose_template,
            accessible="Apply a field template and save the fields as CSV or Excel",
            tooltip="Extract your own fields (e.g. Invoice total) from every document "
                    "with a template file, one row per document")
        self.footer.addWidget(self.template_btn)
        self.footer.addStretch(1)
        self.add_cancel()
        self.ok = self.add_primary("Export", on_click=self.accept)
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
        problem = template_problem(self.template.text())
        was_invalid = self.template.property("invalid") == "true"
        restyle(self.template, invalid=problem is not None)
        if problem is not None and not was_invalid:
            motion.shake(self.template)
        self.preview.setText(problem or (("Example: " + ", ".join(names)) if names else ""))
        restyle(self.preview, tone="danger" if problem else "")
        ok = bool(fmts) and bool(self.dest.text().strip()) and problem is None
        self.ok.setEnabled(ok)
        self.error.setText("" if fmts else "Pick at least one format.")
        self.error.setVisible(bool(self.error.text()))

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
            self.error.hide()
            self.win.toast(f"Fields saved to {path.name}", "success",
                           action=("Show", lambda: _reveal(path)))
            if on_done is not None:
                on_done(path)

        def failed(err: str) -> None:
            self.template_btn.setEnabled(True)
            self.error.setText(f"Field template failed: {err}")
            self.error.show()

        run_task(lambda: svc.apply_template(results, template, out), done, failed)


def _reveal(path: Path) -> None:
    from quarry.core import platform

    platform.open_in_file_manager(path)
