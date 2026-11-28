"""Tests for quarry.core.library (SQLite + FTS5 store)."""

from __future__ import annotations

import sqlite3
import threading
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest

from quarry.core.library import (
    Library,
    LibraryWarning,
    SortOrder,
    make_thumbnail,
    schema,
)
from quarry.core.models import (
    BBox,
    Block,
    Document,
    DocumentKind,
    Entity,
    EntityKind,
    ExtractionResult,
    Line,
    Page,
    Table,
    TableCell,
    Word,
)


def make_result(
    name: str = "invoice.pdf",
    pages: list[str] | None = None,
    sha: str = "",
    kind: DocumentKind = DocumentKind.PDF,
    entities: list[Entity] | None = None,
    created_at: datetime | None = None,
) -> ExtractionResult:
    pages = pages if pages is not None else ["Invoice total 42.00 EUR", "Thank you, café crème"]
    page_objs = []
    for i, text in enumerate(pages):
        words = [Word(w, BBox(10 * j, 0, 10 * j + 9, 10), 0.9) for j, w in enumerate(text.split())]
        line = Line.from_words(words)
        page_objs.append(
            Page(index=i, width=100, height=200, blocks=[Block.from_lines([line])], engine="fake")
        )
    page_objs[0].tables = (
        [Table(1, 1, [TableCell(0, 0, "x", BBox(0, 0, 1, 1))], BBox(0, 0, 1, 1), 0.5, "lines")]
        if page_objs
        else []
    )
    doc = Document(
        source_path=str(Path("in") / name),
        kind=kind,
        pages=page_objs,
        sha256=sha,
        metadata={"k": "v"},
    )
    if created_at:
        doc.created_at = created_at
    return ExtractionResult(
        document=doc,
        entities=entities
        if entities is not None
        else [Entity(EntityKind.AMOUNT, "42.00 EUR", "42.00 EUR", page=0)],
        warnings=["w1"],
        elapsed_ms=12.5,
    )


@pytest.fixture
def lib(tmp_path: Path):
    with Library(tmp_path / "lib.sqlite3") as library:
        yield library


def test_default_path_uses_settings(quarry_home: Path) -> None:
    with Library() as lib:
        assert lib.db_path.is_relative_to(quarry_home)
        assert lib.db_path.exists()


def test_schema_and_pragmas(lib: Library) -> None:
    con = lib._con
    assert con.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert con.execute("PRAGMA user_version").fetchone()[0] == schema.SCHEMA_VERSION
    assert schema.current_version(con) == schema.SCHEMA_VERSION
    assert lib.fts_enabled is schema.fts5_available()


def test_add_get_roundtrip(lib: Library) -> None:
    res = make_result(sha="abc")
    doc_id = lib.add(res, thumbnails={0: b"png0"})
    got = lib.get(doc_id)
    assert got is not None
    assert got.document.id == doc_id
    assert got.to_dict() == res.to_dict()
    assert lib.get_thumbnail(doc_id, 0) == b"png0"
    assert lib.get_thumbnail(doc_id, 1) is None
    assert lib.get("nope") is None
    assert [e.value for e in lib.get_entities(doc_id)] == ["42.00 EUR"]
    s = lib.summary(doc_id)
    assert s is not None and s.page_count == 2 and s.title == "invoice.pdf"
    assert s.entity_count == 1 and s.engine == "fake"


def test_reopen_persists(tmp_path: Path) -> None:
    db = tmp_path / "lib.sqlite3"
    with Library(db) as a:
        doc_id = a.add(make_result())
    with Library(db) as b:
        assert b.get(doc_id) is not None
        assert b.stats().documents == 1


def test_dedupe_by_sha_keeps_user_metadata(lib: Library) -> None:
    first = lib.add(make_result(sha="same", pages=["old text"]), thumbnails=[b"thumb"])
    lib.update(first, tags=["keep"], favorite=True, notes="n", title="My title")
    second = lib.add(make_result(sha="same", pages=["new text"]))
    assert second == first
    assert lib.stats().documents == 1
    s = lib.summary(first)
    assert s and s.tags == ["keep"] and s.favorite and s.notes == "n" and s.title == "My title"
    assert lib.get(first).document.pages[0].text == "new text"  # type: ignore[union-attr]
    assert lib.get_thumbnail(first, 0) == b"thumb"
    assert not lib.search("old")
    assert lib.search("new")
    third = lib.add(make_result(sha="same"), dedupe=False)
    assert third != first and lib.stats().documents == 2
    assert len(lib.find_by_sha256("same")) == 2


