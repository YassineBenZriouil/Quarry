"""The UI's core adapter against the real core (no Tesseract needed)."""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path

import pytest

from quarry.core.pipeline_types import ExportTarget


@pytest.fixture
def real(quarry_home):
    from quarry.ui.services import RealServices

    svc = RealServices()
    yield svc
    svc.close()


def test_real_export_formats_include_classic(real):
    ids = [f.id for f in real.export_formats()]
    assert "txt" in ids and "classic" in ids and "searchable-pdf" in ids


def test_real_library_roundtrip(real, qapp):
    from quarry.ui.services_fake import fake_result

    r = fake_result(Path("invoice-77.pdf"))
    doc_id = real.library_add(r)
    entries = real.library_list()
    assert [e.doc_id for e in entries] == [doc_id]
    hits = real.library_search("Stoneworks")
    assert hits and hits[0].doc_id == doc_id
    assert "<b>" in (hits[0].snippet or "")
    real.library_set_tags(doc_id, ["invoices", "2026"])
    real.library_set_favorite(doc_id, True)
    e = real.library_list()[0]
    assert set(e.user_tags) == {"invoices", "2026"} and e.favorite
    assert real.library_get(doc_id) is not None
    assert real.library_delete(doc_id)
    assert real.library_list() == []


def test_real_classic_export(real, tmp_path):
    from quarry.ui.services import classic_format
    from quarry.ui.services_fake import fake_result

    f = classic_format()
    results = [fake_result(Path("one.png")), fake_result(Path("two.png"))]
    out = real.export(results, ExportTarget(f.format, tmp_path / "extracted_text.txt",
                                            dict(f.options)))
    text = out[0].read_text(encoding="utf-8")
    assert "--- one.png ---" in text and "--- two.png ---" in text


def test_real_discover_and_render(real, tmp_path, clean_text_image, qapp):
    found = real.discover([clean_text_image.parent])
    assert clean_text_image in found
    img = real.render_page(clean_text_image, 0, 200)
    assert not img.isNull() and max(img.width(), img.height()) <= 200
    from quarry.core.pipeline_types import EnhanceOptions

    out = real.enhance_preview(img, EnhanceOptions())
    assert not out.isNull()


def test_create_services_env(monkeypatch):
    from quarry.ui.services import RealServices, create_services
    from quarry.ui.services_fake import FakeServices

    monkeypatch.setenv("QUARRY_FAKE_SERVICES", "1")
    assert isinstance(create_services(), FakeServices)
    monkeypatch.setenv("QUARRY_FAKE_SERVICES", "0")
    assert isinstance(create_services(), RealServices)
