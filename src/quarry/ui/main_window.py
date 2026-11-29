"""Main window: sidebar + stacked views, native menus, status bar, toasts, palette."""

from __future__ import annotations

import base64
import contextlib
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QByteArray, QEvent, QObject, Qt, QUrl
from PySide6.QtGui import (
    QAccessible,
    QAccessibleAnnouncementEvent,
    QAction,
    QActionGroup,
    QCloseEvent,
    QDesktopServices,
    QDragEnterEvent,
    QDropEvent,
    QGuiApplication,
    QImage,
    QKeyEvent,
    QKeySequence,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QFileDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPlainTextEdit,
    QSplitter,
    QStackedWidget,
    QTextEdit,
    QToolButton,
    QWidget,
)

from quarry import __version__
from quarry.core import platform
from quarry.core import settings as core_settings
from quarry.core.models import ExtractionResult
from quarry.core.pipeline_types import ExportTarget, JobSpec
from quarry.ui import motion
from quarry.ui.app_state import AppState, bind_icon
from quarry.ui.dialogs.crash import log_dir
from quarry.ui.dialogs.export_dialog import ExportDialog
from quarry.ui.dialogs.sheet import confirm, info_rows
from quarry.ui.history_store import HistoryStore, JobRecord
from quarry.ui.services import Services, TesseractStatus
from quarry.ui.sidebar import Sidebar
from quarry.ui.theme import current_theme, restyle
from quarry.ui.thumbnails import ThumbnailCache
from quarry.ui.views.base import View
from quarry.ui.views.history import HistoryView
from quarry.ui.views.home import HomeView
from quarry.ui.views.library import LibraryView
from quarry.ui.views.queue import QueueView
from quarry.ui.views.settings import SettingsView
from quarry.ui.views.viewer import ViewerView
from quarry.ui.widgets.command_palette import Command, CommandPalette
from quarry.ui.widgets.common import SmoothProgress, hbox, human_duration, shortcut_text
from quarry.ui.widgets.dropzone import paths_from_mime
from quarry.ui.widgets.toast import ToastHost
from quarry.ui.workers import JobQueue, run_task

TEXT_INPUTS = (QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox)


class _PasteFilter(QObject):
    """Cmd/Ctrl+V outside text fields pastes an image or files into Quarry."""

    def __init__(self, win: MainWindow) -> None:
        super().__init__(win)
        self.win = win

    def eventFilter(self, obj: QObject, e: QEvent) -> bool:  # noqa: N802
        if e.type() != QEvent.Type.ShortcutOverride or not isinstance(e, QKeyEvent) \
                or not e.matches(QKeySequence.StandardKey.Paste):
            return False
        focus = QApplication.focusWidget()
        if focus is None or focus.window() is not self.win or isinstance(focus, TEXT_INPUTS):
            return False
        if self.win.paste_from_clipboard(quiet=True):
            e.accept()
            return True
        return False


class _KeyboardFocusOnly(QObject):
    """Buttons take focus from the keyboard only (``Qt.TabFocus``), so the 2 px focus
    ring shows for keyboard use and never lingers after a click (no :focus-visible
    in Qt)."""

    def eventFilter(self, obj: QObject, e: QEvent) -> bool:  # noqa: N802
        if e.type() == QEvent.Type.Polish and isinstance(obj, QAbstractButton) \
                and obj.focusPolicy() == Qt.FocusPolicy.StrongFocus:
            obj.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        return False


_focus_filter: _KeyboardFocusOnly | None = None