def test_search_ranking_snippets_and_pages(lib: Library) -> None:
    a = lib.add(make_result("a.pdf", ["nothing here", "invoice invoice invoice total"]))
    b = lib.add(make_result("b.pdf", ["one invoice mention among many other words here"]))
    hits = lib.search("invoice")
    assert [h.doc_id for h in hits][:2] == [a, b]
    assert hits[0].page == 1
    assert "[invoice]" in hits[0].snippet
    assert hits[0].rank <= hits[1].rank
    assert lib.search("invoice", highlight=("<b>", "</b>"))[0].snippet.count("<b>") >= 1
    assert len(lib.search("invoice", limit=1)) == 1
    assert lib.search("invoice", limit=1, offset=1)[0].doc_id == b


def test_search_diacritics_prefix_and_bad_syntax(lib: Library) -> None:
    doc_id = lib.add(make_result(pages=["Contact hello@example.com café", "page two"]))
    assert lib.search("cafe")[0].doc_id == doc_id  # diacritics folded
    assert lib.search("CAFÉ")
    assert lib.search("hel*")
    assert lib.search("hello@example.com")[0].page == 0  # invalid FTS syntax -> quoted terms
    lib.search('"unbalanced')  # must not raise
    assert lib.search("   ") == []
    assert lib.search("zzzz") == []


def test_search_title_and_tags(lib: Library) -> None:
    doc_id = lib.add(make_result(pages=["plain body"]), tags=["receipts", "2024"])
    assert lib.search("receipts")[0].doc_id == doc_id
    lib.rename(doc_id, "Quarterly Report")
    assert lib.search("quarterly")[0].doc_id == doc_id
    lib.tag(doc_id, ["other"])
    assert lib.search("receipts") == []
    assert lib.search("other")


def test_search_filters(lib: Library) -> None:
    old = datetime(2020, 1, 15, 12, tzinfo=UTC)
    a = lib.add(make_result("a.png", ["alpha word"], kind=DocumentKind.IMAGE, created_at=old))
    b = lib.add(
        make_result(
            "b.pdf",
            ["alpha word"],
            entities=[Entity(EntityKind.EMAIL, "x@y.z")],
        ),
        tags=["work"],
    )
    ids = lambda hits: {h.doc_id for h in hits}  # noqa: E731
    assert ids(lib.search("alpha")) == {a, b}
    assert ids(lib.search("alpha", kind="image")) == {a}
    assert ids(lib.search("alpha", tag="work")) == {b}
    assert ids(lib.search("alpha", tag="WORK")) == {b}  # tag match is case-insensitive
    assert ids(lib.search("alpha", entity_kind="email")) == {b}
    assert ids(lib.search("alpha", date_to=date(2020, 1, 15))) == {a}
    assert ids(lib.search("alpha", date_from="2021-01-01")) == {b}
    assert ids(lib.search("alpha", date_from=old - timedelta(days=1), date_to=old)) == {a}
    lib.set_favorite(a)
    assert ids(lib.search("alpha", favorite=True)) == {a}
    lib.update(b, collection="Taxes")
    assert ids(lib.search("alpha", collection="Taxes")) == {b}


def test_like_fallback_without_fts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(schema, "fts5_available", lambda: False)
    with Library(tmp_path / "nofts.sqlite3") as lib:
        assert lib.fts_enabled is False
        a = lib.add(make_result("a.pdf", ["the invoice total", "x"]))
        lib.add(make_result("b.pdf", ["invoice invoice invoice"]))
        hits = lib.search("invoice")
        assert len(hits) == 2
        assert hits[0].doc_id != a  # more occurrences ranks first
        assert "[invoice]" in hits[1].snippet
        assert lib.search("invoice total")[0].doc_id == a
        assert lib.search("50%") == []
        assert {h.doc_id for h in lib.search("invoice", kind="pdf")} == {h.doc_id for h in hits}


