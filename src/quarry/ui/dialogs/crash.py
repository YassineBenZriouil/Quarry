"""Crash handling: log uncaught exceptions to a file and show a calm dialog.

The dialog is a FlipClock-style sheet: what happened, that files are safe, the
technical details folded away, and Show log / Copy report / Close in the footer.
"""

from __future__ import annotations

import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication, QPlainTextEdit

from quarry.core import platform
from quarry.core import settings as core_settings

log = logging.getLogger("quarry")
_showing = False


def log_dir() -> Path:
    d = core_settings.data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def setup_logging() -> Path:
    path = log_dir() / "quarry.log"
    if not any(isinstance(h, RotatingFileHandler) for h in log.handlers):
        h = RotatingFileHandler(path, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
        log.addHandler(h)
        log.setLevel(logging.INFO)
    return path


def show_crash_dialog(text: str, log_path: Path | None) -> None:
    global _showing
    if _showing or QApplication.instance() is None:
        return
    _showing = True
    try:
        from quarry.ui.dialogs.sheet import Sheet
        from quarry.ui.widgets.common import CopyButton, button, label

        dlg = Sheet(QApplication.activeWindow(), "Quarry hit a problem", width=520)
        dlg.body.addWidget(label("Something went wrong inside Quarry. Your files are safe.",
                                 "value", wrap=True))
        dlg.body.addWidget(label(
            "You can keep working. If it happens again, copy the report and include it "
            "when you ask for help." + (f"\n\nLog: {log_path}" if log_path else ""),
            "body", wrap=True, selectable=True))
        details = QPlainTextEdit(text)
        details.setProperty("role", "code")
        details.setReadOnly(True)
        details.setAccessibleName("Technical details")
        details.setMinimumHeight(160)
        details.hide()
        toggle = button("Show details", variant="ghost", size="sm", checkable=True)
        toggle.toggled.connect(lambda on: (details.setVisible(on), toggle.setText(
            "Hide details" if on else "Show details"), dlg.adjustSize()))
        dlg.body.addWidget(toggle)
        dlg.body.addWidget(details)
        if log_path is not None:
            dlg.footer.addWidget(button("Show log", variant="ghost",
                                        on_click=lambda: platform.open_in_file_manager(
                                            log_path)))
        dlg.footer.addStretch(1)
        dlg.footer.addWidget(CopyButton(lambda: text, "Copy report", size=None))
        dlg.add_primary("Close")
        dlg.exec()
    finally:
        _showing = False


def install_excepthook() -> None:
    log_path: Path | None
    try:
        log_path = setup_logging()
    except OSError:
        log_path = None

    def hook(etype: type[BaseException], value: BaseException,
             tb: TracebackType | None) -> None:
        if issubclass(etype, KeyboardInterrupt):
            sys.__excepthook__(etype, value, tb)
            return
        text = "".join(traceback.format_exception(etype, value, tb))
        log.error("Uncaught exception\n%s", text)
        sys.__stderr__.write(text) if sys.__stderr__ else None
        QTimer.singleShot(0, lambda: show_crash_dialog(text, log_path))

    sys.excepthook = hook
