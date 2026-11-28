"""Queue updates from simulated progress, history, viewer overlay, library actions."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest

pytest.importorskip("pytestqt")


@pytest.fixture
def win(qtbot, quarry_home):
    from quarry.app import build_window
    from quarry.ui.services_fake import FakeServices

    w = build_window(FakeServices(delay=0.04, tesseract=True))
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


def _start(win, names: list[str]) -> None:
    win.home.stage([Path.home() / "Scans" / n for n in names])
    win.home.start()


def test_queue_runs_and_reports_progress(win, qtbot):
    seen: list[float] = []
    win.queue.itemChanged.connect(lambda iid: seen.append(win.queue.get(iid).fraction))
    _start(win, ["invoice-1.pdf", "scan-corrupt.png", "letter.tiff"])
    qtbot.waitUntil(lambda: len(win.queue.items) == 3, timeout=5000)
    assert win.current == "queue"
    qtbot.waitUntil(lambda: not win.queue.is_active(), timeout=15000)
    statuses = {it.name: it.status for it in win.queue.items}
    assert statuses == {"invoice-1.pdf": "done", "scan-corrupt.png": "failed",
                        "letter.tiff": "done"}
    assert any(0 < f < 1 for f in seen), "intermediate progress was delivered"
    assert win.queue.overall_fraction() == pytest.approx(1.0)
    failed = next(i for i in win.queue.items if i.status == "failed")
    row = win.queue_view.rows[failed.id]
    assert row.error.isVisibleTo(win) and "damaged" in row.error_text.text()
    assert row.btn_retry.isVisibleTo(win)
    qtbot.waitUntil(lambda: len(win.history.records) == 1, timeout=3000)
    rec = win.history.records[0]
    assert (rec.ok, rec.failed) == (2, 1)


def test_queue_pause_resume_and_cancel(win, qtbot):
    win.queue.pause()
    _start(win, ["a.png", "b.png"])
    qtbot.waitUntil(lambda: len(win.queue.items) == 2, timeout=5000)
    qtbot.wait(200)
    assert all(i.status == "queued" for i in win.queue.items)
    win.queue.resume()
    qtbot.waitUntil(lambda: any(i.status == "running" for i in win.queue.items), timeout=3000)
    first = next(i for i in win.queue.items if i.status == "running")
    win.queue.cancel(first.id)
    qtbot.waitUntil(lambda: first.status == "cancelled", timeout=5000)
    qtbot.waitUntil(lambda: not win.queue.is_active(), timeout=10000)
    assert [i.status for i in win.queue.items].count("done") == 1


def test_queue_reorder(win, qtbot):
    win.queue.pause()
    _start(win, ["a.png", "b.png", "c.png"])
    qtbot.waitUntil(lambda: len(win.queue.items) == 3, timeout=5000)
    last = win.queue.items[-1]
    win.queue.move(last.id, 0)
    assert win.queue.items[0] is last
    assert win.queue_view.list.count() == 3
    from quarry.ui.views.queue import ROLE_ID

    assert win.queue_view.list.item(0).data(ROLE_ID) == last.id


def test_viewer_overlay_and_linking(win, qtbot):
    entry = next(e for e in win.services.library_list() if "invoice-0412" in e.source_path)
    win.open_library_doc(entry.doc_id)
    assert win.current == "viewer"
    v = win.viewer
    qtbot.waitUntil(lambda: v.canvas.boxes and v.canvas._pix is not None, timeout=5000)
    assert all(b.isVisible() for b in v.canvas.boxes)
    v.set_overlay(False)
    assert not any(b.isVisible() for b in v.canvas.boxes)
    assert not win.act_overlay.isChecked()
    v.set_overlay(True)
    assert all(b.isVisible() for b in v.canvas.boxes)
    # hover a box -> text highlighted; click text -> box selected
    v._word_hovered(2)
    sels = v.text.extraSelections()
    a, b = v.spans[2]
    assert sels and sels[0].cursor.selectedText() == v.canvas.words()[2].text
    cur = v.text.textCursor()
    cur.setPosition(a + 1)
    v.text.setTextCursor(cur)
    assert v.canvas.box_for(2).selected_
    # tables and data tabs
    assert "Tables (1)" in v.tabs.tabText(1)
    assert v.data.tree.topLevelItemCount() > 0


def test_page_text_spans_match_words():
    from quarry.ui.services_fake import fake_result
    from quarry.ui.views.viewer import page_text_with_spans

    page = fake_result(Path("report.pdf")).document.pages[0]
    text, spans = page_text_with_spans(page)
    words = [w for b in page.blocks for w in b.words]
    assert len(spans) == len(words)
    assert all(text[a:b] == w.text for (a, b), w in zip(spans, words, strict=True))


def test_library_search_delete_undo(win, qtbot):
    win.navigate("library")
    lib = win.library
    n = lib.model.rowCount()
    assert n >= 5
    lib.search.setText("basalt")
    lib.reload()
    assert lib.model.rowCount() >= 1
    assert "<b>" in (lib.model.entries[0].snippet or "")
    lib.search.setText("")
    lib.reload()
    lib.list.selectAll()
    lib.delete_selected()
    assert lib.model.rowCount() == 0
    toast = win.toasts.toasts[-1]
    toast.action_button.click()
    assert lib.model.rowCount() == n


def test_library_favorite_and_filters(win):
    win.navigate("library")
    lib = win.library
    lib.favs.setChecked(True)
    favs = lib.model.rowCount()
    assert favs >= 1
    lib.favs.setChecked(False)
    lib.list.setCurrentIndex(lib.model.index(0, 0))
    e = lib.selected()[0]
    lib.toggle_favorite()
    assert any(x.doc_id == e.doc_id and x.favorite != e.favorite
               for x in win.services.library_list())
    lib.entity.setCurrentIndex(lib.entity.findData("iban"))
    assert all("iban" in (x.entity_kinds or ()) for x in lib.model.entries)


def test_export_dialog_targets(win, tmp_path):
    from quarry.ui.dialogs.export_dialog import ExportDialog
    from quarry.ui.services_fake import fake_result

    results = [fake_result(Path("a.png")), fake_result(Path("b.png"))]
    dlg = ExportDialog(win, results)
    dlg.dest.setText(str(tmp_path))
    for c in dlg.cards:
        c.check.setChecked(c.info.id in ("txt", "classic"))
    targets = dlg.targets()
    assert {t.format.value for t in targets} == {"txt"}
    classic = [t for t in targets if t.options.get("preset") == "classic"]
    assert classic and classic[0].path.name == "extracted_text.txt"
    paths = win.services.export(results, classic[0])
    text = paths[0].read_text(encoding="utf-8")
    assert text.startswith("--- a.png ---\n")
    dlg.reject()


def test_rerun_from_history(win, qtbot):
    _start(win, ["invoice-9.pdf"])
    qtbot.waitUntil(lambda: len(win.history.records) == 1, timeout=10000)
    win.navigate("history")
    win.history_view.reload()
    win.history_view.rerun_selected()
    qtbot.waitUntil(lambda: len(win.history.records) == 2, timeout=10000)