def test_fts_backfilled_when_it_becomes_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    if not schema.fts5_available():
        pytest.skip("FTS5 not compiled into this SQLite")
    db = tmp_path / "l.sqlite3"
    monkeypatch.setattr(schema, "fts5_available", lambda: False)
    with Library(db) as lib:
        doc_id = lib.add(make_result(pages=["backfill me"]))
    monkeypatch.undo()
    with Library(db) as lib:
        assert lib.fts_enabled
        assert lib.search("backfill")[0].doc_id == doc_id


def test_list_sort_and_filters(lib: Library) -> None:
    t0 = datetime(2024, 1, 1, tzinfo=UTC)
    ids = []
    for i, name in enumerate(["b.pdf", "a.pdf", "c.pdf"]):
        ids.append(lib.add(make_result(name, ["x"] * (i + 1), created_at=t0 + timedelta(i))))
    assert [s.doc_id for s in lib.list_documents()] == ids[::-1]
    assert [s.doc_id for s in lib.history()] == ids[::-1]
    assert [s.title for s in lib.list_documents(SortOrder.TITLE_ASC)] == ["a.pdf", "b.pdf", "c.pdf"]
    assert [s.doc_id for s in lib.list_documents("created_asc")] == ids
    assert lib.list_documents(SortOrder.PAGES_DESC)[0].doc_id == ids[2]
    lib.set_favorite(ids[0])
    assert lib.list_documents(SortOrder.FAVORITES_FIRST)[0].doc_id == ids[0]
    assert len(lib.list_documents(limit=2)) == 2
    assert lib.list_documents(limit=2, offset=2)[0].doc_id == ids[0]
    assert lib.count_documents() == 3
    assert lib.count_documents(favorite=True) == 1


def test_update_metadata_and_tags(lib: Library) -> None:
    doc_id = lib.add(make_result(), tags=[" a ", "b", "A", ""])
    assert lib.tags_of(doc_id) == ["a", "b"]
    assert lib.add_tags(doc_id, ["c", "B"]) == ["a", "b", "c"]
    assert lib.remove_tags(doc_id, ["A"]) == ["b", "c"]
    assert dict(lib.all_tags()) == {"b": 1, "c": 1}
    assert lib.update(doc_id, notes="hello", favorite=True, collection="Box")
    s = lib.summary(doc_id)
    assert s and s.notes == "hello" and s.favorite and s.collection == "Box"
    assert s.updated_at and s.updated_at >= s.created_at
    assert lib.collections() == [("Box", 1)]
    assert lib.update(doc_id, clear_collection=True)
    assert lib.summary(doc_id).collection is None  # type: ignore[union-attr]
    assert lib.update("missing", notes="x") is False
    with pytest.raises(KeyError):
        lib.tag("missing", ["x"])
    assert lib.set_thumbnail(doc_id, 1, b"t1") and lib.get_thumbnail(doc_id, 1) == b"t1"


def test_delete_cascades(lib: Library) -> None:
    doc_id = lib.add(make_result(), tags=["t"], thumbnails=[b"a", b"b"])
    assert lib.delete(doc_id) is True
    assert lib.delete(doc_id) is False
    con = lib._con
    for table in ("pages", "entities", "tags"):
        assert con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    assert lib.search("invoice") == []


def test_stats(lib: Library) -> None:
    lib.add(make_result("a.pdf"), tags=["x"])
    lib.add(make_result("b.png", kind=DocumentKind.IMAGE, pages=["one"]))
    st = lib.stats()
    assert st.documents == 2 and st.pages == 3 and st.entities == 2 and st.tags == 1
    assert st.by_kind == {"pdf": 1, "image": 1}
    assert st.db_size_bytes > 0 and st.schema_version == schema.SCHEMA_VERSION


