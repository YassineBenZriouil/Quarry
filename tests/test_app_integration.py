"""App-level glue: macOS FileOpen events, sandbox-safe filesystem probes, doctor."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest

from quarry.core import platform as plat


def test_probes_swallow_permission_errors(monkeypatch) -> None:
    def boom(self) -> bool:
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(Path, "is_file", boom)
    monkeypatch.setattr(Path, "is_dir", boom)
    assert plat._is_executable("/opt/homebrew/bin/tesseract") is False
    assert plat._is_dir("/opt/homebrew/share/tessdata") is False
    # find_tesseract must not crash; with every probe failing nothing is found.
    monkeypatch.setattr(plat.shutil, "which", lambda *_a, **_k: None, raising=False)
    plat.find_tesseract(use_settings=False)
    plat.tessdata_dir(None, override="/nope")


def test_doctor_does_not_list_pytesseract(capsys, quarry_home) -> None:
    from quarry import cli

    info = cli.doctor_info()
    assert "pytesseract" not in info["packages"] and "pymupdf" in info["packages"]
    cli.main(["doctor"])
    assert "pytesseract" not in capsys.readouterr().out


def test_file_open_events_are_buffered_then_delivered(qapp) -> None:
    pytest.importorskip("pytestqt")
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QFileOpenEvent

    from quarry.ui.file_open import install_file_open_filter

    f = install_file_open_filter(qapp)
    assert install_file_open_filter(qapp) is f  # idempotent
    QCoreApplication.sendEvent(qapp, QFileOpenEvent("/tmp/early.pdf"))
    assert f.pending == [Path("/tmp/early.pdf")]
    got: list[list[Path]] = []
    f.set_target(got.append)
    assert got == [[Path("/tmp/early.pdf")]] and f.pending == []
    QCoreApplication.sendEvent(qapp, QFileOpenEvent("/tmp/later é.png"))
    assert got[-1] == [Path("/tmp/later é.png")]
    qapp.removeEventFilter(f)
    f.setParent(None)


def test_file_open_reaches_the_main_window(qtbot, quarry_home) -> None:
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtGui import QFileOpenEvent

    from quarry.app import build_window
    from quarry.ui.file_open import install_file_open_filter
    from quarry.ui.services_fake import FakeServices

    app = QCoreApplication.instance()
    f = install_file_open_filter(app)
    w = build_window(FakeServices(delay=0.01))
    w.confirm_quit = False
    f.set_target(w.add_paths)
    QCoreApplication.sendEvent(app, QFileOpenEvent(str(Path.home() / "Scans" / "dock.pdf")))
    assert any(Path(p).name == "dock.pdf" for p in w.home.staged)
    app.removeEventFilter(f)
    f.setParent(None)
    w.queue.shutdown(1000)
    w.close()
