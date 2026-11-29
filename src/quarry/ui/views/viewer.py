"""Document viewer: thumbnails, zoomable page with OCR overlay, Text/Tables/Data/JSON.

A wide page (LTB ``panelWide``, uncapped). The headline is the document name with
a back chevron; Re-run (secondary) and Export (primary) sit in the actions slot.
The page is a recessed well with a row of ghost tool buttons above it; results
are a card with a segmented Text | Tables | Data | JSON switch.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QKeySequence,
    QPixmap,
    QShortcut,
    QStandardItem,
    QStandardItemModel,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHeaderView,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPlainTextEdit,
    QScrollArea,
    QSplitter,
    QTableView,
    QTabWidget,
    QTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from quarry.core.models import Entity, ExtractionResult, Page, Table
from quarry.core.pipeline_types import JobSpec
from quarry.ui import motion
from quarry.ui.app_state import color
from quarry.ui.theme import restyle
from quarry.ui.views.base import PAD_X, View
from quarry.ui.widgets.common import (
    Card,
    CopyButton,
    EmptyState,
    badge,
    button,
    hbox,
    label,
    tip,
    tool_button,
    vbox,
)
from quarry.ui.widgets.page_canvas import PageCanvas
from quarry.ui.workers import run_task

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow

ENTITY_LABELS = {
    "date": "Dates", "amount": "Amounts", "email": "Emails", "phone": "Phone numbers",
    "url": "Links", "iban": "IBANs", "key_value": "Fields", "other": "Other",
}


def page_text_with_spans(page: Page) -> tuple[str, list[tuple[int, int]]]:
    """Reading-order text for a page and the (start, end) char span of every word,
    indexed like ``PageCanvas.words()`` (blocks → lines → words)."""
    parts: list[str] = []
    spans: list[tuple[int, int]] = []
    pos = 0
    for bi, block in enumerate(page.blocks):
        if bi:
            parts.append("\n\n")
            pos += 2
        lines = block.lines or []
        if not lines:
            parts.append(block.text)
            pos += len(block.text)
            continue
        for li, line in enumerate(lines):
            if li:
                parts.append("\n")
                pos += 1
            words = line.words
            if not words:
                parts.append(line.text)
                pos += len(line.text)
                continue
            for wi, w in enumerate(words):
                if wi:
                    parts.append(" ")
                    pos += 1
                spans.append((pos, pos + len(w.text)))
                parts.append(w.text)
                pos += len(w.text)
    return "".join(parts), spans


def table_tsv(t: Table) -> str:
    return "\n".join("\t".join(c.replace("\t", " ").replace("\n", " ") for c in row)
                     for row in t.grid())


class TablesPane(QScrollArea):
    def __init__(self, viewer: ViewerView) -> None:
        super().__init__()
        self.viewer = viewer
        self.setObjectName("ViewScroll")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.content = QWidget()
        self.lay = vbox(self.content, (0, 4, 0, 4), 16)
        self.setWidget(self.content)

    def set_tables(self, tables: list[Table], page_index: int) -> None:
        while self.lay.count():
            it = self.lay.takeAt(0)
            if it.widget() is not None:
                it.widget().deleteLater()
        if not tables:
            empty = EmptyState("table", "No tables on this page",
                               "Turn on Detect tables and re-run, or pick another page.")
            self.lay.addWidget(empty)
            return
        for i, t in enumerate(tables):
            head = hbox(spacing=8)
            head.addWidget(label(f"Table {i + 1}", "label"))
            head.addWidget(label(f"{t.n_rows} rows × {t.n_cols} columns · page {page_index + 1}",
                                 "body"))
            head.addStretch(1)
            head.addWidget(CopyButton(lambda t=t: table_tsv(t), "Copy as TSV",
                                      accessible=f"Copy table {i + 1} as TSV",
                                      on_copied=lambda _s: self.viewer.win.announce(
                                          "Table copied. Paste it into a spreadsheet.")))
            if t.bbox is not None:
                head.addWidget(button("", "eye", variant="ghost", size="sm",
                                      tooltip=f"Show table {i + 1} on the page",
                                      on_click=lambda t=t: self.viewer.canvas.highlight_bbox(
                                          t.bbox)))
            w = QWidget()
            w.setLayout(head)
            self.lay.addWidget(w)
            view = QTableView()
            view.setAccessibleName(f"Table {i + 1}")
            grid = t.grid()
            header_rows = {c.row for c in t.cells if c.is_header}
            first_is_header = bool(grid) and 0 in header_rows
            body = grid[1:] if first_is_header else grid
            model = QStandardItemModel(len(body), t.n_cols, view)
            if first_is_header:
                model.setHorizontalHeaderLabels(grid[0])
            else:
                model.setHorizontalHeaderLabels([chr(65 + c) if c < 26 else str(c + 1)
                                                 for c in range(t.n_cols)])
            for r, row in enumerate(body):
                for c, txt in enumerate(row):
                    model.setItem(r, c, QStandardItem(txt))
            view.setModel(model)
            view.verticalHeader().hide()
            hh = view.horizontalHeader()
            hh.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
            hh.setStretchLastSection(True)
            view.verticalHeader().setDefaultSectionSize(32)
            view.setEditTriggers(QAbstractItemView.EditTrigger.DoubleClicked)
            view.setFixedHeight(min(380, hh.sizeHint().height() + 32 * len(body) + 6))
            view.setAlternatingRowColors(False)
            view.setShowGrid(False)
            self.lay.addWidget(view)
        self.lay.addStretch(1)


class DataPane(QWidget):
    def __init__(self, viewer: ViewerView) -> None:
        super().__init__()
        self.viewer = viewer
        lay = vbox(self, (0, 4, 0, 0), 12)
        self.bar = QWidget()
        bar = hbox(self.bar, spacing=8)
        self.count = label("", "body")
        bar.addWidget(self.count)
        bar.addStretch(1)
        self.copy_btn = CopyButton(self._value_text, "Copy value")
        self.jump_btn = button("Show on page", size="sm", on_click=self._jump)
        bar.addWidget(self.copy_btn)
        bar.addWidget(self.jump_btn)
        lay.addWidget(self.bar)
        self.tree = QTreeWidget()
        self.tree.setAccessibleName("Extracted data")
        self.tree.setHeaderLabels(["Value", "Normalized", "Page"])
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.tree.header().setStretchLastSection(False)
        self.tree.itemDoubleClicked.connect(lambda *_: self._jump())
        self.tree.currentItemChanged.connect(lambda *_: self._sync())
        lay.addWidget(self.tree, 1)
        self.empty = EmptyState("layers", "No data found",
                                "Dates, amounts, emails and IBANs show up here when "
                                "Extract data is on.")
        lay.addWidget(self.empty)

    def set_entities(self, entities: list[Entity]) -> None:
        self.tree.clear()
        groups: dict[str, QTreeWidgetItem] = {}
        for e in entities:
            k = str(getattr(e.kind, "value", e.kind))
            g = groups.get(k)
            if g is None:
                g = QTreeWidgetItem([ENTITY_LABELS.get(k, k.title()), "", ""])
                f = g.font(0)
                f.setBold(True)
                g.setFont(0, f)
                g.setFlags(Qt.ItemFlag.ItemIsEnabled)
                self.tree.addTopLevelItem(g)
                groups[k] = g
            value = f"{e.key}: {e.value}" if e.key else e.value
            it = QTreeWidgetItem([value, e.normalized or "",
                                  "" if e.page is None else str(e.page + 1)])
            it.setData(0, Qt.ItemDataRole.UserRole, e)
            it.setToolTip(0, value)
            g.addChild(it)
        for k, g in groups.items():
            g.setText(0, f"{ENTITY_LABELS.get(k, k.title())}  ({g.childCount()})")
        self.tree.expandAll()
        n = len(entities)
        self.count.setText(f"{n} value{'s' if n != 1 else ''}")
        self.tree.setVisible(bool(entities))
        self.bar.setVisible(bool(entities))
        self.empty.setVisible(not entities)
        self._sync()

    def _current(self) -> Entity | None:
        it = self.tree.currentItem()
        return it.data(0, Qt.ItemDataRole.UserRole) if it is not None else None

    def _sync(self) -> None:
        e = self._current()
        self.copy_btn.setEnabled(e is not None)
        self.jump_btn.setEnabled(e is not None and e.page is not None)

    def _value_text(self) -> str:
        e = self._current()
        return (e.normalized or e.value) if e is not None else ""

    def _copy(self) -> None:
        self.copy_btn.copy()

    def _jump(self) -> None:
        e = self._current()
        if e is not None and e.page is not None:
            self.viewer.show_page(e.page)
            self.viewer.canvas.highlight_bbox(e.bbox)
            if e.bbox is None:
                self.viewer.find_text(e.value)


class ViewerView(View):
    nav_key = "viewer"

    def __init__(self, win: MainWindow) -> None:
        super().__init__(win, "Document", "")
        self.result: ExtractionResult | None = None
        self.origin = "library"
        self.page_index = 0
        self.spans: list[tuple[int, int]] = []
        self.edited: dict[int, str] = {}
        self._loading = False
        self._image_token = 0

        self.back = tool_button("chevron-left", "Back", shortcut="Alt+Left",
                                on_click=self.go_back)
        self.back.setProperty("variant", "secondary")
        self.toolbar.add_leading(self.back)
        self.toolbar.leading.setContentsMargins(0, 2, 4, 0)
        tb = self.toolbar
        self.zoom_out = tool_button("zoom-out", "Zoom out", shortcut=QKeySequence.StandardKey
                                    .ZoomOut, on_click=lambda: self.canvas.zoom_out())
        self.zoom_label = label("100%", "body")
        self.zoom_label.setMinimumWidth(44)
        self.zoom_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.zoom_in = tool_button("zoom-in", "Zoom in", shortcut=QKeySequence.StandardKey.ZoomIn,
                                   on_click=lambda: self.canvas.zoom_in())
        self.fit_btn = tool_button("fit", "Fit page", shortcut="Ctrl+0",
                                   on_click=lambda: self.canvas.fit())
        self.rotate_btn = tool_button("rotate", "Rotate view 90°", shortcut="Ctrl+R",
                                      on_click=lambda: self.canvas.rotate_by(90))
        self.overlay_btn = tool_button("eye", "Show text boxes", shortcut="Ctrl+B",
                                       checkable=True, on_click=self._overlay_clicked)
        self.overlay_btn.setChecked(bool(win.state.ui("overlay_visible")))
        self.rerun_btn = button("Re-run", accessible="Re-run with different settings",
                                tooltip="Re-run with different settings")
        menu = QMenu(self.rerun_btn)
        menu.addAction("With the same settings", lambda: self.rerun(edit=False))
        menu.addAction("Change settings first…", lambda: self.rerun(edit=True))
        self.rerun_btn.setMenu(menu)
        self.rerun_btn.setStyleSheet("QPushButton { padding-right: 28px; }")
        self.export_btn = button("Export…", variant="primary",
                                 shortcut=QKeySequence.StandardKey.Save,
                                 on_click=self.export, accessible="Export this document")
        tb.add_action(self.rerun_btn)
        tb.add_action(self.export_btn)

        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setObjectName("ViewerSplitter")
        self.splitter.setChildrenCollapsible(False)
        self.splitter.setHandleWidth(16)
        page = QWidget()
        vbox(page, (PAD_X, 0, PAD_X, PAD_X)).addWidget(self.splitter)
        self.body_layout.addWidget(page)

        strip = QFrame()
        strip.setObjectName("ThumbStrip")
        sl = vbox(strip, (0, 40, 0, 0), 6)
        self.thumbs = QListWidget()
        self.thumbs.setObjectName("ThumbList")
        self.thumbs.setAccessibleName("Pages")
        self.thumbs.setViewMode(QListView.ViewMode.IconMode)
        self.thumbs.setFlow(QListView.Flow.TopToBottom)
        self.thumbs.setWrapping(False)
        self.thumbs.setMovement(QListView.Movement.Static)
        self.thumbs.setIconSize(QSize(80, 108))
        self.thumbs.setSpacing(4)
        self.thumbs.setUniformItemSizes(True)
        self.thumbs.currentRowChanged.connect(self._thumb_changed)
        sl.addWidget(self.thumbs)
        strip.setMinimumWidth(104)
        strip.setMaximumWidth(140)
        self.splitter.addWidget(strip)

        center = QWidget()
        cl = vbox(center, (0, 0, 0, 0), 8)
        tools = hbox(spacing=2)
        for w in (self.zoom_out, self.zoom_label, self.zoom_in, self.fit_btn, self.rotate_btn):
            tools.addWidget(w)
        tools.addStretch(1)
        self.overlay_label = label("Text boxes", "body")
        tools.addWidget(self.overlay_label)
        tools.addWidget(self.overlay_btn)
        cl.addLayout(tools)
        well = QFrame()
        well.setProperty("role", "well")
        wl = vbox(well, (3, 3, 3, 3))
        self.canvas = PageCanvas()
        self.canvas.wordHovered.connect(self._word_hovered)
        self.canvas.wordClicked.connect(self._word_clicked)
        self.canvas.zoomChanged.connect(lambda z: self.zoom_label.setText(f"{round(z * 100)}%"))
        wl.addWidget(self.canvas)
        cl.addWidget(well, 1)
        self.splitter.addWidget(center)

        right = Card(padding=16, spacing=0)
        right.setObjectName("ResultsCard")
        self.tabs = QTabWidget()
        self.tabs.setObjectName("ResultTabs")
        self.tabs.setProperty("variant", "segmented")
        self.tabs.setDocumentMode(True)
        self.tabs.setAccessibleName("Results")
        self.tabs.tabBar().setExpanding(True)
        right.add(self.tabs, 1)

        # Text tab
        text_tab = QWidget()
        tl = vbox(text_tab, (0, 16, 0, 0), 12)
        bar = hbox(spacing=6)
        self.find = QLineEdit()
        self.find.setProperty("role", "search")
        self.find.setPlaceholderText("Find in text")
        self.find.setAccessibleName("Find in text")
        self.find.setToolTip(tip("Find in text", QKeySequence.StandardKey.Find))
        self.find.returnPressed.connect(self._find_enter)
        self.find.textChanged.connect(self._find_live)
        bar.addWidget(self.find, 1)
        self.find_prev = button("", "chevron-up", variant="ghost", size="sm",
                                tooltip="Previous match", shortcut="Shift+F3",
                                on_click=lambda: self.find_text(self.find.text(), back=True))
        self.find_next = button("", "chevron-down", variant="ghost", size="sm",
                                tooltip="Next match", shortcut="F3",
                                on_click=lambda: self.find_text(self.find.text()))
        bar.addWidget(self.find_prev)
        bar.addWidget(self.find_next)
        self.copy_btn = CopyButton(lambda: self.full_text().replace("\f", ""), "Copy text",
                                   accessible="Copy all text", tooltip="Copy all text",
                                   shortcut="Ctrl+Shift+C",
                                   on_copied=lambda _s: self.win.announce("Text copied"))
        bar.addWidget(self.copy_btn)
        tl.addLayout(bar)
        meta = hbox(spacing=6)
        self.conf_badge = badge("", "success")
        self.engine_badge = badge("", "muted")
        self.edit_badge = badge("Edited", "warning")
        self.edit_badge.hide()
        self.warn_badge = badge("", "warning")
        self.warn_badge.hide()
        for b in (self.conf_badge, self.engine_badge, self.warn_badge, self.edit_badge):
            meta.addWidget(b)
        meta.addStretch(1)
        self.revert_btn = button("Revert", variant="ghost", size="sm", on_click=self.revert_edits,
                                 accessible="Revert corrections on this page")
        self.revert_btn.hide()
        meta.addWidget(self.revert_btn)
        self.save_btn = button("Save corrections", size="sm", on_click=self.save_corrections)
        self.save_btn.hide()
        meta.addWidget(self.save_btn)
        tl.addLayout(meta)
        self.text = QTextEdit()
        self.text.setProperty("role", "extracted")
        self.text.setAcceptRichText(False)
        self.text.setAccessibleName("Extracted text")
        self.text.setAccessibleDescription("Editable. Click a word to show it on the page.")
        self.text.cursorPositionChanged.connect(self._cursor_moved)
        self.text.textChanged.connect(self._text_edited)
        tl.addWidget(self.text, 1)
        self.tabs.addTab(text_tab, "Text")

        self.tables = TablesPane(self)
        tables_tab = QWidget()
        vbox(tables_tab, (0, 16, 0, 0)).addWidget(self.tables)
        self.tabs.addTab(tables_tab, "Tables")
        self.data = DataPane(self)
        data_tab = QWidget()
        vbox(data_tab, (0, 16, 0, 0)).addWidget(self.data)
        self.tabs.addTab(data_tab, "Data")
        self.json = QPlainTextEdit()
        self.json.setProperty("role", "code")
        self.json.setReadOnly(True)
        self.json.setAccessibleName("JSON")
        json_tab = QWidget()
        jl = vbox(json_tab, (0, 16, 0, 0), 12)
        jb = hbox(spacing=6)
        jb.addWidget(label("Full result as JSON", "body"))
        jb.addStretch(1)
        jb.addWidget(CopyButton(lambda: self.json.toPlainText(), "Copy JSON",
                                on_copied=lambda _s: self.win.announce("JSON copied")))
        jl.addLayout(jb)
        jl.addWidget(self.json, 1)
        self.tabs.addTab(json_tab, "JSON")
        right.setMinimumWidth(360)
        self.splitter.addWidget(right)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([120, 520, 480])

        for seq, fn in (("Ctrl+R", lambda: self.canvas.rotate_by(90)),
                        ("Alt+Left", self.go_back),
                        ("F3", lambda: self.find_text(self.find.text())),
                        ("Shift+F3", lambda: self.find_text(self.find.text(), back=True)),
                        ("Ctrl+Shift+C", self.copy_text),
                        ("PgDown", lambda: self.show_page(self.page_index + 1)),
                        ("PgUp", lambda: self.show_page(self.page_index - 1))):
            sc = QShortcut(QKeySequence(seq), self)
            sc.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
            sc.activated.connect(fn)

    # ---------------------------------------------------------------- loading
    def set_result(self, result: ExtractionResult, origin: str = "library") -> None:
        self.result = result
        self.origin = origin
        self.edited = dict(result.document.metadata.get("corrections", {}) or {})
        self.edited = {int(k): v for k, v in self.edited.items()}
        doc = result.document
        confs = [w.confidence for p in doc.pages for b in p.blocks for w in b.words
                 if w.confidence is not None]
        mean = sum(confs) / len(confs) if confs else None
        engines = sorted({p.engine for p in doc.pages if p.engine})
        self.header.set_title(doc.name, f"{doc.page_count} page"
                               f"{'s' if doc.page_count != 1 else ''}"
                               + (f" · {', '.join(engines)}" if engines else ""))
        self.conf_badge.setText(f"{round(mean * 100)}% confidence" if mean is not None
                                else "Confidence unknown")
        restyle(self.conf_badge, tone="success" if (mean or 0) >= 0.9 else "warning")
        self.engine_badge.setText(f"{doc.kind.value.upper()} · {doc.page_count} p")
        n_warn = len(result.warnings)
        self.warn_badge.setText(f"{n_warn} warning{'s' if n_warn != 1 else ''}")
        self.warn_badge.setToolTip("\n".join(result.warnings))
        self.warn_badge.setVisible(bool(n_warn))
        self.thumbs.blockSignals(True)
        self.thumbs.clear()
        for p in doc.pages:
            it = QListWidgetItem(f"{p.index + 1}")
            it.setTextAlignment(Qt.AlignmentFlag.AlignHCenter)
            it.setSizeHint(QSize(96, 136))
            it.setToolTip(f"Page {p.index + 1}")
            self.thumbs.addItem(it)
            self.win.thumbs.get(self._page_source(p), self._page_raster_index(p), 128,
                                lambda pm, it=it: self._set_thumb(it, pm))
        self.thumbs.blockSignals(False)
        self.thumbs.parentWidget().setVisible(doc.page_count > 1)
        self.tabs.setCurrentIndex(0)
        self.data.set_entities(result.entities)
        self._load_json()
        self.page_index = -1
        self.show_page(0)

    def _set_thumb(self, it: QListWidgetItem, pm: QPixmap) -> None:
        try:
            if not pm.isNull():
                ic = QIcon(pm)
                ic.addPixmap(pm, QIcon.Mode.Selected)
                it.setIcon(ic)
        except RuntimeError:
            pass

    def _page_source(self, page: Page) -> str:
        if page.source_image and Path(page.source_image).is_file():
            return page.source_image
        return self.result.document.source_path if self.result else ""

    def _page_raster_index(self, page: Page) -> int:
        return 0 if page.source_image and Path(page.source_image).is_file() else page.index

    def _load_json(self) -> None:
        r = self.result
        if r is None:
            return

        def work() -> str:
            s = json.dumps(r.to_dict(), indent=2, ensure_ascii=False)
            return s if len(s) < 400_000 else s[:400_000] + "\n… (truncated for display)"

        run_task(work, lambda s: self.json.setPlainText(s) if r is self.result else None)

    def show_page(self, index: int) -> None:
        r = self.result
        if r is None or not r.document.pages:
            return
        index = max(0, min(len(r.document.pages) - 1, index))
        if index == self.page_index:
            return
        self.page_index = index
        page = r.document.pages[index]
        if self.thumbs.currentRow() != index:
            self.thumbs.blockSignals(True)
            self.thumbs.setCurrentRow(index)
            self.thumbs.blockSignals(False)
        text, self.spans = page_text_with_spans(page)
        self._loading = True
        self.text.setPlainText(self.edited.get(index, text))
        self._loading = False
        self._sync_edit_state()
        self.tables.set_tables(page.tables, index)
        self.tabs.setTabText(1, f"Tables ({len(page.tables)})" if page.tables else "Tables")
        n_ent = len(r.entities)
        self.tabs.setTabText(2, f"Data ({n_ent})" if n_ent else "Data")
        self.canvas.set_page(QImage(), page)
        self.canvas.set_overlay_visible(self.overlay_btn.isChecked())
        self._image_token += 1
        token = self._image_token
        src = Path(self._page_source(page))
        raster = self._page_raster_index(page)
        svc = self.win.services
        run_task(lambda: svc.render_page(src, raster, 2000),
                 lambda img: self._image_ready(token, img, page))

    def _image_ready(self, token: int, img: QImage, page: Page) -> None:
        if token != self._image_token or img.isNull():
            return
        self.canvas.set_page(img, page)
        self.canvas.set_overlay_visible(self.overlay_btn.isChecked())

    def _thumb_changed(self, row: int) -> None:
        if row >= 0:
            self.show_page(row)

    # ---------------------------------------------------------------- overlay linking
    def _overlay_clicked(self) -> None:
        on = self.overlay_btn.isChecked()
        self.set_overlay(on)

    def set_overlay(self, on: bool) -> None:
        self.overlay_btn.setChecked(on)
        self.canvas.set_overlay_visible(on)
        self.overlay_btn.setToolTip(tip("Hide text boxes" if on else "Show text boxes",
                                        "Ctrl+B"))
        self.win.state.set_ui("overlay_visible", on)
        self.win.sync_overlay_action(on)

    def _links_active(self) -> bool:
        return self.page_index not in self.edited

    def _word_hovered(self, idx: int) -> None:
        if idx < 0 or idx >= len(self.spans) or not self._links_active():
            self.text.setExtraSelections([])
            return
        a, b = self.spans[idx]
        sel = QTextEdit.ExtraSelection()
        cur = QTextCursor(self.text.document())
        cur.setPosition(a)
        cur.setPosition(b, QTextCursor.MoveMode.KeepAnchor)
        sel.cursor = cur
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(color("selection")))
        fmt.setForeground(QColor(color("selection_text")))
        sel.format = fmt
        self.text.setExtraSelections([sel])
        self.text.setTextCursor(self._cursor_without_jump(a))
        self.text.ensureCursorVisible()

    def _cursor_without_jump(self, pos: int) -> QTextCursor:
        cur = self.text.textCursor()
        self._loading = True
        cur.setPosition(pos)
        self._loading = False
        return cur

    def _word_clicked(self, idx: int) -> None:
        self.canvas.select_word(idx, ensure_visible=False)
        self._word_hovered(idx)

    def _cursor_moved(self) -> None:
        if self._loading or not self._links_active():
            return
        pos = self.text.textCursor().position()
        for i, (a, b) in enumerate(self.spans):
            if a <= pos <= b:
                self.canvas.select_word(i)
                return

    # ---------------------------------------------------------------- editing
    def _text_edited(self) -> None:
        if self._loading or self.result is None:
            return
        page = self.result.document.pages[self.page_index]
        original, _ = page_text_with_spans(page)
        current = self.text.toPlainText()
        if current == original:
            self.edited.pop(self.page_index, None)
        else:
            self.edited[self.page_index] = current
        self.result.document.metadata["corrections"] = {str(k): v
                                                       for k, v in self.edited.items()}
        self._sync_edit_state()

    def _sync_edit_state(self) -> None:
        edited = self.page_index in self.edited
        self.edit_badge.setVisible(edited)
        self.revert_btn.setVisible(edited)
        self.save_btn.setVisible(bool(self.edited))
        self.edit_badge.setToolTip("You corrected this page. Links between the text and the "
                                   "page boxes are paused until you revert.")

    def revert_edits(self) -> None:
        if self.result is None:
            return
        self.edited.pop(self.page_index, None)
        self.result.document.metadata["corrections"] = {str(k): v
                                                       for k, v in self.edited.items()}
        idx = self.page_index
        self.page_index = -1
        self.show_page(idx)

    def save_corrections(self) -> None:
        """Store the corrected text in the document metadata ("corrections": {page: text})
        and save the result to the library (replaces the stored copy in place)."""
        if self.result is None:
            return
        try:
            self.win.services.library_add(self.result)
        except Exception as exc:  # noqa: BLE001
            self.win.toast(f"Couldn't save: {exc}", "danger")
            return
        self.win.toast("Corrections saved to the library", "success", timeout_ms=2500)

    def full_text(self) -> str:
        r = self.result
        if r is None:
            return ""
        out = []
        for p in r.document.pages:
            out.append(self.edited.get(p.index, page_text_with_spans(p)[0]))
        return "\n\n\f".join(out)

    # ---------------------------------------------------------------- find / copy
    def _focus_find(self) -> None:
        self.tabs.setCurrentIndex(0)
        self.find.setFocus()
        self.find.selectAll()

    def _find_live(self, text: str) -> None:
        if not text:
            self.text.setExtraSelections([])
            return
        sels = []
        doc = self.text.document()
        cur = QTextCursor(doc)
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(color("selection")))
        fmt.setForeground(QColor(color("selection_text")))
        n = 0
        while n < 500:
            cur = doc.find(text, cur)
            if cur.isNull():
                break
            s = QTextEdit.ExtraSelection()
            s.cursor = cur
            s.format = fmt
            sels.append(s)
            n += 1
        self.text.setExtraSelections(sels)
        restyle(self.find, invalid=n == 0)
        self.find.setAccessibleDescription(f"{n} match{'es' if n != 1 else ''}")

    def _find_enter(self) -> None:
        """Enter in the find field: next match, or the error shake when there is none."""
        if not self.find_text(self.find.text()) and self.find.text():
            motion.shake(self.find)

    def find_text(self, text: str, back: bool = False) -> bool:
        if not text:
            return False
        self.tabs.setCurrentIndex(0)
        flags = QTextDocument.FindFlag.FindBackward if back else QTextDocument.FindFlag(0)
        found = self.text.find(text, flags)
        if not found:
            cur = self.text.textCursor()
            cur.movePosition(QTextCursor.MoveOperation.End if back
                             else QTextCursor.MoveOperation.Start)
            self.text.setTextCursor(cur)
            found = self.text.find(text, flags)
        return found

    def copy_text(self) -> None:
        self.copy_btn.copy()

    # ---------------------------------------------------------------- actions
    def go_back(self) -> None:
        self.win.navigate("queue" if self.origin == "queue" else "library")

    def export(self) -> None:
        if self.result is not None:
            self.win.export_results([self.result])

    def rerun(self, edit: bool) -> None:
        if self.result is None:
            return
        path = Path(self.result.document.source_path)
        if not path.exists() and not self.win.services.is_fake:
            self.win.toast(f"The original file is gone: {path}", "danger")
            return
        source = self.source_spec()
        if self.edited:
            self.win.toast("Re-running replaces your text corrections for this document "
                           "once the new result is saved.", "warning", timeout_ms=4000)
        if edit:
            self.win.home.clear_staged()
            if source is not None:
                self.win.home.inspector.apply_spec(source)
            self.win.home.stage([path])
            self.win.navigate("home")
            self.win.home.inspector.setFocus()
            return
        if source is not None:
            spec = source
            merged = [e for e in spec.exports if e.options.get("single_file")]
            spec.exports = [e for e in spec.exports if not e.options.get("single_file")]
        else:  # not produced in this session or recorded in History: use the Import panel
            spec, merged = self.win.home.inspector.build()
        self.win.start_job([path], spec, merged, None)

    def source_spec(self) -> JobSpec | None:
        """The settings that produced the open document (inputs cleared): its queue item
        in this session, else the newest History record that processed the file."""
        r = self.result
        if r is None:
            return None
        src = r.document.source_path
        items = list(getattr(self.win.queue, "items", []) or [])
        for it in reversed(items):
            if it.result is r or (it.result is not None
                                  and it.result.document.source_path == src):
                return JobSpec.from_dict({**it.spec.to_dict(), "inputs": [], "job_id": None})
        target = Path(src)
        for rec in getattr(self.win.history, "records", []) or []:
            if any(Path(f) == target for f in rec.files):
                try:
                    return JobSpec.from_dict({**rec.spec, "inputs": [], "job_id": None})
                except (KeyError, TypeError, ValueError):
                    return None
        return None

    def focus_target(self) -> QWidget | None:
        return self.canvas

