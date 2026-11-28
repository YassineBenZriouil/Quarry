"""Main window construction, navigation, drop handling, settings persistence (offscreen)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest

pytest.importorskip("pytestqt")

from PySide6.QtCore import QMimeData, QUrl  # noqa: E402

from quarry.core import settings as core_settings  # noqa: E402


@pytest.fixture
def win(qtbot, quarry_home):
    from quarry.app import build_window
    from quarry.ui.services_fake import FakeServices

    w = build_window(FakeServices(delay=0.02, tesseract=True))
    w.confirm_quit = False
    w.resize(1200, 800)
    w.show()
    yield w
    _dispose(w)


def _dispose(w) -> None:
    from PySide6.QtCore import QCoreApplication, QEvent

    w.queue.shutdown(1000)
    w.close()
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def test_window_builds_with_all_views(win):
    assert set(win.views) == {"home", "queue", "library", "history", "settings", "viewer"}
    assert win.stack.currentWidget() is win.home
    assert win.sidebar.buttons["home"].isChecked()
    assert win.menuBar().actions(), "native menus exist"
    assert "Tesseract" in win.status_tess.text()


@pytest.mark.parametrize("key", ["queue", "library", "history", "settings", "home"])
def test_navigation(win, key):
    win.navigate(key)
    assert win.current == key
    assert win.stack.currentWidget() is win.views[key]
    assert win.sidebar.buttons[key].isChecked()


def test_icon_only_buttons_have_accessible_names(win):
    from PySide6.QtWidgets import QAbstractButton

    for view in ("home", "queue", "library", "history", "settings"):
        win.navigate(view)
    missing = [b for b in win.findChildren(QAbstractButton)
               if b.isVisibleTo(win) and not b.text() and not b.accessibleName()]
    assert not missing, [b.toolTip() for b in missing]


def _mime_for(paths: list[Path]) -> QMimeData:
    m = QMimeData()
    m.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return m


def test_drop_stages_supported_files_and_folders(win, tmp_path):
    good = tmp_path / "scan.png"
    good.write_bytes(b"x")
    bad = tmp_path / "notes.docx"
    bad.write_bytes(b"x")
    folder = tmp_path / "batch"
    folder.mkdir()
    zone = win.home.drop
    assert zone._accepts(_mime_for([good, bad, folder])) == 2
    assert zone.handle_mime(_mime_for([good, bad, folder]))
    assert win.home.staged == [good, folder]
    assert win.home.inspector.start.isEnabled()
    assert "2" in win.home.inspector.start.text()


def test_dropzone_active_state(win):
    zone = win.home.drop
    zone.set_active(True, 3)
    assert zone.property("active") == "true"
    assert "3" in zone.title.text()
    zone.set_active(False)
    assert zone.property("active") == "false"


def test_drop_rejects_unsupported(win, tmp_path):
    bad = tmp_path / "notes.docx"
    bad.write_bytes(b"x")
    assert not win.home.drop.handle_mime(_mime_for([bad]))
    assert win.home.staged == []


def test_paste_image_from_clipboard(win, qtbot):
    from PySide6.QtGui import QGuiApplication, QImage

    img = QImage(40, 30, QImage.Format.Format_RGB32)
    img.fill(0xFFFFFF)
    QGuiApplication.clipboard().setImage(img)
    assert win.paste_from_clipboard()
    assert len(win.home.staged) == 1
    assert win.home.staged[0].suffix == ".png"
    assert win.home.staged[0].is_file()


def test_settings_persist(win, qtbot):
    win.state.set_ui("ui_scale", 1.25)
    win.state.set_ui("parallel_jobs", 2)
    win.state.set("languages", ["eng", "deu"])
    win.sidebar.set_collapsed(True, animate=False)
    win.save_geometry()
    loaded = core_settings.load()
    assert loaded.extra["ui"]["ui_scale"] == 1.25
    assert loaded.extra["ui"]["parallel_jobs"] == 2
    assert loaded.extra["ui"]["sidebar_collapsed"] is True
    assert loaded.languages == ["eng", "deu"]
    assert loaded.window_geometry
    assert "HomeSplitter" in loaded.extra["ui"]["splitters"]


def test_theme_toggle_persists(win):
    from quarry.ui.theme import current_theme

    win.state.apply_theme("dark")
    assert current_theme() == "dark"
    win.toggle_theme()
    assert current_theme() == "light"
    win.state.save_now()
    assert core_settings.load().theme == "light"


def test_settings_view_tesseract_validation(win, tmp_path):
    win.navigate("settings")
    sv = win.settings_view
    sv.tess_path.setText(str(tmp_path / "nope" / "tesseract"))
    sv.validate_tesseract()
    assert sv.tess_path.property("invalid") == "true"
    fake = tmp_path / "tesseract"
    fake.write_text("#!", encoding="utf-8")
    sv.tess_path.setText(str(fake))
    sv.validate_tesseract()
    assert sv.tess_path.property("invalid") == "false"
    assert win.state.settings.tesseract_cmd == str(fake)


def test_command_palette_finds_actions_and_documents(win, qtbot):
    win.open_palette()
    assert win.palette_.is_open()
    win.palette_.edit.setText("invoice")
    win.palette_._refresh()
    texts = [win.palette_.list.item(i).text() for i in range(win.palette_.list.count())]
    assert any("invoice" in t.lower() for t in texts)
    win.palette_.edit.setText("library")
    win.palette_._refresh()
    texts = [win.palette_.list.item(i).text() for i in range(win.palette_.list.count())]
    assert any(t.startswith("Go to Library") for t in texts)
    win.palette_.close()
    assert not win.palette_.is_open()


def test_onboarding_when_tesseract_missing(qtbot, quarry_home):
    from quarry.app import build_window
    from quarry.ui.services_fake import FakeServices

    w = build_window(FakeServices(delay=0.01, tesseract=False))
    w.confirm_quit = False
    w.show()
    assert w.home.onboarding.isVisible()
    assert "missing" in w.status_tess.text().lower()
    w.home.onboarding._use_neural()
    assert w.state.settings.engine == "rapidocr"
    assert not w.home.onboarding.isVisible()
    _dispose(w)