class MainWindow(QMainWindow):
    def __init__(self, state: AppState, services: Services) -> None:
        super().__init__()
        self.state = state
        self.services = services
        self.setWindowTitle("Quarry")
        self.setAcceptDrops(True)
        self.setMinimumSize(980, 620)
        global _focus_filter
        app = QApplication.instance()
        if _focus_filter is None and app is not None:
            _focus_filter = _KeyboardFocusOnly(app)
            app.installEventFilter(_focus_filter)
        self.history = HistoryStore()
        self.thumbs = ThumbnailCache(services, parent=self)
        self.queue = JobQueue(services, int(state.ui("parallel_jobs") or 1), self)
        self.tesseract: TesseractStatus = TesseractStatus(None)
        self._theme_buttons: list[QToolButton] = []
        self._batch_meta: dict[str, dict[str, object]] = {}
        self.confirm_quit = True  # ask before quitting with running jobs (tests turn it off)
        motion.set_reduced_motion(state.reduce_motion)

        central = QWidget()
        self.setCentralWidget(central)
        row = hbox(central)
        self.sidebar = Sidebar(self)
        self.sidebar.navigate.connect(self.navigate)
        self.sidebar.recentClicked.connect(lambda f: self.add_paths([Path(f)]))
        row.addWidget(self.sidebar)
        self.stack = QStackedWidget()
        row.addWidget(self.stack, 1)

        self.home = HomeView(self)
        self.queue_view = QueueView(self)
        self.library = LibraryView(self)
        self.history_view = HistoryView(self)
        self.settings_view = SettingsView(self)
        self.viewer = ViewerView(self)
        self.views: dict[str, View] = {
            "home": self.home, "queue": self.queue_view, "library": self.library,
            "history": self.history_view, "settings": self.settings_view,
            "viewer": self.viewer,
        }
        for v in self.views.values():
            self.stack.addWidget(v)
        self.current = "home"

        self.toasts = ToastHost(central)
        self.palette_ = CommandPalette(central, lambda q: self.services.library_search(q, 8))
        self.palette_.openDocument.connect(self.open_library_doc)

        self._build_status_bar()
        self._build_menus()
        self.palette_.set_commands(self._commands())

        self.queue.summaryChanged.connect(self._queue_summary)
        self.queue.batchFinished.connect(self._batch_finished)
        self.queue.exportFinished.connect(self._export_finished)
        self.queue.itemFinished.connect(self._item_finished)
        state.themeChanged.connect(self._on_theme)
        state.recentChanged.connect(self.sidebar.refresh_recent)
        self._paste_filter = _PasteFilter(self)
        QApplication.instance().installEventFilter(self._paste_filter)  # type: ignore[union-attr]

        self.sidebar.set_collapsed(bool(state.ui("sidebar_collapsed")), animate=False)
        self._restore_geometry()
        self.refresh_environment()
        self._on_theme(current_theme())
        self.navigate("home")

    # ================================================================== navigation
    def navigate(self, key: str) -> None:
        view = self.views.get(key)
        if view is None:
            return
        prev = self.current
        self.current = key
        self.stack.setCurrentWidget(view)
        self.sidebar.set_current(key)
        view.on_shown()
        title = {"home": "Import", "viewer": self.viewer.header.full_title()}.get(
            key, key.capitalize())
        self.setWindowTitle(f"{title} — Quarry")
        del prev  # views appear instantly: no entrance animation (ybz design system)
        target = view.focus_target()
        if target is not None and target.isVisible():
            target.setFocus(Qt.FocusReason.OtherFocusReason)
        self._sync_actions()

    def open_palette(self, text: str = "") -> None:
        self.palette_.set_commands(self._commands())
        self.palette_.open(text)

    # ================================================================== adding files
    def add_files_dialog(self) -> None:
        start = self.state.settings.last_open_dir or str(Path.home())
        files, _ = QFileDialog.getOpenFileNames(
            self, "Add files", start, self.services.file_dialog_filter())
        if files:
            paths = [Path(f) for f in files]
            self.state.set("last_open_dir", str(paths[0].parent))
            self.add_paths(paths)

    def add_folder_dialog(self) -> None:
        start = self.state.settings.last_open_dir or str(Path.home())
        d = QFileDialog.getExistingDirectory(self, "Add folder", start)
        if d:
            self.state.set("last_open_dir", str(Path(d)))
            self.add_paths([Path(d)])

    def add_paths(self, paths: list[Path]) -> None:
        paths = [Path(p) for p in paths]
        if not paths:
            return
        self.home.stage(paths)
        self.state.add_recent(paths)
        if self.current != "home":
            self.navigate("home")
        n = len(paths)
        self.announce(f"Added {n} item{'s' if n != 1 else ''}. Press Extract to start.")

    def add_image(self, img: QImage) -> None:
        if img is None or img.isNull():
            return
        d = core_settings.cache_dir() / "pasted"
        d.mkdir(parents=True, exist_ok=True)
        path = d / f"pasted-{datetime.now():%Y%m%d-%H%M%S}.png"
        if img.save(str(path), "PNG"):
            self.add_paths([path])
            self.toast("Pasted image added", "success", timeout_ms=2500)
        else:
            self.toast("Couldn't save the pasted image.", "danger")

    def paste_from_clipboard(self, quiet: bool = False) -> bool:
        mime = QGuiApplication.clipboard().mimeData()
        if mime is None:
            return False
        paths = [p for p in paths_from_mime(mime)
                 if p.is_dir() or p.suffix.lower() in self.services.supported_extensions()]
        if paths:
            self.add_paths(paths)
            return True
        if mime.hasImage():
            img = QGuiApplication.clipboard().image()
            if not img.isNull():
                self.add_image(img)
                return True
        if not quiet:
            self.toast("The clipboard has no image or files to add.", "info", timeout_ms=3000)
        return False

    # drag & drop anywhere on the window
    def dragEnterEvent(self, e: QDragEnterEvent) -> None:  # noqa: N802
        if e.mimeData().hasUrls() or e.mimeData().hasImage():
            e.acceptProposedAction()

    def dropEvent(self, e: QDropEvent) -> None:  # noqa: N802
        if not self.home.drop.handle_mime(e.mimeData()):
            return
        e.acceptProposedAction()

    # ================================================================== jobs
    def start_job(self, files: list[Path], spec: JobSpec, merged: list[ExportTarget],
                  preset_id: str | None) -> None:
        svc = self.services
        inputs = list(files)

        def work() -> list[Path]:
            return svc.discover(inputs, recursive=True)

        def done(found: list[Path]) -> None:
            if not found:
                self.toast("No images or PDFs found in what you added.", "warning")
                return
            bid = self.queue.add_batch(found, spec, merged)
            full = JobSpec.from_dict(spec.to_dict())
            full.exports = list(spec.exports) + list(merged)
            self._batch_meta[bid] = {"spec": full, "preset": preset_id, "wall": time.time()}
            self.state.add_recent(inputs)
            n = len(found)
            self.navigate("queue")
            self.toast(f"Added {n} file{'s' if n != 1 else ''} to the queue", "info",
                       timeout_ms=2500)

        run_task(work, done, lambda err: self.toast(f"Couldn't read the folder: {err}",
                                                    "danger"))

    def _item_finished(self, iid: str) -> None:
        it = self.queue.get(iid)
        if it is not None and it.status == "failed":
            self.announce(f"{it.name} failed: {it.error or ''}")

    def _batch_finished(self, bid: str) -> None:
        batch = self.queue.batches.get(bid)
        if batch is None:
            return
        items = [self.queue.get(i) for i in batch.item_ids]
        items = [i for i in items if i is not None]
        ok = [i for i in items if i.status == "done"]
        failed = [i for i in items if i.status == "failed"]
        cancelled = [i for i in items if i.status == "cancelled"]
        meta = self._batch_meta.get(bid, {})
        spec: JobSpec = meta.get("spec", batch.spec)  # type: ignore[assignment]
        dur = time.monotonic() - batch.started
        pages = sum(i.result.document.page_count for i in ok if i.result)
        d = spec.to_dict()
        d.pop("inputs", None)
        d.pop("job_id", None)
        exports = [str(t.path) for t in spec.exports]
        rec = JobRecord(bid, float(meta.get("wall", batch.started_wall)), dur,  # type: ignore[arg-type]
                        [str(i.path) for i in items], len(ok), len(failed), len(cancelled),
                        pages, d, [i.result.document.id for i in ok if i.result
                                   and spec.save_to_library],
                        exports, meta.get("preset"))  # type: ignore[arg-type]
        self.history.add(rec)
        if self.current == "history":
            self.history_view.reload()
        n = len(ok)
        if n and not failed:
            pg = f"{pages} page{'s' if pages != 1 else ''}"
            msg = f"Extracted {n} file{'s' if n != 1 else ''} ({pg}) in {human_duration(dur)}"
            tone = "success"
        elif n:
            msg = f"Extracted {n} file{'s' if n != 1 else ''}. {len(failed)} couldn't be read."
            tone = "warning"
        elif failed:
            msg = f"{len(failed)} file{'s' if len(failed) != 1 else ''} couldn't be read. " \
                  "Open the queue for details."
            tone = "danger"
        else:
            msg = "Job cancelled"
            tone = None
        action: tuple[str, Callable[[], object]] | None = None
        if n == 1 and ok[0].result is not None:
            r = ok[0].result
            action = ("Open", lambda: self.open_result(r, origin="queue"))
        elif spec.exports and n:
            folder = spec.exports[0].path
            folder = folder if folder.suffix == "" else folder.parent
            action = ("Show files", lambda: platform.open_in_file_manager(folder, reveal=False))
        elif n:
            action = ("Open library", lambda: self.navigate("library"))
        self.toast(msg, tone, action=action)
        self.announce(msg)
        if self.current in ("library", "home"):
            self.views[self.current].on_shown()

    def _export_finished(self, bid: str, res: object) -> None:
        if isinstance(res, str):
            self.toast(f"Export failed: {res}", "danger")
            return
        paths = list(res)  # type: ignore[call-overload]
        if paths:
            first = Path(paths[0])
            self.toast(f"Saved {first.name}" + (f" and {len(paths) - 1} more" if len(paths) > 1
                                                 else ""), "success",
                       action=("Show", lambda: platform.open_in_file_manager(first)))

    def _queue_summary(self) -> None:
        q = self.queue
        active = [i for i in q.items if not i.is_final]
        self.sidebar.set_queue_count(len(active))
        c = q.counts()
        if active:
            eta = q.eta()
            txt = f"{c.get('running', 0)} running · {len(active)} left"
            if eta:
                txt += f" · about {human_duration(eta)}"
            if q.paused:
                txt = f"Paused · {len(active)} left"
            self.status_queue.setText(txt)
            self.status_progress.show()
            self.status_progress.set_fraction(q.overall_fraction())
        else:
            done = c.get("done", 0)
            self.status_queue.setText(f"{done} done" if q.items else "Queue empty")
            self.status_progress.hide()

    # ================================================================== results / export
    def open_result(self, result: ExtractionResult, origin: str = "library") -> None:
        self.viewer.set_result(result, origin)
        self.navigate("viewer")

    def open_library_doc(self, doc_id: str) -> None:
        r = self.services.library_get(doc_id)
        if r is None:
            self.toast("That document is no longer in the library.", "warning")
            return
        self.open_result(r, "library")

    def export_results(self, results: list[ExtractionResult]) -> None:
        if not results:
            self.toast("Nothing to export yet. Open a document or select some in the "
                       "library.", "info")
            return
        dlg = ExportDialog(self, results)
        if dlg.exec() != ExportDialog.DialogCode.Accepted:
            return
        targets = dlg.targets()
        open_after = dlg.open_after.isChecked()
        svc = self.services
        out_dir = Path(dlg.dest.text().strip())

        def work() -> list[Path]:
            out: list[Path] = []
            for t in targets:
                out.extend(svc.export(results, t))
            return out

        def done(paths: list[Path]) -> None:
            n = len(paths)
            self.toast(f"Saved {n} file{'s' if n != 1 else ''} to {out_dir.name or out_dir}",
                       "success",
                       action=("Show", lambda: platform.open_in_file_manager(out_dir,
                                                                             reveal=False)))
            self.announce(f"Export finished. {n} files saved.")
            if open_after:
                with contextlib.suppress(Exception):
                    platform.open_in_file_manager(paths[0] if paths else out_dir)

        self.toast("Exporting…", None, timeout_ms=1500)
        run_task(work, done, lambda err: self.toast(f"Export failed: {err}", "danger"))

    def export_current(self) -> None:
        if self.current == "viewer" and self.viewer.result is not None:
            self.export_results([self.viewer.result])
        elif self.current == "library" and self.library.selected():
            self.library.export_selected()
        else:
            done = [i.result for i in self.queue.items if i.result is not None]
            self.export_results(done)

    # ================================================================== environment
    def refresh_environment(self) -> None:
        self.state.save_now()
        self.services.reload_engines()
        self.tesseract = self.services.tesseract_status(self.state.settings.tesseract_cmd)
        st = self.tesseract
        if st.found:
            self.status_tess.setText(f"Tesseract {st.version or ''}".strip())
            restyle(self.status_tess, tone="muted")
            self.status_tess.setToolTip(st.path or "")
            self.status_fix.hide()
        else:
            self.status_tess.setText("Tesseract missing")
            restyle(self.status_tess, tone="danger")
            self.status_tess.setToolTip("Install Tesseract for the most accurate printed text")
            self.status_fix.show()
        self._update_engine_label()
        self.home.inspector.populate_engines()
        self.home.refresh()

    def _update_engine_label(self) -> None:
        eng = self.home.inspector.engine.currentText() if hasattr(self, "home") else "Auto"
        langs = "+".join(self.home.inspector.langs.selected()) if hasattr(self, "home") else ""
        self.status_engine.setText(f"Engine: {eng}" + (f" · {langs}" if langs else ""))

    # ================================================================== chrome
    def _build_status_bar(self) -> None:
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.status_engine = QLabel("")
        self.status_engine.setAccessibleName("Engine in use")
        self.status_tess = QLabel("")
        self.status_tess.setProperty("role", "badge")
        self.status_fix = QLabel('<a href="#fix">Fix</a>')
        self.status_fix.setObjectName("StatusLink")
        self.status_fix.setTextFormat(Qt.TextFormat.RichText)
        self.status_fix.setAccessibleName("Fix Tesseract setup")
        self.status_fix.linkActivated.connect(self._fix_tesseract)
        self.status_fix.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.status_queue = QLabel("Queue empty")
        self.status_queue.setAccessibleName("Queue status")
        self.status_progress = SmoothProgress()
        self.status_progress.setFixedWidth(120)
        self.status_progress.setAccessibleName("Queue progress")
        self.status_progress.hide()
        left = QWidget()
        ll = hbox(left, (16, 2, 0, 2), 10)
        ll.addWidget(self.status_engine)
        ll.addWidget(self.status_tess)
        ll.addWidget(self.status_fix)
        ll.addStretch(1)
        sb.addWidget(left, 1)
        right = QWidget()
        rl = hbox(right, (0, 2, 16, 2), 12)
        rl.addWidget(self.status_queue)
        rl.addWidget(self.status_progress)
        rl.addWidget(QLabel("Local only"))
        sb.addPermanentWidget(right)
        self.home.inspector.changed.connect(self._update_engine_label)

    def _fix_tesseract(self, *_: object) -> None:
        self.navigate("settings")
        self.settings_view.show_section("OCR")

    def _action(self, menu: QMenu, text: str, fn: Callable[[], object],
                shortcut: QKeySequence | QKeySequence.StandardKey | str | None = None,
                role: QAction.MenuRole | None = None, checkable: bool = False,
                icon_name: str | None = None) -> QAction:
        a = QAction(text, self)
        if shortcut is not None:
            a.setShortcut(QKeySequence(shortcut))
        if role is not None:
            a.setMenuRole(role)
        else:
            a.setMenuRole(QAction.MenuRole.NoRole)
        a.setCheckable(checkable)
        if icon_name:
            bind_icon(a, icon_name, "text", 16)
        a.triggered.connect(lambda *_: fn())
        menu.addAction(a)
        return a

    def _build_menus(self) -> None:
        mb = self.menuBar()
        R = QAction.MenuRole
        SK = QKeySequence.StandardKey
        f = mb.addMenu("&File")
        self._action(f, "Add files…", self.add_files_dialog, SK.Open, icon_name="add")
        self._action(f, "Add folder…", self.add_folder_dialog, "Ctrl+Shift+O",
                     icon_name="folder")
        paste = QAction("Paste image", self)
        paste.setShortcut(QKeySequence(SK.Paste))
        paste.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)  # handled by _PasteFilter
        paste.setMenuRole(R.NoRole)
        paste.triggered.connect(lambda *_: self.paste_from_clipboard())
        f.addAction(paste)
        self.recent_menu = f.addMenu("Open recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        f.addSeparator()
        self.act_export = self._action(f, "Export…", self.export_current, "Ctrl+E",
                                       icon_name="export")
        f.addSeparator()
        self._action(f, "Settings…", lambda: self.navigate("settings"), SK.Preferences,
                     role=R.PreferencesRole)
        if not platform.IS_MAC:
            f.addSeparator()
        self._action(f, "Quit Quarry", self.close, SK.Quit, role=R.QuitRole)

        e = mb.addMenu("&Edit")
        self._action(e, "Find…", self.find, SK.Find)
        self._action(e, "Select all documents", lambda: self.library.list.selectAll()
                     if self.current == "library" else None)
        e.addSeparator()
        self._action(e, "Command palette…", self.open_palette, "Ctrl+K")

        v = mb.addMenu("&View")
        for key, label_, sc in (("home", "Import", "Ctrl+1"), ("queue", "Queue", "Ctrl+2"),
                                ("library", "Library", "Ctrl+3"), ("history", "History",
                                                                    "Ctrl+4")):
            self._action(v, label_, lambda k=key: self.navigate(k), sc)
        v.addSeparator()
        self.act_sidebar = self._action(v, "Show sidebar labels",
                                        self.sidebar.toggle_collapsed, "Ctrl+\\",
                                        checkable=True)
        self.act_overlay = self._action(v, "Show text boxes", self._toggle_overlay, "Ctrl+B",
                                        checkable=True)
        self.act_overlay.setChecked(bool(self.state.ui("overlay_visible")))
        v.addSeparator()
        self._action(v, "Zoom in", lambda: self.viewer.canvas.zoom_in(), SK.ZoomIn)
        self._action(v, "Zoom out", lambda: self.viewer.canvas.zoom_out(), SK.ZoomOut)
        self._action(v, "Fit page", lambda: self.viewer.canvas.fit(), "Ctrl+0")
        v.addSeparator()
        theme = v.addMenu("Theme")
        group = QActionGroup(self)
        self.theme_actions: dict[str, QAction] = {}
        for key, label_ in (("light", "Light"), ("dark", "Dark"), ("system", "Match system")):
            a = self._action(theme, label_, lambda k=key: self.state.apply_theme(k),
                             checkable=True)
            group.addAction(a)
            self.theme_actions[key] = a
        self.theme_actions.get(self.state.settings.theme, self.theme_actions["system"]) \
            .setChecked(True)
        self._action(v, "Toggle light/dark", self.toggle_theme, "Ctrl+Shift+L")

        w = mb.addMenu("&Window")
        self._action(w, "Minimize", self.showMinimized, "Ctrl+M")
        self._action(w, "Zoom", lambda: self.showNormal() if self.isMaximized()
                     else self.showMaximized())
        self._action(w, "Enter full screen", lambda: self.showNormal() if self.isFullScreen()
                     else self.showFullScreen(), SK.FullScreen)

        h = mb.addMenu("&Help")
        self._action(h, "Keyboard shortcuts", self.show_shortcuts, "Ctrl+/")
        self._action(h, "Diagnostics (copy report)", self.copy_diagnostics)
        self._action(h, "Open log folder", lambda: platform.open_in_file_manager(
            log_dir(), reveal=False))
        self._action(h, "Tesseract install guide", lambda: QDesktopServices.openUrl(
            QUrl("https://tesseract-ocr.github.io/tessdoc/Installation.html")))
        h.addSeparator()
        self._action(h, "About Quarry", self.show_about, role=R.AboutRole)
        self._action(h, "About Qt", QApplication.aboutQt, role=R.AboutQtRole)

    def _fill_recent_menu(self) -> None:
        m = self.recent_menu
        m.clear()
        files = self.state.settings.recent_files
        for fp in files[:15]:
            p = Path(fp)
            a = m.addAction(p.name or fp)
            a.setToolTip(fp)
            a.triggered.connect(lambda *_, p=p: self.add_paths([p]))
        if not files:
            a = m.addAction("No recent files")
            a.setEnabled(False)
        else:
            m.addSeparator()
            m.addAction("Clear recent", self.state.clear_recent)

    def _commands(self) -> list[Command]:
        sc = shortcut_text
        cmds = [
            Command("Add files…", self.add_files_dialog, "add", sc(QKeySequence.StandardKey.Open),
                    "open import"),
            Command("Add folder…", self.add_folder_dialog, "folder", sc("Ctrl+Shift+O"),
                    "import directory"),
            Command("Paste image from clipboard", self.paste_from_clipboard, "image",
                    sc(QKeySequence.StandardKey.Paste)),
            Command("Go to Import", lambda: self.navigate("home"), "import", sc("Ctrl+1")),
            Command("Go to Queue", lambda: self.navigate("queue"), "queue", sc("Ctrl+2")),
            Command("Go to Library", lambda: self.navigate("library"), "library", sc("Ctrl+3")),
            Command("Go to History", lambda: self.navigate("history"), "history", sc("Ctrl+4")),
            Command("Open settings", lambda: self.navigate("settings"), "settings",
                    sc(QKeySequence.StandardKey.Preferences), "preferences"),
            Command("Export…", self.export_current, "export", sc("Ctrl+E")),
            Command("Toggle light/dark theme", self.toggle_theme, "moon", sc("Ctrl+Shift+L"),
                    "dark mode appearance"),
            Command("Pause or resume the queue", self.queue_view.toggle_pause, "pause"),
            Command("Retry failed files", self.queue.retry_failed, "retry"),
            Command("Copy diagnostics report", self.copy_diagnostics, "copy", "",
                    "doctor support"),
            Command("Keyboard shortcuts", self.show_shortcuts, "info", sc("Ctrl+/")),
        ]
        from quarry.ui.presets import PRESETS

        for p in PRESETS:
            cmds.append(Command(f"Preset: {p.title}", lambda p=p: (
                self.navigate("home"), self.home.choose_preset(p)), p.icon, "", p.description))
        return cmds

    # ================================================================== small actions
    def find(self) -> None:
        if self.current == "viewer":
            self.viewer._focus_find()
        elif self.current == "library":
            self.library.search.setFocus()
            self.library.search.selectAll()
        else:
            self.open_palette()

    def _toggle_overlay(self) -> None:
        on = self.act_overlay.isChecked()
        self.viewer.set_overlay(on)

    def sync_overlay_action(self, on: bool) -> None:
        if hasattr(self, "act_overlay"):
            self.act_overlay.setChecked(on)

    def _sync_actions(self) -> None:
        if hasattr(self, "act_sidebar"):
            self.act_sidebar.setChecked(not self.sidebar.collapsed)

    def toggle_theme(self) -> None:
        self.state.apply_theme("light" if current_theme() == "dark" else "dark")

    def register_theme_button(self, b: QToolButton) -> None:
        self._theme_buttons.append(b)

    def _on_theme(self, name: str) -> None:
        for b in self._theme_buttons:
            with contextlib.suppress(RuntimeError):
                bind_icon(b, "sun" if name == "dark" else "moon", "text", 18)
                b.setToolTip(f"Switch to {'light' if name == 'dark' else 'dark'} theme "
                             f"({shortcut_text('Ctrl+Shift+L')})")
                b.setAccessibleName(f"Switch to {'light' if name == 'dark' else 'dark'} theme")
        if hasattr(self, "theme_actions"):
            a = self.theme_actions.get(self.state.settings.theme)
            if a is not None:
                a.setChecked(True)
        self.sidebar.refresh_logo()
        self.viewer.canvas.restyle()
        self.library.list.viewport().update()
        if self.current == "settings":
            self.settings_view.load()

    def toast(self, text: str, tone: str | None = None,
              action: tuple[str, Callable[[], object]] | None = None,
              timeout_ms: int = 5000) -> None:
        self.toasts.show(text, tone, action, timeout_ms)

    def announce(self, text: str) -> None:
        """Screen-reader announcement (Qt 6.8+), mirrored in the status bar."""
        self.statusBar().showMessage(text, 6000)
        with contextlib.suppress(Exception):
            ev = QAccessibleAnnouncementEvent(self, text)
            QAccessible.updateAccessibility(ev)

    def diagnostics_text(self) -> str:
        info = self.services.diagnostics()
        info["UI scale"] = str(self.state.ui("ui_scale"))
        info["Theme"] = f"{self.state.settings.theme} ({current_theme()})"
        return "\n".join(f"{k}: {v}" for k, v in info.items())

    def copy_diagnostics(self) -> None:
        QGuiApplication.clipboard().setText(self.diagnostics_text())
        self.toast("Diagnostics copied. Paste them into your bug report.", "success",
                   timeout_ms=3000)

    def show_about(self) -> None:
        """FlipClock-style About: name, version, one line, then what it uses."""
        rows = [("Engines", "Tesseract, RapidOCR, TrOCR (optional)"),
                ("PDF", "PyMuPDF"), ("Interface", "Qt / PySide6"),
                ("Data", "Stays on this computer")]
        dlg = info_rows(self, "About", rows,
                        intro=f"Quarry {__version__}. Get the text out. Text and tables from "
                              "any image or PDF, on your own machine.",
                        footer_text="Licences for Tesseract, Qt, PyMuPDF (AGPL) and RapidOCR "
                                    "are listed in Settings → About.")
        dlg.exec()

    def shortcut_rows(self) -> list[tuple[str, str]]:
        sc = shortcut_text
        return [
            ("Command palette", sc("Ctrl+K")), ("Add files", sc(QKeySequence.StandardKey.Open)),
            ("Add folder", sc("Ctrl+Shift+O")),
            ("Paste image", sc(QKeySequence.StandardKey.Paste)),
            ("Start extraction", sc("Ctrl+Return")), ("Export", sc("Ctrl+E")),
            ("Import / Queue / Library / History", f"{sc('Ctrl+1')} … {sc('Ctrl+4')}"),
            ("Settings", sc(QKeySequence.StandardKey.Preferences)),
            ("Find", sc(QKeySequence.StandardKey.Find)),
            ("Show text boxes", sc("Ctrl+B")), ("Fit page", sc("Ctrl+0")),
            ("Zoom in / out", f"{sc(QKeySequence.StandardKey.ZoomIn)} / "
                              f"{sc(QKeySequence.StandardKey.ZoomOut)}"),
            ("Rotate view", sc("Ctrl+R")), ("Move queue item", "Alt+↑ / Alt+↓"),
            ("Pause queue", sc("Ctrl+P")), ("Toggle sidebar", sc("Ctrl+\\")),
            ("Toggle theme", sc("Ctrl+Shift+L")),
        ]

    def show_shortcuts(self) -> None:
        info_rows(self, "Keyboard shortcuts", self.shortcut_rows(), keys=True,
                  width=480).exec()

    # ================================================================== geometry
    def _restore_geometry(self) -> None:
        s = self.state.settings
        restored = False
        if s.window_geometry:
            with contextlib.suppress(Exception):
                restored = self.restoreGeometry(QByteArray(base64.b64decode(s.window_geometry)))
        if not restored:
            self.resize(1320, 840)
        if s.window_state:
            with contextlib.suppress(Exception):
                self.restoreState(QByteArray(base64.b64decode(s.window_state)))
        splits = self.state.ui("splitters") or {}
        for sp in self.findChildren(QSplitter):
            data = splits.get(sp.objectName()) if sp.objectName() else None
            if data:
                with contextlib.suppress(Exception):
                    sp.restoreState(QByteArray(base64.b64decode(data)))

    def save_geometry(self) -> None:
        s = self.state.settings
        s.window_geometry = base64.b64encode(bytes(self.saveGeometry().data())).decode("ascii")
        s.window_state = base64.b64encode(bytes(self.saveState().data())).decode("ascii")
        splits = {}
        for sp in self.findChildren(QSplitter):
            if sp.objectName():
                splits[sp.objectName()] = base64.b64encode(
                    bytes(sp.saveState().data())).decode("ascii")
        self.state.set_ui("splitters", splits)
        self.state.save_now()

    def closeEvent(self, e: QCloseEvent) -> None:  # noqa: N802
        if self.confirm_quit and self.queue.is_active() and self.isVisible() \
                and not confirm(self, "Quit Quarry", "Files are still being processed.",
                                "Quit anyway? Unfinished files will need to run again.",
                                action="Quit"):
            e.ignore()
            return
        self.save_geometry()
        self.queue.shutdown(3000)
        self.services.close()
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self._paste_filter)
        super().closeEvent(e)

