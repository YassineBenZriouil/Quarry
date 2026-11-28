"""Export dialog: formats, destination, naming template preview, merge, open-after."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QLineEdit,
    QWidget,
)

from quarry.core.models import ExtractionResult
from quarry.core.pipeline_types import ExportTarget
from quarry.ui.services import FormatInfo
from quarry.ui.theme import restyle
from quarry.ui.views.inspector import default_output_dir, render_template
from quarry.ui.widgets.common import ClickableFrame, IconTile, button, hbox, label, vbox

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

    def _update(self) -> None:
        fmts = self.selected_formats()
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
            opts = dict(f.options)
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
        st.set_ui("name_template", self.template.text() or "{name}")
        st.set_ui("merge_exports", self.merge.isChecked())
        st.set_ui("open_after_export", self.open_after.isChecked())
        st.set("last_export_dir", self.dest.text().strip())
        super().accept()
