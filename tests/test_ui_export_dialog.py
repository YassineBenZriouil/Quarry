"""Export dialog: per-format option controls, persistence, field template entry."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import csv
import json
from pathlib import Path

import pytest

pytest.importorskip("pytestqt")


@pytest.fixture
def win(qtbot, quarry_home):
    from PySide6.QtCore import QCoreApplication, QEvent

    from quarry.app import build_window
    from quarry.ui.services_fake import FakeServices

    w = build_window(FakeServices(delay=0.01, tesseract=True))
    w.confirm_quit = False
    w.show()
    yield w
    w.queue.shutdown(1000)
    w.close()
    w.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)


def _results():
    from quarry.ui.services_fake import fake_result

    return [fake_result(Path("invoice-1.png")), fake_result(Path("invoice-2.png"))]


def _select(dlg, ids: set[str]) -> None:
    for c in dlg.cards:
        c.check.setChecked(c.info.id in ids)


def test_option_controls_types_and_targets(win, tmp_path):
    from PySide6.QtWidgets import QCheckBox, QComboBox, QLineEdit, QSpinBox

    from quarry.core.export import format_info
    from quarry.ui.dialogs.export_dialog import ExportDialog

    dlg = ExportDialog(win, _results())
    dlg.dest.setText(str(tmp_path))
    _select(dlg, {"csv", "json"})
    # Every format with OptionSpecs gets a group; only selected ones are visible.
    assert set(dlg.option_groups) >= {"txt", "md", "json", "csv", "xlsx", "docx"}
    assert dlg.option_groups["csv"].isVisibleTo(dlg)
    assert not dlg.option_groups["md"].isVisibleTo(dlg)
    _select(dlg, {"searchable-pdf"})
    assert not dlg.options_area.isVisibleTo(dlg)
    _select(dlg, {"csv", "json", "txt"})

    csv_g, json_g, txt_g = (dlg.option_groups[k] for k in ("csv", "json", "txt"))
    for g in (csv_g, json_g, txt_g):
        spec = {o.key: o for o in format_info(g.info.format).options}
        for key, (_f, w) in g.controls.items():
            expected = {"bool": QCheckBox, "choice": QComboBox, "int": QSpinBox,
                        "str": QLineEdit}[spec[key].type]
            assert isinstance(w, expected)

    content = csv_g.control("content")
    content.setCurrentIndex(content.findData("text"))
    csv_g.control("bom").setChecked(True)
    json_g.control("indent").setValue(0)
    json_g.control("include_words").setChecked(False)

    targets = {t.format.value: t for t in dlg.targets()}
    assert targets["csv"].options["content"] == "text" and targets["csv"].options["bom"] is True
    assert targets["json"].options["indent"] == 0
    assert targets["json"].options["include_words"] is False
    assert targets["txt"].options["preset"] == "plain"

    # Options reach the real exporter.
    from quarry.core.export import write_many

    paths = write_many(_results()[:1], targets["json"])
    text = paths[0].read_text(encoding="utf-8")
    assert text[-1] == "\n" and text.count("\n") == 1  # indent 0 -> compact
    assert all(not ln["words"] for p in json.loads(text)["document"]["pages"]
               for b in p["blocks"] for ln in b["lines"])
    dlg.accept()

    saved = win.state.ui("export_options")
    assert saved["csv"]["content"] == "text" and saved["json"]["indent"] == 0
    # Reopening restores the last-used values per format.
    dlg2 = ExportDialog(win, _results())
    assert dlg2.option_groups["csv"].control("content").currentData() == "text"
    assert dlg2.option_groups["csv"].control("bom").isChecked()
    assert dlg2.option_groups["json"].control("indent").value() == 0
    assert dlg2.option_groups["md"].control("layout").isChecked()  # untouched default
    dlg2.reject()


def test_classic_fixed_options_still_win(win, tmp_path):
    from quarry.ui.dialogs.export_dialog import ExportDialog

    dlg = ExportDialog(win, _results())
    dlg.dest.setText(str(tmp_path))
    _select(dlg, {"classic"})
    (t,) = dlg.targets()
    assert t.options["preset"] == "classic" and t.path.name == "extracted_text.txt"
    dlg.reject()


def test_apply_field_template(win, qtbot, tmp_path):
    from quarry.ui.dialogs.export_dialog import ExportDialog

    tpl = tmp_path / "t.json"
    tpl.write_text(json.dumps({"name": "Invoices", "fields": [
        {"name": "Supplier", "regex": r"(Stoneworks\w*)"},
        {"name": "Missing", "regex": r"NOPE(\d+)", "required": True},
    ]}), encoding="utf-8")  # fmt: skip
    dlg = ExportDialog(win, _results())
    got: list[Path] = []
    dlg.apply_template(tpl, tmp_path / "fields", on_done=got.append)
    qtbot.waitUntil(lambda: bool(got), timeout=5000)
    assert got[0] == tmp_path / "fields.csv"
    with open(got[0], encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert [r["name"] for r in rows] == ["invoice-1.png", "invoice-2.png"]
    assert rows[0]["Supplier"].startswith("Stoneworks") and rows[0]["_missing"] == "Missing"

    bad = tmp_path / "bad.json"
    bad.write_text("{}", encoding="utf-8")
    dlg.apply_template(bad, tmp_path / "x.xlsx")
    qtbot.waitUntil(lambda: "failed" in dlg.error.text(), timeout=5000)
    assert dlg.template_btn.isEnabled()
    dlg.reject()


def test_viewer_rerun_uses_the_original_settings(win, qtbot):
    home = win.home
    insp = home.inspector
    insp.engine.setCurrentIndex(max(0, insp.engine.findData("rapidocr")))
    home.stage([Path.home() / "Scans" / "invoice-3.pdf"])
    home.start()
    qtbot.waitUntil(lambda: len(win.queue.items) == 1 and win.queue.items[0].result is not None,
                    timeout=10000)
    first = win.queue.items[0]
    assert first.spec.engine == "rapidocr"
    win.open_result(first.result, "queue")
    # The Import panel changed since; "same settings" must still use rapidocr.
    insp.engine.setCurrentIndex(max(0, insp.engine.findData("tesseract")))
    assert win.viewer.source_spec().engine == "rapidocr"
    win.viewer.rerun(edit=False)
    qtbot.waitUntil(lambda: len(win.queue.items) == 2, timeout=5000)
    assert win.queue.items[1].spec.engine == "rapidocr"
    # "Change settings first" loads them into the Import panel.
    win.viewer.rerun(edit=True)
    assert win.current == "home" and insp.engine.currentData() == "rapidocr"
    qtbot.waitUntil(lambda: not win.queue.is_active(), timeout=10000)


def test_settings_model_downloads_uses_core_key(win):
    from quarry.core import settings as core_settings
    from quarry.core.engines import trocr

    sv = win.settings_view
    sv.downloads.setChecked(True)
    assert win.state.settings.extra[trocr.DOWNLOAD_SETTING] is True
    assert "allow_model_downloads" not in (win.state.settings.extra.get("ui") or {})
    win.state.save_now()
    assert core_settings.load().extra.get(trocr.DOWNLOAD_SETTING) is True
    assert trocr.downloads_allowed()
    sv.downloads.setChecked(False)
    assert win.state.settings.extra[trocr.DOWNLOAD_SETTING] is False


def test_settings_tessdata_folder(win, tmp_path):
    from quarry.core import settings as core_settings

    sv = win.settings_view
    empty = tmp_path / "empty"
    empty.mkdir()
    sv.tessdata.setText(str(empty))
    sv.apply_tessdata()
    assert win.state.settings.tessdata_dir is None and "No *.traineddata" in \
        sv.tessdata_status.text()
    good = tmp_path / "tessdata"
    good.mkdir()
    (good / "eng.traineddata").write_bytes(b"x")
    sv.tessdata.setText(str(good))
    sv.apply_tessdata()
    assert win.state.settings.tessdata_dir == str(good)
    assert core_settings.load().tessdata_dir == str(good)  # saved for the engine
    sv.tessdata.setText("")
    sv.apply_tessdata()
    assert win.state.settings.tessdata_dir is None
