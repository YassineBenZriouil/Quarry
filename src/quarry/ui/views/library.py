"""Library: search-as-you-type, filters, grid/list cards, tags, favorites, batch export."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QSize,
    Qt,
    QTimer,
)
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QFrame,
    QInputDialog,
    QLineEdit,
    QListView,
    QMenu,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from quarry.ui.app_state import color, themed_icon
from quarry.ui.services import LibraryEntry
from quarry.ui.theme import ui_font
from quarry.ui.views.base import View
from quarry.ui.widgets.common import EmptyState, button, hbox, label, tool_button, vbox

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow

ROLE_ENTRY = Qt.ItemDataRole.UserRole + 1

ENTITY_FILTERS = [("", "Any data"), ("date", "Has dates"), ("amount", "Has amounts"),
                  ("email", "Has emails"), ("phone", "Has phone numbers"),
                  ("iban", "Has IBANs"), ("url", "Has links")]
DATE_FILTERS = [(0, "Any time"), (1, "Today"), (7, "Last 7 days"), (30, "Last 30 days"),
                (365, "Last 12 months")]
KIND_FILTERS = [("", "All kinds"), ("image", "Images"), ("pdf", "PDFs"), ("tiff", "TIFFs")]
SORTS = [("newest", "Newest first"), ("oldest", "Oldest first"), ("name", "Name"),
         ("pages", "Most pages")]


class LibraryModel(QAbstractListModel):
    def __init__(self, view: LibraryView) -> None:
        super().__init__()
        self.view = view
        self.entries: list[LibraryEntry] = []

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008, N802
        return 0 if parent.isValid() else len(self.entries)

    def data(self, index: QModelIndex | QPersistentModelIndex,
             role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        e = self.entries[index.row()]
        if role == ROLE_ENTRY:
            return e
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.AccessibleTextRole):
            fav = ", favorite" if e.favorite else ""
            return f"{e.title}, {e.page_count} pages, {e.created_at:%d %b %Y}{fav}"
        if role == Qt.ItemDataRole.ToolTipRole:
            return f"{e.title}\n{e.source_path}"
        return None

    def set_entries(self, entries: list[LibraryEntry]) -> None:
        self.beginResetModel()
        self.entries = entries
        self.endResetModel()


def _relative(dt: datetime) -> str:
    now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
    d = (now.date() - dt.date()).days
    if d <= 0:
        return f"Today {dt:%H:%M}"
    if d == 1:
        return "Yesterday"
    if d < 7:
        return f"{d} days ago"
    return f"{dt:%d %b %Y}"


class CardDelegate(QStyledItemDelegate):
    GRID = QSize(196, 236)
    LIST_H = 76

    def __init__(self, view: LibraryView) -> None:
        super().__init__(view)
        self.view = view

    def sizeHint(self, option: QStyleOptionViewItem,  # noqa: N802
                 index: QModelIndex | QPersistentModelIndex) -> QSize:
        if self.view.mode == "grid":
            return self.GRID
        e: LibraryEntry = index.data(ROLE_ENTRY)
        return QSize(option.rect.width(), self.LIST_H + (18 if e and e.snippet else 0))

    def _thumb(self, e: LibraryEntry, size: int) -> QPixmap | None:
        idx = self.view.model.entries.index(e) if e in self.view.model.entries else -1
        return self.view.win.thumbs.get(
            e.source_path, 0, size,
            lambda _pm, row=idx: self.view.list.viewport().update(), doc_id=e.doc_id)

    def paint(self, p: QPainter, option: QStyleOptionViewItem,
              index: QModelIndex | QPersistentModelIndex) -> None:
        e: LibraryEntry = index.data(ROLE_ENTRY)
        if e is None:
            return
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = option.rect.adjusted(5, 5, -5, -5)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        focus = bool(option.state & QStyle.StateFlag.State_HasFocus)
        bg = QColor(color("accent_subtle" if selected else "surface"))
        border = QColor(color("accent" if selected else
                              "border_strong" if hover else "border"))
        path = QPainterPath()
        path.addRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
        p.fillPath(path, bg)
        p.setPen(QPen(border, 2 if focus and self.view.list.hasFocus() else 1))
        if focus and self.view.list.hasFocus():
            p.setPen(QPen(QColor(color("focus_ring")), 2))
        p.drawPath(path)
        if self.view.mode == "grid":
            self._paint_grid(p, r, e)
        else:
            self._paint_list(p, r, e)
        p.restore()

    def _paint_thumb(self, p: QPainter, rect: QRect, e: LibraryEntry, size: int,
                     crop_top: bool = True) -> None:
        well = QPainterPath()
        well.addRoundedRect(rect, 6, 6)
        p.fillPath(well, QColor(color("surface_sunken")))
        pm = self._thumb(e, size)
        if pm is not None and not pm.isNull():
            p.save()
            p.setClipPath(well)
            dpr = pm.devicePixelRatio()
            target_w = rect.width() - 16
            scaled_h = pm.height() / dpr * target_w / (pm.width() / dpr)
            dest = QRect(rect.x() + 8, rect.y() + 8, target_w, int(scaled_h))
            p.drawPixmap(dest, pm)
            p.restore()
        else:
            ic = themed_icon("pdf" if e.kind == "pdf" else "image", "text_disabled", 24)
            ic.paint(p, rect.center().x() - 12, rect.center().y() - 12, 24, 24)

    def _paint_badges(self, p: QPainter, x: int, y: int, e: LibraryEntry, max_x: int) -> None:
        f = QFont(ui_font(11))
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        fm = p.fontMetrics()
        tags = ([] if not e.favorite else ["Favorite"]) + e.user_tags
        for t in tags[:3]:
            w = fm.horizontalAdvance(t) + 12
            if x + w > max_x:
                break
            rr = QRect(x, y, w, 18)
            fav = t == "Favorite"
            pth = QPainterPath()
            pth.addRoundedRect(rr, 4, 4)
            p.fillPath(pth, QColor(color("accent_subtle" if fav else "surface_alt")))
            p.setPen(QColor(color("accent" if fav else "text_muted")))
            p.drawText(rr, Qt.AlignmentFlag.AlignCenter, t)
            x += w + 4

    def _paint_grid(self, p: QPainter, r: QRect, e: LibraryEntry) -> None:
        thumb = QRect(r.x() + 8, r.y() + 8, r.width() - 16, 128)
        self._paint_thumb(p, thumb, e, 180)
        y = thumb.bottom() + 10
        f = QFont(ui_font(13))
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(color("text")))
        title = p.fontMetrics().elidedText(e.title, Qt.TextElideMode.ElideMiddle,
                                           r.width() - 24)
        p.drawText(QRect(r.x() + 12, y, r.width() - 24, 20), Qt.AlignmentFlag.AlignLeft, title)
        p.setFont(ui_font(11))
        p.setPen(QColor(color("text_muted")))
        meta = f"{_relative(e.created_at)} · {e.page_count} p"
        if e.table_count:
            meta += f" · {e.table_count} table{'s' if e.table_count != 1 else ''}"
        p.drawText(QRect(r.x() + 12, y + 20, r.width() - 24, 18), Qt.AlignmentFlag.AlignLeft,
                   meta)
        self._paint_badges(p, r.x() + 12, y + 44, e, r.right() - 8)

    def _paint_list(self, p: QPainter, r: QRect, e: LibraryEntry) -> None:
        thumb = QRect(r.x() + 8, r.y() + 8, 48, r.height() - 16)
        self._paint_thumb(p, thumb, e, 64)
        x = thumb.right() + 14
        f = QFont(ui_font(13))
        f.setWeight(QFont.Weight.DemiBold)
        p.setFont(f)
        p.setPen(QColor(color("text")))
        w = r.right() - x - 220
        title = p.fontMetrics().elidedText(e.title, Qt.TextElideMode.ElideMiddle, w)
        p.drawText(QRect(x, r.y() + 10, w, 20), Qt.AlignmentFlag.AlignLeft, title)
        p.setFont(ui_font(11))
        p.setPen(QColor(color("text_muted")))
        meta = f"{e.kind.upper()} · {e.page_count} page{'s' if e.page_count != 1 else ''}"
        if e.table_count:
            meta += f" · {e.table_count} table{'s' if e.table_count != 1 else ''}"
        if e.entity_kinds:
            meta += " · " + ", ".join(e.entity_kinds[:3])
        p.drawText(QRect(x, r.y() + 30, w, 18), Qt.AlignmentFlag.AlignLeft, meta)
        if e.snippet:
            doc = QTextDocument()
            doc.setDefaultFont(ui_font(12))
            hl = color("accent")
            doc.setDefaultStyleSheet(f"body {{ color: {color('text_muted')}; }}"
                                     f" b {{ color: {hl}; }}")
            doc.setHtml(f"<body>{e.snippet}</body>")
            doc.setTextWidth(w)
            p.save()
            p.translate(x - 4, r.y() + 46)
            p.setClipRect(QRect(0, 0, w + 8, 22))
            doc.drawContents(p)
            p.restore()
        p.setPen(QColor(color("text_muted")))
        p.drawText(QRect(r.right() - 210, r.y() + 10, 196, 18),
                   Qt.AlignmentFlag.AlignRight, _relative(e.created_at))
        self._paint_badges(p, r.right() - 200, r.y() + 32, e, r.right() - 10)


class LibraryList(QListView):
    def __init__(self, view: LibraryView) -> None:
        super().__init__()
        self.view = view
        self.setAccessibleName("Documents")
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setMouseTracking(True)
        self.setUniformItemSizes(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.setStyleSheet("QListView { background: transparent; border: none; }"
                           "QListView::item, QListView::item:selected, QListView::item:hover"
                           " { background: transparent; border: none; }")


class LibraryView(View):
    nav_key = "library"

    def __init__(self, win: MainWindow) -> None:
        super().__init__(win, "Library", "")
        self.mode = str(win.state.ui("library_view") or "grid")
        self.all_entries: list[LibraryEntry] = []
        self._pending_delete: list[tuple[Any, list[str]]] = []

        self.search = QLineEdit()
        self.search.setProperty("role", "search")
        self.search.setPlaceholderText("Search text in all documents")
        self.search.setAccessibleName("Search the library")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(280)
        self.search.textChanged.connect(lambda _t: self._debounce.start())
        self.toolbar.add_action(self.search)
        self.grid_btn = tool_button("layers", "Grid view", checkable=True,
                                    on_click=lambda: self.set_mode("grid"))
        self.list_btn = tool_button("text", "List view", checkable=True,
                                    on_click=lambda: self.set_mode("list"))
        self.toolbar.add_action(self.grid_btn)
        self.toolbar.add_action(self.list_btn)
        self.toolbar.search.hide()

        filters = QWidget()
        fl = hbox(filters, (24, 12, 24, 4), 8)

        def combo(name: str, items: list[tuple[Any, str]]) -> QComboBox:
            c = QComboBox()
            c.setAccessibleName(name)
            for data, text in items:
                c.addItem(text, data)
            c.currentIndexChanged.connect(lambda *_: self.apply_filters())
            fl.addWidget(c)
            return c

        self.kind = combo("Filter by kind", KIND_FILTERS)
        self.tag = combo("Filter by tag", [("", "All tags")])
        self.date = combo("Filter by date", DATE_FILTERS)
        self.entity = combo("Filter by data", ENTITY_FILTERS)
        self.entity.currentIndexChanged.connect(lambda *_: self.reload())
        self.has_tables = QCheckBox("Has tables")
        self.has_tables.toggled.connect(lambda *_: self.apply_filters())
        fl.addWidget(self.has_tables)
        self.favs = QCheckBox("Favorites")
        self.favs.toggled.connect(lambda *_: self.apply_filters())
        fl.addWidget(self.favs)
        fl.addStretch(1)
        self.sort = QComboBox()
        self.sort.setAccessibleName("Sort")
        for k, t in SORTS:
            self.sort.addItem(t, k)
        self.sort.setCurrentIndex(max(0, self.sort.findData(win.state.ui("library_sort"))))
        self.sort.currentIndexChanged.connect(self._sort_changed)
        fl.addWidget(self.sort)
        self.body_layout.addWidget(filters)

        # selection bar
        self.selbar = QFrame()
        self.selbar.setProperty("role", "card")
        sb = hbox(self.selbar, (14, 6, 8, 6), 8)
        self.sel_label = label("", "body")
        sb.addWidget(self.sel_label)
        sb.addStretch(1)
        sb.addWidget(button("Open", "eye", size="sm", on_click=self.open_selected))
        sb.addWidget(button("Export…", "export", size="sm", on_click=self.export_selected))
        sb.addWidget(button("Tags…", size="sm", on_click=self.edit_tags))
        self.fav_btn = button("Favorite", size="sm", on_click=self.toggle_favorite)
        sb.addWidget(self.fav_btn)
        sb.addWidget(button("Delete", "trash", variant="danger", size="sm",
                            on_click=self.delete_selected,
                            shortcut=QKeySequence.StandardKey.Delete))
        wrap = QWidget()
        wl = vbox(wrap, (24, 6, 24, 0), 0)
        wl.addWidget(self.selbar)
        self.body_layout.addWidget(wrap)
        self.selbar.hide()

        self.stack = QStackedWidget()
        self.body_layout.addWidget(self.stack, 1)
        self.model = LibraryModel(self)
        self.list = LibraryList(self)
        self.list.setModel(self.model)
        self.delegate = CardDelegate(self)
        self.list.setItemDelegate(self.delegate)
        self.list.doubleClicked.connect(lambda idx: self.open_entry(idx.data(ROLE_ENTRY)))
        self.list.activated.connect(lambda idx: self.open_entry(idx.data(ROLE_ENTRY)))
        self.list.customContextMenuRequested.connect(self._context_menu)
        self.list.selectionModel().selectionChanged.connect(lambda *_: self._sel_changed())
        lw = QWidget()
        ll = vbox(lw, (19, 4, 19, 12), 0)
        ll.addWidget(self.list)
        self.stack.addWidget(lw)
        self.empty = EmptyState("library", "Your library is empty",
                                "Turn on Save to library when you extract, and every document "
                                "becomes searchable here.")
        self.empty.add_action(button("Add files…", "add", variant="primary",
                                     on_click=win.add_files_dialog))
        self.stack.addWidget(self.empty)
        self.no_results = EmptyState("search", "No documents match",
                                     "Try fewer words, or clear the filters.")
        self.no_results.add_action(button("Clear filters", on_click=self.clear_filters))
        self.stack.addWidget(self.no_results)

        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(220)
        self._debounce.timeout.connect(self.reload)
        sc = QShortcut(QKeySequence.StandardKey.Delete, self.list)
        sc.setContext(Qt.ShortcutContext.WidgetShortcut)
        sc.activated.connect(self.delete_selected)
        self.set_mode(self.mode, save=False)

    # ---------------------------------------------------------------- data
    def reload(self) -> None:
        q = self.search.text().strip()
        svc = self.win.services
        ent = self.entity.currentData() or None
        self.all_entries = (svc.library_search(q, entity_kind=ent) if q
                            else svc.library_list(entity_kind=ent))
        tags = sorted({t for e in (svc.library_list() if q or ent else self.all_entries)
                       for t in e.user_tags})
        self.has_tables.setVisible(any(e.table_count is not None for e in self.all_entries))
        cur = self.tag.currentData()
        self.tag.blockSignals(True)
        self.tag.clear()
        self.tag.addItem("All tags", "")
        for t in tags:
            self.tag.addItem(t, t)
        self.tag.setCurrentIndex(max(0, self.tag.findData(cur)))
        self.tag.blockSignals(False)
        self.apply_filters()

    def apply_filters(self) -> None:
        out = []
        kind = self.kind.currentData()
        tag = self.tag.currentData()
        days = self.date.currentData() or 0
        now = datetime.now().astimezone()
        for e in self.all_entries:
            if kind and e.kind != kind:
                continue
            if tag and tag not in e.tags:
                continue
            if days:
                created = e.created_at if e.created_at.tzinfo else e.created_at.astimezone()
                if days == 1:
                    if created.date() != now.date():
                        continue
                elif created < now - timedelta(days=days):
                    continue
            if self.has_tables.isChecked() and e.table_count is not None and not e.table_count:
                continue
            if self.favs.isChecked() and not e.favorite:
                continue
            out.append(e)
        key = self.sort.currentData()
        if not self.search.text().strip() or key != "newest":
            if key == "oldest":
                out.sort(key=lambda e: e.created_at)
            elif key == "name":
                out.sort(key=lambda e: e.title.lower())
            elif key == "pages":
                out.sort(key=lambda e: -e.page_count)
            else:
                out.sort(key=lambda e: e.created_at, reverse=True)
        self.model.set_entries(out)
        total = len(self.all_entries)
        q = self.search.text().strip()
        if q:
            self.toolbar.subtitle.setText(f"{len(out)} match{'es' if len(out) != 1 else ''}")
        else:
            self.toolbar.subtitle.setText(f"{total} document{'s' if total != 1 else ''}")
        filtered = q or len(out) != total
        if out:
            self.stack.setCurrentIndex(0)
        elif filtered and (total or q):
            self.no_results.set_text(f"No documents match “{q}”" if q else
                                     "No documents match these filters",
                                     "Try fewer words, or clear the filters.")
            self.stack.setCurrentIndex(2)
        else:
            self.stack.setCurrentIndex(1)
        self._sel_changed()

    def clear_filters(self) -> None:
        for c in (self.kind, self.tag, self.date, self.entity):
            c.setCurrentIndex(0)
        self.has_tables.setChecked(False)
        self.favs.setChecked(False)
        self.search.clear()
        self.reload()

    def _sort_changed(self) -> None:
        self.win.state.set_ui("library_sort", self.sort.currentData())
        self.apply_filters()

    def set_mode(self, mode: str, save: bool = True) -> None:
        self.mode = mode
        self.grid_btn.setChecked(mode == "grid")
        self.list_btn.setChecked(mode == "list")
        if mode == "grid":
            self.list.setViewMode(QListView.ViewMode.IconMode)
            self.list.setResizeMode(QListView.ResizeMode.Adjust)
            self.list.setMovement(QListView.Movement.Static)
            self.list.setGridSize(CardDelegate.GRID)
            self.list.setWrapping(True)
            self.list.setUniformItemSizes(True)
        else:
            self.list.setViewMode(QListView.ViewMode.ListMode)
            self.list.setGridSize(QSize())
            self.list.setWrapping(False)
            self.list.setUniformItemSizes(False)
        self.list.scheduleDelayedItemsLayout()
        if save:
            self.win.state.set_ui("library_view", mode)

    # ---------------------------------------------------------------- selection actions
    def selected(self) -> list[LibraryEntry]:
        return [i.data(ROLE_ENTRY) for i in self.list.selectionModel().selectedIndexes()]

    def _sel_changed(self) -> None:
        sel = self.selected()
        n = len(sel)
        self.selbar.setVisible(n > 0)
        self.sel_label.setText(f"{n} selected")
        all_fav = bool(sel) and all(e.favorite for e in sel)
        self.fav_btn.setText("Remove favorite" if all_fav else "Favorite")

    def open_entry(self, e: LibraryEntry | None) -> None:
        if e is not None:
            self.win.open_library_doc(e.doc_id)

    def open_selected(self) -> None:
        sel = self.selected()
        if sel:
            self.open_entry(sel[0])

    def export_selected(self) -> None:
        results = [r for r in (self.win.services.library_get(e.doc_id) for e in self.selected())
                   if r is not None]
        if results:
            self.win.export_results(results)

    def edit_tags(self) -> None:
        sel = self.selected()
        if not sel:
            return
        common = sorted(set.intersection(*[set(e.user_tags) for e in sel]))
        text, ok = QInputDialog.getText(self, "Edit tags",
                                        "Tags, separated by commas:",
                                        QLineEdit.EchoMode.Normal, ", ".join(common))
        if not ok:
            return
        new = [t.strip() for t in text.split(",") if t.strip()]
        for e in sel:
            keep = [t for t in e.user_tags if t not in common]
            self.win.services.library_set_tags(e.doc_id, sorted(set(keep + new)))
        self.reload()
        self.win.toast(f"Tags updated on {len(sel)} document{'s' if len(sel) != 1 else ''}",
                       "success", timeout_ms=2500)

    def toggle_favorite(self) -> None:
        sel = self.selected()
        if not sel:
            return
        make = not all(e.favorite for e in sel)
        for e in sel:
            self.win.services.library_set_favorite(e.doc_id, make)
        self.reload()

    def delete_selected(self) -> None:
        sel = self.selected()
        if not sel:
            return
        svc = self.win.services
        backup = []
        for e in sel:
            r = svc.library_get(e.doc_id)
            if svc.library_delete(e.doc_id) and r is not None:
                backup.append((r, list(e.user_tags), e.favorite))
        self.reload()
        n = len(sel)
        self.win.toast(f"Deleted {n} document{'s' if n != 1 else ''}", None,
                       action=("Undo", lambda: self._undo_delete(backup)), timeout_ms=8000)
        self.win.announce(f"Deleted {n} documents. Undo is available.")

    def _undo_delete(self, backup: list[tuple[Any, list[str]]]) -> None:
        for r, tags, fav in backup:
            doc_id = self.win.services.library_add(r)
            if tags:
                self.win.services.library_set_tags(doc_id, tags)
            if fav:
                self.win.services.library_set_favorite(doc_id, True)
        self.reload()
        self.win.toast("Restored", "success", timeout_ms=2000)

    def _context_menu(self, pos: QPoint) -> None:
        idx = self.list.indexAt(pos)
        if not idx.isValid():
            return
        if not self.list.selectionModel().isSelected(idx):
            self.list.setCurrentIndex(idx)
        m = QMenu(self)
        m.addAction(themed_icon("eye", "text", 16), "Open", self.open_selected)
        m.addAction(themed_icon("export", "text", 16), "Export…", self.export_selected)
        m.addSeparator()
        m.addAction("Edit tags…", self.edit_tags)
        m.addAction(self.fav_btn.text(), self.toggle_favorite)
        m.addAction("Show original in folder", self._reveal)
        m.addSeparator()
        m.addAction(themed_icon("trash", "danger", 16), "Delete", self.delete_selected)
        m.exec(self.list.viewport().mapToGlobal(pos))

    def _reveal(self) -> None:
        from pathlib import Path

        from quarry.core import platform

        sel = self.selected()
        if sel and Path(sel[0].source_path).exists():
            platform.open_in_file_manager(sel[0].source_path)
        else:
            self.win.toast("The original file isn't at its saved location anymore.", "warning")

    def on_shown(self) -> None:
        self.reload()

    def focus_target(self) -> QWidget | None:
        return self.search
