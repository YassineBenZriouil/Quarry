"""History: finished jobs with settings summary, duration, counts and re-run."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHeaderView,
    QMessageBox,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from quarry.core.pipeline_types import JobSpec
from quarry.ui.history_store import JobRecord
from quarry.ui.presets import languages_summary, preset
from quarry.ui.services import is_classic
from quarry.ui.views.base import View
from quarry.ui.widgets.common import EmptyState, button, hbox, human_duration, label, vbox

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow


def settings_summary(spec: dict) -> str:
    try:
        s = JobSpec.from_dict({**spec, "inputs": []})
    except Exception:
        return ""
    parts = [s.engine if s.engine != "auto" else "Auto engine",
             languages_summary(list(s.ocr.languages)),
             f"clean-up: {s.enhance.preset.value}"]
    if s.detect_tables:
        parts.append("tables")
    if s.extract_entities:
        parts.append("data")
    fmts = sorted({("classic" if is_classic(e) else e.format.value)
                   for e in s.exports})
    if fmts:
        parts.append("→ " + ", ".join(fmts))
    return " · ".join(parts)


class HistoryView(View):
    nav_key = "history"

    def __init__(self, win: MainWindow) -> None:
        super().__init__(win, "History", "")
        self.rerun_btn = button("Re-run", "retry", on_click=self.rerun_selected,
                                accessible="Re-run the selected job")
        self.edit_btn = button("Re-run with changes…", on_click=self.edit_selected)
        self.open_btn = button("Open results", "eye", on_click=self.open_selected)
        self.clear_btn = button("Clear history", variant="ghost", on_click=self.clear)
        for b in (self.clear_btn, self.open_btn, self.edit_btn, self.rerun_btn):
            self.toolbar.add_action(b)
        self.stack = QStackedWidget()
        self.body_layout.addWidget(self.stack)
        page = QWidget()
        pl = vbox(page, (24, 16, 24, 16), 8)
        self.tree = QTreeWidget()
        self.tree.setAccessibleName("Past jobs")
        self.tree.setHeaderLabels(["When", "Files", "Settings", "Duration", "Result"])
        self.tree.setRootIsDecorated(False)
        self.tree.setUniformRowHeights(True)
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        h = self.tree.header()
        h.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(1, QHeaderView.ResizeMode.Interactive)
        h.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        h.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        h.setSectionResizeMode(4, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.setColumnWidth(1, 220)
        self.tree.itemDoubleClicked.connect(lambda *_: self.open_selected())
        self.tree.currentItemChanged.connect(lambda *_: self._sync())
        pl.addWidget(self.tree, 1)
        foot = hbox(spacing=8)
        self.detail = label("", "caption", wrap=True, selectable=True)
        foot.addWidget(self.detail, 1)
        pl.addLayout(foot)
        self.stack.addWidget(page)
        self.empty = EmptyState("history", "No jobs yet",
                                "Every extraction you run is listed here with its settings, "
                                "so you can run it again in one click.")
        self.empty.add_action(button("Go to import", variant="primary",
                                     on_click=lambda: win.navigate("home")))
        self.stack.addWidget(self.empty)
        self.reload()

    def reload(self) -> None:
        self.tree.clear()
        recs = self.win.history.records
        for r in recs:
            when = datetime.fromtimestamp(r.started)
            names = [Path(f).name for f in r.files]
            files = names[0] if len(names) == 1 else f"{names[0]} + {len(names) - 1} more" \
                if names else "—"
            res = f"{r.ok} done"
            if r.failed:
                res += f", {r.failed} failed"
            if r.cancelled:
                res += f", {r.cancelled} cancelled"
            summary = settings_summary(r.spec)
            if r.preset:
                summary = f"{preset(r.preset).title} · {summary}"
            it = QTreeWidgetItem([when.strftime("%d %b %Y  %H:%M"), files, summary,
                                  human_duration(r.duration_s), res])
            it.setData(0, Qt.ItemDataRole.UserRole, r)
            it.setToolTip(1, "\n".join(r.files[:20]))
            it.setToolTip(2, summary)
            if r.failed:
                it.setForeground(4, self.palette().brightText())
            self.tree.addTopLevelItem(it)
        n = len(recs)
        self.toolbar.subtitle.setText(f"{n} job{'s' if n != 1 else ''}" if n else "")
        self.stack.setCurrentIndex(0 if recs else 1)
        if recs:
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self._sync()

    def _current(self) -> JobRecord | None:
        it = self.tree.currentItem()
        return it.data(0, Qt.ItemDataRole.UserRole) if it is not None else None

    def _sync(self) -> None:
        r = self._current()
        for b in (self.rerun_btn, self.edit_btn):
            b.setEnabled(r is not None)
        self.open_btn.setEnabled(r is not None and bool(r.doc_ids))
        self.clear_btn.setEnabled(bool(self.win.history.records))
        if r is None:
            self.detail.setText("")
            return
        pages = f"{r.pages} page{'s' if r.pages != 1 else ''}"
        exp = f" · wrote {len(r.exports)} file{'s' if len(r.exports) != 1 else ''}" \
            if r.exports else ""
        self.detail.setText(f"{len(r.files)} file{'s' if len(r.files) != 1 else ''} · {pages}"
                            f"{exp} · {settings_summary(r.spec)}")

    def rerun_selected(self) -> None:
        r = self._current()
        if r is None:
            return
        spec = JobSpec.from_dict({**r.spec, "inputs": []})
        files = [Path(f) for f in r.files]
        merged = [e for e in spec.exports if e.options.get("single_file")]
        spec.exports = [e for e in spec.exports if not e.options.get("single_file")]
        self.win.start_job(files, spec, merged, r.preset)

    def edit_selected(self) -> None:
        r = self._current()
        if r is None:
            return
        spec = JobSpec.from_dict({**r.spec, "inputs": []})
        self.win.home.clear_staged()
        self.win.home.inspector.apply_spec(spec)
        self.win.home.stage([Path(f) for f in r.files])
        self.win.navigate("home")

    def open_selected(self) -> None:
        r = self._current()
        if r is None or not r.doc_ids:
            return
        for doc_id in r.doc_ids:
            if self.win.services.library_get(doc_id) is not None:
                self.win.open_library_doc(doc_id)
                return
        self.win.toast("These results weren't saved to the library.", "warning")

    def clear(self) -> None:
        if QMessageBox.question(self, "Clear history",
                                "Remove all jobs from History? Your library and exported files "
                                "stay as they are.") != QMessageBox.StandardButton.Yes:
            return
        self.win.history.clear()
        self.reload()

    def on_shown(self) -> None:
        self.reload()

    def focus_target(self) -> QWidget | None:
        return self.tree if self.win.history.records else None
