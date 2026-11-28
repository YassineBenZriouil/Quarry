"""GUI entry point (``quarry-gui``).

Creates the single QApplication (name/org "Quarry", window icon from
``assets/brand``), applies the theme from Settings (or the OS scheme), installs
the crash handler + log file, builds the MainWindow and runs the event loop.

``QUARRY_FAKE_SERVICES=1`` runs the UI against simulated services (demo mode).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _prepare_environment() -> None:
    # opencv-python ships its own Qt plugins and points this variable at them, which
    # makes PySide6 load incompatible platform plugins. Clear it before Qt starts.
    os.environ.pop("QT_QPA_PLATFORM_PLUGIN_PATH", None)


def _app_icon() -> object:
    from PySide6.QtGui import QIcon

    from quarry.ui.theme.icons import brand_dir

    ic = QIcon()
    root = brand_dir()
    for size in (16, 32, 64, 128, 256, 512, 1024):
        p = root / "png" / f"quarry-{size}.png"
        if p.is_file():
            ic.addFile(str(p))
    return ic


def create_app(argv: list[str] | None = None) -> object:
    """Return the existing QApplication or create one (HiDPI is on by default in Qt 6)."""
    _prepare_environment()
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        QCoreApplication.setOrganizationName("Quarry")
        QCoreApplication.setApplicationName("Quarry")
        from quarry import __version__

        QCoreApplication.setApplicationVersion(__version__)
        app = QApplication([sys.argv[0] if sys.argv else "quarry", *(argv or [])])
    app.setApplicationDisplayName("Quarry")
    app.setWindowIcon(_app_icon())  # type: ignore[arg-type]
    return app


def build_window(services: object | None = None, settings_path: Path | None = None) -> object:
    """Create AppState + MainWindow (used by ``main`` and by tests)."""
    from quarry.ui.app_state import AppState
    from quarry.ui.main_window import MainWindow
    from quarry.ui.services import Services, create_services

    svc: Services = services if isinstance(services, Services) else create_services()
    state = AppState(svc, settings_path)
    state.apply_theme()
    return MainWindow(state, svc)


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    app = create_app([a for a in args if a.startswith("-")])
    from quarry.ui.file_open import install_file_open_filter

    # Buffer macOS "open document" events until the window exists (Dock/Finder opens).
    opener = install_file_open_filter(app)  # type: ignore[arg-type]
    from quarry.ui.dialogs.crash import install_excepthook, log

    install_excepthook()
    log.info("Starting Quarry GUI")
    win = build_window()
    files = [Path(a) for a in args if not a.startswith("-") and Path(a).exists()]
    if files:
        win.add_paths(files)  # type: ignore[attr-defined]
    opener.set_target(win.add_paths)  # type: ignore[attr-defined]
    win.show()  # type: ignore[attr-defined]
    return int(app.exec())  # type: ignore[attr-defined]


if __name__ == "__main__":
    raise SystemExit(main())
