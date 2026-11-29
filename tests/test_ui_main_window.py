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


# --------------------------------------------------------------------------- ybz redesign


def test_template_problem_flags_bad_name_templates():
    from quarry.ui.views.inspector import template_problem

    assert template_problem("{name}") is None
    assert template_problem("") is None
    assert template_problem("{date}-{name}-{format}") is None
    assert "Unknown token" in template_problem("{nmae}")
    assert template_problem("a/b") is not None
    assert template_problem("{name") is not None


def test_invalid_template_marks_field_and_blocks_start(win, tmp_path):
    home = win.home
    good = tmp_path / "scan.png"
    good.write_bytes(b"x")
    home.stage([good])
    insp = home.inspector
    insp.template.setText("{nope}")
    assert insp.template.property("invalid") == "true"
    assert not insp.start.isEnabled()
    assert "Unknown token" in insp.name_preview.text()
    insp.template.setText("{name}")
    assert insp.template.property("invalid") == "false"
    assert insp.start.isEnabled()


def test_shake_respects_reduced_motion(win):
    from quarry.ui import motion

    edit = win.settings_view.tess_path
    win.navigate("settings")
    motion.set_reduced_motion(True)
    assert motion.shake(edit) is None
    motion.set_reduced_motion(False)
    if not motion.os_prefers_reduced_motion():
        anim = motion.shake(edit)
        assert anim is not None and anim.duration() == 250
        assert motion.shake(edit) is None  # no overlapping shakes


def test_segmented_and_on_off(qtbot):
    from quarry.ui.widgets.common import OnOff, Segmented

    seg = Segmented([("a", "A"), ("b", "B")], accessible="Mode")
    qtbot.addWidget(seg)
    got: list[str] = []
    seg.changed.connect(got.append)
    seg.buttons["b"].click()
    assert seg.value() == "b" and got == ["b"]
    seg.set_value("a")  # programmatic, silent
    assert got == ["b"] and seg.buttons["a"].isChecked()
    sw = OnOff("Reduce motion")
    qtbot.addWidget(sw)
    seen: list[bool] = []
    sw.toggled.connect(seen.append)
    assert not sw.isChecked()
    sw.setChecked(True)
    assert sw.isChecked() and seen == [True]


def test_copy_button_says_copied_then_resets(qtbot):
    from PySide6.QtGui import QGuiApplication

    from quarry.ui.widgets.common import CopyButton

    b = CopyButton(lambda: "hello", "Copy")
    qtbot.addWidget(b)
    b.click()
    assert QGuiApplication.clipboard().text() == "hello"
    assert b.text() == "Copied" and b.property("done") == "true"
    b._timer.setInterval(10)
    b._timer.start()
    qtbot.waitUntil(lambda: b.text() == "Copy", timeout=2000)


def test_sidebar_search_opens_palette_and_groups_collapse(win):
    sb = win.sidebar
    sb.search.textEdited.emit("inv")
    assert win.palette_.is_open() and win.palette_.edit.text() == "inv"
    win.palette_.close()
    extract = sb.groups[0]
    assert extract.body.isVisible()
    extract.toggle()
    assert not extract.body.isVisible()
    assert "Extract" in win.state.ui("sidebar_groups_collapsed")
    extract.toggle()


def test_shortcut_hints_match_platform(monkeypatch):
    from quarry.core import platform
    from quarry.ui import sidebar

    monkeypatch.setattr(platform, "IS_MAC", False)
    assert sidebar.kbd_hint() == "Ctrl K"
    monkeypatch.setattr(platform, "IS_MAC", True)
    assert sidebar.kbd_hint() == "⌘K"


def test_buttons_take_keyboard_focus_only(win):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QAbstractButton

    for view in ("home", "queue", "library", "history", "settings"):
        win.navigate(view)
    strong = [b for b in win.findChildren(QAbstractButton)
              if b.isVisibleTo(win) and b.focusPolicy() == Qt.FocusPolicy.StrongFocus]
    assert not strong, [b.text() or b.accessibleName() for b in strong]


def test_sheet_confirm_and_scrim(win, qtbot):
    from PySide6.QtCore import QTimer

    from quarry.ui.dialogs.sheet import confirm

    def answer():
        from PySide6.QtWidgets import QApplication

        dlg = QApplication.activeModalWidget()
        assert dlg is not None and dlg.objectName() == "Sheet"
        assert dlg._scrim is not None and dlg._scrim.isVisible()
        dlg.accept()

    QTimer.singleShot(50, answer)
    assert confirm(win, "Clear", "Really?", action="Clear")