def test_jobs_history_and_rerun(lib: Library) -> None:
    spec = {"job_id": "j1", "inputs": ["in"], "engine": "tesseract", "recursive": True}
    lib.record_job(spec, "running", started_at=datetime.now(UTC))
    doc_id = lib.add(make_result(), job_id="j1")
    assert lib.update_job(
        "j1",
        status="done",
        finished_at=datetime.now(UTC),
        elapsed_ms=5.0,
        n_files=2,
        n_done=1,
        n_failed=1,
        n_pages=2,
        doc_ids=[doc_id],
        failures=[{"file": "bad.png", "error": "boom"}],
    )
    job = lib.get_job("j1")
    assert job and job.status == "done" and job.doc_ids == [doc_id] and job.n_failed == 1
    assert job.failures[0]["error"] == "boom"
    lib.record_job({"job_id": "j2", "inputs": []}, "failed")
    assert [j.job_id for j in lib.list_jobs()] == ["j2", "j1"]
    assert [j.job_id for j in lib.list_jobs(status="failed")] == ["j2"]
    rerun = lib.rerun_spec(doc_id)
    assert (
        rerun
        and rerun["engine"] == "tesseract"
        and rerun["inputs"] == [str(Path("in") / "invoice.pdf")]
    )
    assert "job_id" not in rerun and rerun["recursive"] is False
    assert lib.rerun_spec("nope") is None
    assert lib.clear_jobs() == 2 and lib.list_jobs() == []
    assert lib.get(doc_id) is not None  # documents survive history clear
    with pytest.raises(ValueError):
        lib.record_job({"inputs": []})


def test_find_cached(lib: Library) -> None:
    doc_id = lib.add(make_result(sha="s1"), options_key="opt1")
    assert lib.find_cached("s1", "opt1").document.id == doc_id  # type: ignore[union-attr]
    assert lib.find_cached("s1", "opt2") is None
    assert lib.find_cached("", "opt1") is None


def test_corrupt_db_is_moved_aside(tmp_path: Path) -> None:
    db = tmp_path / "lib.sqlite3"
    db.write_bytes(b"this is definitely not a sqlite database" * 100)
    with pytest.warns(LibraryWarning):
        lib = Library(db)
    try:
        assert lib.recovered_from is not None and lib.recovered_from.exists()
        assert lib.recovered_from.read_bytes().startswith(b"this is definitely")
        lib.add(make_result())
        assert lib.stats().documents == 1
    finally:
        lib.close()


def test_newer_schema_is_not_destroyed(tmp_path: Path) -> None:
    db = tmp_path / "lib.sqlite3"
    Library(db).close()
    con = sqlite3.connect(db)
    con.execute("INSERT INTO schema_migrations VALUES (999, 'future')")
    con.commit()
    con.close()
    with pytest.raises(RuntimeError, match="newer"):
        Library(db)
    assert db.exists()


def test_backup_vacuum_export(lib: Library, tmp_path: Path) -> None:
    doc_id = lib.add(make_result())
    lib.vacuum()
    lib.rebuild_index()
    assert lib.search("invoice")
    dest = lib.backup(tmp_path / "backups" / "copy.sqlite3")
    with Library(dest) as copy:
        assert copy.get(doc_id) is not None
    out = lib.export_json(tmp_path / "export.json")
    import json

    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["documents"][0]["doc_id"] == doc_id
    assert data["documents"][0]["result"]["document"]["pages"]


def test_threads_share_instance(lib: Library) -> None:
    errors: list[BaseException] = []

    def worker(n: int) -> None:
        try:
            for i in range(5):
                lib.add(make_result(f"t{n}-{i}.pdf", [f"thread{n} page"]))
                lib.search(f"thread{n}")
        except BaseException as exc:  # pragma: no cover - reported below
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert lib.stats().documents == 20
    assert len(lib._all) >= 2  # one connection per thread


def test_closed_library_raises(tmp_path: Path) -> None:
    lib = Library(tmp_path / "x.sqlite3")
    lib.close()
    lib.close()
    with pytest.raises(RuntimeError):
        lib.stats()


def test_make_thumbnail() -> None:
    import cv2

    img = np.full((1000, 500, 3), 255, np.uint8)
    png = make_thumbnail(img)
    assert png is not None
    thumb = cv2.imdecode(np.frombuffer(png, np.uint8), cv2.IMREAD_UNCHANGED)
    assert max(thumb.shape[:2]) == 256 and thumb.shape[1] == 128
    small = make_thumbnail(np.zeros((10, 20), np.uint8))
    assert small is not None
    assert make_thumbnail(np.zeros((0, 0), np.uint8)) is None
