"""Crash handling: log uncaught exceptions to a file and show a calm dialog."""

from __future__ import annotations

import logging
import sys
import traceback
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

from PySide6.QtCore import QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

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
        box = QMessageBox()
        box.setIcon(QMessageBox.Icon.Critical)
        box.setWindowTitle("Quarry hit a problem")
        box.setText("Something went wrong inside Quarry. Your files are safe.")
        box.setInformativeText(
            "You can keep working. If it happens again, copy the report and include it "
            "when you ask for help." + (f"\n\nLog: {log_path}" if log_path else ""))
        box.setDetailedText(text)
        copy = box.addButton("Copy report", QMessageBox.ButtonRole.ActionRole)
        show = box.addButton("Show log", QMessageBox.ButtonRole.ActionRole) if log_path else None
        box.addButton(QMessageBox.StandardButton.Close)
        box.exec()
        if box.clickedButton() is copy:
            QGuiApplication.clipboard().setText(text)
        elif show is not None and box.clickedButton() is show and log_path is not None:
            platform.open_in_file_manager(log_path)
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
