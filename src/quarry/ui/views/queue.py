"""Queue: per-file rows with thumbnails, state chips, progress, ETA and actions.

Under the "Queue" headline: a summary card (LTB Result: "4 of 6 finished", percent,
6 px progress) and one card holding the rows, separated by hairlines. State chips
are neutral badges; Failed has a red border. A failed row shows an error well:
legible copy beside a red border and icon.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QKeyEvent, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QWidget,
)

from quarry.ui.app_state import bind_icon
from quarry.ui.theme import restyle
from quarry.ui.views.base import PAD_X, View
from quarry.ui.widgets.common import (
    ICON_IDLE,
    Card,
    CopyButton,
    EmptyState,
    SmoothProgress,
    StatusChip,
    button,
    hbox,
    human_duration,
    label,
    vbox,
)
from quarry.ui.workers import QueueItem

if TYPE_CHECKING:
    from quarry.ui.main_window import MainWindow

ROLE_ID = Qt.ItemDataRole.UserRole + 1


class QueueRow(QFrame):
    def __init__(self, view: QueueView, item: QueueItem) -> None:
        super().__init__()
        self.view = view
        self.item_id = item.id
        self.setObjectName("QueueRow")
        lay = vbox(self, (8, 12, 8, 12), 10)
        top = hbox(spacing=12)
        grip = QLabel()
        grip.setToolTip("Drag to reorder (or Alt+Up / Alt+Down)")
        bind_icon(grip, "drag-handle", ICON_IDLE, 16,
                  setter=lambda i: grip.setPixmap(i.pixmap(16, 16)))
        grip.setCursor(Qt.CursorShape.OpenHandCursor)
        top.addWidget(grip)
        self.thumb = QLabel()
        self.thumb.setFixedSize(36, 48)
        self.thumb.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(self.thumb)
        mid = vbox(spacing=6)
        line1 = hbox(spacing=10)
        self.name = label(item.name, "value")
        self.name.setToolTip(str(item.path))
        line1.addWidget(self.name, 1)
        self.eta = label("", "caption")
        line1.addWidget(self.eta)
        self.chip = StatusChip(item.status)
        line1.addWidget(self.chip)
        mid.addLayout(line1)
        self.progress = SmoothProgress()
        self.progress.setAccessibleName(f"Progress for {item.name}")
        mid.addWidget(self.progress)
        self.message = label("", "caption")
        mid.addWidget(self.message)
        top.addLayout(mid, 1)
        acts = hbox(spacing=2)
        self.btn_open = button("", "eye", variant="ghost", tooltip=f"Open {item.name}",
                               on_click=lambda: view.open_item(self.item_id))
        self.btn_hold = button("", "pause", variant="ghost", tooltip="Hold this file",
                               on_click=lambda: view.toggle_hold(self.item_id))
        self.btn_retry = button("", "retry", variant="ghost", tooltip=f"Retry {item.name}",
                                on_click=lambda: view.win.queue.retry(self.item_id))
        self.btn_cancel = button("", "stop", variant="ghost", tooltip=f"Cancel {item.name}",
                                 on_click=lambda: view.win.queue.cancel(self.item_id))
        self.btn_remove = button("", "close", variant="ghost",
                                 tooltip=f"Remove {item.name} from the queue",
                                 on_click=lambda: view.win.queue.remove(self.item_id))
        for b in (self.btn_open, self.btn_hold, self.btn_retry, self.btn_cancel, self.btn_remove):
            acts.addWidget(b)
        top.addLayout(acts)
        lay.addLayout(top)

        self.error = QFrame()
        self.error.setObjectName("ErrorWell")
        el = vbox(self.error, (12, 8, 8, 8), 4)
        er = hbox(spacing=10)
        err_icon = QLabel()
        bind_icon(err_icon, "error", "error", 16,
                  setter=lambda i: err_icon.setPixmap(i.pixmap(16, 16)))
        er.addWidget(err_icon, 0, Qt.AlignmentFlag.AlignTop)
        self.error_text = label("", tone="danger", wrap=True, selectable=True)
        er.addWidget(self.error_text, 1)
        self.btn_details = button("Details", variant="ghost", size="sm", checkable=True,
                                  accessible="Show error details")
        self.btn_details.toggled.connect(self._toggle_details)
        er.addWidget(self.btn_details)
        self.btn_copy = CopyButton(self._error_report, accessible="Copy error report",
                                   tooltip="Copy error report")
        er.addWidget(self.btn_copy)
        el.addLayout(er)
        self.details = label("", "mono", wrap=True, selectable=True)
        self.details.hide()
        el.addWidget(self.details)
        lay.addWidget(self.error)
        self.error.hide()
        self._thumb_requested = False
        self.update_from(item)

    def _toggle_details(self, on: bool) -> None:
        self.details.setVisible(on)
        self.view.resize_rows()

    def _error_report(self) -> str:
        it = self.view.win.queue.get(self.item_id)
        if it is None:
            return ""
        return f"{it.path}\n{it.error or ''}\n\n{it.detail or ''}".strip()

    def _set_thumb(self, pm: QPixmap) -> None:
        if not pm.isNull():
            self.thumb.setPixmap(pm)

    def update_from(self, it: QueueItem) -> None:
        if not self._thumb_requested:
            self._thumb_requested = True
            pm = self.view.win.thumbs.get(it.path, 0, 52, self._set_thumb)
            if pm is not None:
                self._set_thumb(pm)
        self.chip.set_status(it.status)
        self.progress.set_fraction(1.0 if it.status == "done" else it.fraction)
        tone = {"failed": "danger", "done": "success", "cancelled": "warning"}.get(it.status)
        self.progress.set_tone(tone)
        msg = it.message
        if it.status == "running" and self.view.win.queue.paused:
            msg = "Paused after this page"
        elif it.status == "running" and it.page_count:
            msg = it.message or f"Page {(it.page or 0) + 1} of {it.page_count}"
        self.message.setText(msg)
        eta = it.eta()
        self.eta.setText(f"{human_duration(eta)} left" if eta is not None and eta >= 1 else "")
        st = it.status
        self.btn_open.setVisible(st == "done")
        self.btn_hold.setVisible(st in ("queued", "held"))
        bind_icon(self.btn_hold, "play" if st == "held" else "pause", "text_muted", 16,
                  active_role="text")
        self.btn_hold.setToolTip("Resume this file" if st == "held" else "Hold this file")
        self.btn_hold.setAccessibleName(self.btn_hold.toolTip())
        self.btn_retry.setVisible(st in ("failed", "cancelled"))
        self.btn_cancel.setVisible(st == "running")
        self.btn_remove.setVisible(st != "running")
        has_err = st == "failed" and bool(it.error)
        if has_err:
            self.error_text.setText(it.error or "")
            self.details.setText((it.detail or "No technical details.").strip()[-3000:])
        was = self.error.isVisible()
        self.error.setVisible(has_err)
        self.setAccessibleName(f"{it.name}, {self.chip.text()}, {round(it.fraction * 100)}%")
        if was != has_err:
            self.view.resize_rows()

    def set_selected(self, on: bool) -> None:
        restyle(self, selected=on)


class QueueList(QListWidget):
    def __init__(self, view: QueueView) -> None:
        super().__init__()
        self.view = view
        self.setObjectName("QueueList")
        self.setAccessibleName("Queue")
        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setSpacing(0)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.model().rowsMoved.connect(lambda *_: view.sync_order())

    def keyPressEvent(self, e: QKeyEvent) -> None:  # noqa: N802
        it = self.currentItem()
        iid = it.data(ROLE_ID) if it is not None else None
        if iid and e.modifiers() & Qt.KeyboardModifier.AltModifier and e.key() in (
                Qt.Key.Key_Up, Qt.Key.Key_Down):
            d = -1 if e.key() == Qt.Key.Key_Up else 1
            idx = self.view.win.queue.index_of(iid)
            self.view.win.queue.move(iid, idx + d)
            return
        if iid and e.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.view.win.queue.remove(iid)
            return
        if iid and e.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.view.open_item(iid)
            return
        super().keyPressEvent(e)


class QueueView(View):
    nav_key = "queue"

    def __init__(self, win: MainWindow) -> None:
        super().__init__(win, "Queue", "")
        q = win.queue
        self.rows: dict[str, QueueRow] = {}
        self.items: dict[str, QListWidgetItem] = {}
        self.btn_pause = button("Pause", accessible="Pause the queue",
                                on_click=self.toggle_pause, shortcut="Ctrl+P")
        self.btn_retry = button("Retry failed", on_click=q.retry_failed)
        self.btn_clear = button("Clear finished", variant="ghost", on_click=q.clear_finished)
        self.btn_cancel = button("Cancel all", variant="ghost", on_click=q.cancel_all)
        for b in (self.btn_clear, self.btn_cancel, self.btn_retry, self.btn_pause):
            self.toolbar.add_action(b)

        self.stack = QStackedWidget()
        self.body_layout.addWidget(self.stack)
        empty_page = QWidget()
        el = vbox(empty_page, (PAD_X, 0, PAD_X, PAD_X))
        self.empty = EmptyState("queue", "Nothing in the queue",
                                "Add images or PDFs and press Extract. Files run here one "
                                "after another, and you can keep working while they do.")
        self.empty.add_action(button("Add files…", on_click=win.add_files_dialog))
        self.empty.add_action(button("Go to Import", variant="ghost",
                                     on_click=lambda: win.navigate("home")))
        el.addWidget(self.empty)
        self.stack.addWidget(empty_page)

        page = QWidget()
        outer = hbox(page, (PAD_X, 0, PAD_X, PAD_X), 0)
        column = QWidget()
        column.setMaximumWidth(820)
        pl = vbox(column, (0, 0, 0, 0), 16)
        outer.addWidget(column, 1)
        outer.addStretch(0)
        self.summary_card = Card(padding=24, spacing=14)
        row = hbox(spacing=8)
        self.summary_title = label("Batch progress", "title")
        row.addWidget(self.summary_title)
        row.addStretch(1)
        self.summary_eta = label("", "body")
        row.addWidget(self.summary_eta)
        self.summary_pct = label("", "value")
        row.addWidget(self.summary_pct)
        self.summary_card.add(row)
        self.overall = SmoothProgress()
        self.overall.setAccessibleName("Overall progress")
        self.summary_card.add(self.overall)
        pl.addWidget(self.summary_card)
        self.list_card = Card("Files", padding=16, spacing=8)
        self.list_card.head.setContentsMargins(8, 8, 8, 0)
        self.list = QueueList(self)
        self.list.itemDoubleClicked.connect(
            lambda it: self.open_item(it.data(ROLE_ID)))
        self.list.currentItemChanged.connect(self._sel_changed)
        self.list_card.add(self.list, 1)
        pl.addWidget(self.list_card, 1)
        self.stack.addWidget(page)

        self.shortcut("Ctrl+P", self.toggle_pause)
        q.itemAdded.connect(self._add)
        q.itemChanged.connect(self._changed)
        q.itemRemoved.connect(self._removed)
        q.orderChanged.connect(self._reorder)
        q.summaryChanged.connect(self.refresh_summary)
        q.pausedChanged.connect(lambda _p: self._paused_changed())
        self.refresh_summary()

    # -------------------------------------------------------------- list sync
    def _add(self, iid: str) -> None:
        it = self.win.queue.get(iid)
        if it is None:
            return
        lw = QListWidgetItem()
        lw.setData(ROLE_ID, iid)
        lw.setText("")
        lw.setFlags(lw.flags() | Qt.ItemFlag.ItemIsDragEnabled)
        self.list.addItem(lw)
        row = QueueRow(self, it)
        lw.setSizeHint(row.sizeHint())
        self.list.setItemWidget(lw, row)
        self.rows[iid] = row
        self.items[iid] = lw
        self.stack.setCurrentIndex(1)

    def _changed(self, iid: str) -> None:
        it = self.win.queue.get(iid)
        row = self.rows.get(iid)
        if it is not None and row is not None:
            row.update_from(it)

    def _removed(self, iid: str) -> None:
        lw = self.items.pop(iid, None)
        self.rows.pop(iid, None)
        if lw is not None:
            self.list.takeItem(self.list.row(lw))
        if not self.items:
            self.stack.setCurrentIndex(0)

    def _rebuild(self) -> None:
        cur = self.list.currentItem()
        cur_id = cur.data(ROLE_ID) if cur is not None else None
        self.list.clear()
        self.rows.clear()
        self.items.clear()
        for it in self.win.queue.items:
            self._add(it.id)
        if cur_id in self.items:
            self.list.setCurrentItem(self.items[cur_id])

    def _reorder(self) -> None:
        ids = [self.list.item(i).data(ROLE_ID) for i in range(self.list.count())]
        if ids != [i.id for i in self.win.queue.items]:
            self._rebuild()

    def sync_order(self) -> None:
        """After a drag-move in the list, push the new order to the queue."""
        ids = [self.list.item(i).data(ROLE_ID) for i in range(self.list.count())]
        missing = any(self.list.itemWidget(self.list.item(i)) is None
                      for i in range(self.list.count()))
        self.win.queue.reorder(ids)
        if missing:
            self._rebuild()

    def resize_rows(self) -> None:
        for iid, row in self.rows.items():
            lw = self.items.get(iid)
            if lw is not None:
                row.adjustSize()
                lw.setSizeHint(QSize(lw.sizeHint().width(), row.sizeHint().height()))

    def _sel_changed(self, cur: QListWidgetItem | None, prev: QListWidgetItem | None) -> None:
        for lw, on in ((prev, False), (cur, True)):
            if lw is not None:
                row = self.rows.get(lw.data(ROLE_ID))
                if row is not None:
                    row.set_selected(on)

    # -------------------------------------------------------------- actions
    def open_item(self, iid: str) -> None:
        it = self.win.queue.get(iid)
        if it is not None and it.result is not None:
            self.win.open_result(it.result, origin="queue")

    def toggle_hold(self, iid: str) -> None:
        it = self.win.queue.get(iid)
        if it is not None:
            self.win.queue.hold(iid, it.status != "held")

    def toggle_pause(self) -> None:
        q = self.win.queue
        q.resume() if q.paused else q.pause()

    def _paused_changed(self) -> None:
        for it in self.win.queue.running():
            self._changed(it.id)
        self.refresh_summary()

    def refresh_summary(self) -> None:
        q = self.win.queue
        c = q.counts()
        total = len(q.items)
        running = c.get("running", 0)
        done = c.get("done", 0)
        failed = c.get("failed", 0)
        parts = [f"{total} file{'s' if total != 1 else ''}"]
        if running:
            parts.append(f"{running} running")
        if failed:
            parts.append(f"{failed} failed")
        if q.paused:
            parts.append("paused")
        self.header.set_subtitle(" · ".join(parts) if total else "")
        frac = q.overall_fraction()
        self.overall.set_fraction(frac)
        if total and done == total:
            tone = "success"
        elif failed and not q.is_active():
            tone = "danger" if not done else "warning"
        else:
            tone = None
        self.overall.set_tone(tone)
        self.summary_pct.setText(f"{round(frac * 100)}%")
        finished = done + failed + c.get("cancelled", 0)
        self.summary_title.setText(f"{finished} of {total} finished" if total else
                                   "Batch progress")
        eta = q.eta()
        self.summary_eta.setText(f"About {human_duration(eta)} left" if eta and q.is_active()
                                 else ("Paused" if q.paused else ""))
        self.btn_pause.setText("Resume" if q.paused else "Pause")
        self.btn_pause.setAccessibleName("Resume the queue" if q.paused else "Pause the queue")
        self.btn_retry.setEnabled(failed > 0)
        self.btn_clear.setEnabled(finished > 0)
        self.btn_cancel.setEnabled(q.is_active())
        if total and self.stack.currentIndex() == 0:
            self.stack.setCurrentIndex(1)
        # refresh ETAs on running rows (tick)
        for it in q.running():
            row = self.rows.get(it.id)
            if row is not None:
                eta_i = it.eta()
                row.eta.setText(f"{human_duration(eta_i)} left"
                                if eta_i is not None and eta_i >= 1 else "")

    def focus_target(self) -> QWidget | None:
        return self.list if self.items else None
