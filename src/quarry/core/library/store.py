"""The :class:`Library` — Quarry's local SQLite store of processed documents.

Design (ADR 0005):

* One SQLite file (default :func:`quarry.core.settings.library_db_path`), WAL journal,
  ``foreign_keys=ON``, forward migrations (:mod:`.schema`).
* Documents keep their full :class:`ExtractionResult` as JSON (``documents.result_json``
  without pages + ``pages.page_json`` per page) plus normalized columns for filtering.
* Full-text search: FTS5 table ``page_fts`` (one row per page: title, tags, body) ranked
  with ``bm25`` (title weighted ×5, tags ×3) and excerpted with ``snippet()``. Without
  FTS5 the library transparently falls back to ``LIKE`` matching (``fts_enabled`` False).
* A corrupt database file is moved aside (``<name>.corrupt-<timestamp>``) and a fresh
  one created; a :class:`LibraryWarning` is emitted and ``recovered_from`` is set.

Thread-safety: **one connection per thread**. A ``Library`` object may be shared between
threads; each thread lazily opens its own ``sqlite3`` connection (``threading.local``).
Writes are additionally serialized by an in-process lock and run in ``BEGIN IMMEDIATE``
transactions (plus a 10 s ``busy_timeout`` for other processes). ``close()`` closes the
connections of every thread, so call it only when no other thread is still using the
instance.
"""

from __future__ import annotations

import contextlib
import json
import re
import shutil
import sqlite3
import threading
import warnings
from collections.abc import Iterator, Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

from quarry.core.corrections import document_text, page_text
from quarry.core.library import schema
from quarry.core.library.types import (
    DocumentSummary,
    JobRecord,
    LibraryStats,
    LibraryWarning,
    SearchHit,
    SortOrder,
)
from quarry.core.models import Document, Entity, ExtractionResult, Page, utcnow

__all__ = ["Library", "Thumbnails", "DateLike"]

Thumbnails = Mapping[int, bytes | None] | Sequence[bytes | None]
DateLike = datetime | date | str

_SORT_SQL: dict[SortOrder, str] = {
    SortOrder.CREATED_DESC: "d.created_at DESC, d.rowid DESC",
    SortOrder.CREATED_ASC: "d.created_at ASC, d.rowid ASC",
    SortOrder.UPDATED_DESC: "d.updated_at DESC, d.rowid DESC",
    SortOrder.TITLE_ASC: "d.title COLLATE NOCASE ASC, d.rowid ASC",
    SortOrder.TITLE_DESC: "d.title COLLATE NOCASE DESC, d.rowid DESC",
    SortOrder.PAGES_DESC: "d.page_count DESC, d.created_at DESC",
    SortOrder.FAVORITES_FIRST: "d.favorite DESC, d.created_at DESC, d.rowid DESC",
}

_SUMMARY_COLS = (
    "d.id, d.source_path, d.kind, d.page_count, d.created_at, d.title, d.tags_text, "
    "d.updated_at, d.sha256, d.collection, d.favorite, d.notes, d.char_count, d.engine, "
    "d.job_id, (SELECT COUNT(*) FROM entities e WHERE e.doc_id = d.id)"
)

_TOKEN_RE = re.compile(r"\w+", re.UNICODE)


def _iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


def _parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def _date_bound(value: DateLike, *, end: bool) -> tuple[str, str]:
    """Return ``(operator, iso)`` for a date filter. ``date``/date-only strings cover the
    whole day (inclusive) on both ends; datetimes are exact and inclusive."""
    if isinstance(value, str):
        value = date.fromisoformat(value) if len(value) == 10 else datetime.fromisoformat(value)
    if isinstance(value, datetime):
        return ("<=" if end else ">=", _iso(value))
    start = datetime(value.year, value.month, value.day, tzinfo=UTC)
    if end:
        return ("<", _iso(start + timedelta(days=1)))
    return (">=", _iso(start))


def normalize_tags(tags: Sequence[str]) -> list[str]:
    """Strip, drop empties, dedupe case-insensitively (first spelling wins), keep order."""
    out: list[str] = []
    seen: set[str] = set()
    for t in tags:
        t = str(t).strip()
        if t and t.casefold() not in seen:
            seen.add(t.casefold())
            out.append(t)
    return out


def _tags_from_text(text: str) -> list[str]:
    return json.loads(text) if text.startswith("[") else [t for t in text.split() if t]


def _thumb_for(thumbnails: Thumbnails | None, index: int) -> bytes | None:
    if thumbnails is None:
        return None
    if isinstance(thumbnails, Mapping):
        return thumbnails.get(index)
    return thumbnails[index] if 0 <= index < len(thumbnails) else None


class Library:
    """Local document library (SQLite + FTS5). See the module docstring for threading.

    Usage::

        with Library() as lib:
            doc_id = lib.add(result)
            hits = lib.search("invoice 2024", kind="pdf")
    """

    def __init__(self, db_path: Path | None = None) -> None:
        if db_path is None:
            from quarry.core import settings

            db_path = settings.library_db_path()
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.recovered_from: Path | None = None
        self.fts_enabled = False
        self.schema_version = 0
        self._local = threading.local()
        self._all: list[sqlite3.Connection] = []
        self._all_lock = threading.Lock()
        self._write_lock = threading.RLock()
        self._closed = False
        self._open_and_migrate()

    # ------------------------------------------------------------------ connections

    def _connect(self) -> sqlite3.Connection:
        # check_same_thread=False only so close() can close other threads' connections;
        # each connection is still used exclusively by the thread that created it.
        con = sqlite3.connect(
            str(self.db_path), timeout=10.0, isolation_level=None, check_same_thread=False
        )
        try:
            con.execute("PRAGMA busy_timeout = 10000")
            con.execute("PRAGMA foreign_keys = ON")
            con.execute("PRAGMA journal_mode = WAL")
            con.execute("PRAGMA synchronous = NORMAL")
        except BaseException:
            con.close()
            raise
        return con

    def _open_and_migrate(self) -> None:
        try:
            con = self._connect()
            try:
                row = con.execute("PRAGMA quick_check").fetchone()
                if not row or row[0] != "ok":
                    raise sqlite3.DatabaseError(f"integrity check failed: {row}")
                self.schema_version = schema.migrate(con)
                self.fts_enabled = schema.ensure_fts(con)
            except BaseException:
                con.close()
                raise
        except sqlite3.DatabaseError as exc:
            self._recover(exc)
            con = self._connect()
            self.schema_version = schema.migrate(con)
            self.fts_enabled = schema.ensure_fts(con)
        self._register(con)

    def _recover(self, exc: Exception) -> None:
        """Move a corrupt DB (and its -wal/-shm) aside so a fresh one can be created."""
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S")
        dest = self.db_path.with_name(f"{self.db_path.name}.corrupt-{stamp}")
        n = 1
        while dest.exists():
            dest = self.db_path.with_name(f"{self.db_path.name}.corrupt-{stamp}-{n}")
            n += 1
        if self.db_path.exists():
            self.db_path.replace(dest)
        for suffix in ("-wal", "-shm"):
            side = self.db_path.with_name(self.db_path.name + suffix)
            if side.exists():
                with contextlib.suppress(OSError):
                    side.replace(dest.with_name(dest.name + suffix))
        self.recovered_from = dest
        warnings.warn(
            f"library database {self.db_path} was unreadable ({exc}); moved it to {dest} "
            "and created a new empty library",
            LibraryWarning,
            stacklevel=3,
        )

    def _register(self, con: sqlite3.Connection) -> None:
        self._local.con = con
        with self._all_lock:
            self._all.append(con)

    @property
    def _con(self) -> sqlite3.Connection:
        if self._closed:
            raise RuntimeError("library is closed")
        con = getattr(self._local, "con", None)
        if con is None:
            con = self._connect()
            self._register(con)
        return con

    @contextlib.contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._write_lock:
            con = self._con
            con.execute("BEGIN IMMEDIATE")
            try:
                yield con
            except BaseException:
                con.execute("ROLLBACK")
                raise
            con.execute("COMMIT")

    def close(self) -> None:
        """Close every connection opened by this instance (all threads). Idempotent."""
        with self._all_lock:
            cons, self._all = self._all, []
        for con in cons:
            with contextlib.suppress(sqlite3.Error):
                con.close()
        self._local = threading.local()
        self._closed = True

    def __enter__(self) -> Library:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    # ------------------------------------------------------------------ write

    def add(
        self,
        result: ExtractionResult,
        thumbnails: Thumbnails | None = None,
        *,
        title: str | None = None,
        tags: Sequence[str] | None = None,
        collection: str | None = None,
        options_key: str | None = None,
        job_id: str | None = None,
        dedupe: bool = True,
    ) -> str:
        """Store ``result`` and return its document id.

        ``thumbnails``: PNG bytes per page index (mapping or list; ≤ 256 px recommended,
        see :func:`quarry.core.library.make_thumbnail`). With ``dedupe`` (default), a
        document with the same ``sha256`` already in the library is *replaced in place*:
        its id, tags, favorite flag, notes, collection and title are kept, content and
        ``updated_at`` change (old thumbnails are kept when none are given). Without a
        sha256 (or with ``dedupe=False``) the document id is ``result.document.id`` (an
        existing row with that id is replaced).
        """
        doc = result.document
        now = utcnow()
        with self._tx() as con:
            existing = None
            if dedupe and doc.sha256:
                existing = con.execute(
                    "SELECT id, title, tags_text, collection, favorite, notes, created_at "
                    "FROM documents WHERE sha256 = ? ORDER BY created_at LIMIT 1",
                    (doc.sha256,),
                ).fetchone()
            if existing is None:
                existing = con.execute(
                    "SELECT id, title, tags_text, collection, favorite, notes, created_at "
                    "FROM documents WHERE id = ?",
                    (doc.id,),
                ).fetchone()
            if existing is not None:
                doc_id = existing[0]
                keep_title = existing[1]
                keep_tags = _tags_from_text(existing[2])
                keep_collection, keep_fav, keep_notes = existing[3], existing[4], existing[5]
                created_at = existing[6]
                if thumbnails is None:  # keep the old thumbnails (same content, same pages)
                    thumbnails = {
                        int(r[0]): bytes(r[1])
                        for r in con.execute(
                            "SELECT idx, thumbnail FROM pages WHERE doc_id = ? "
                            "AND thumbnail IS NOT NULL",
                            (doc_id,),
                        )
                    }
                self._delete_rows(con, doc_id)
            else:
                doc_id = doc.id
                keep_title, keep_tags, keep_collection = None, [], None
                keep_fav, keep_notes = 0, ""
                created_at = _iso(doc.created_at)
            final_tags = normalize_tags([*keep_tags, *(tags or [])])
            final_title = title or keep_title or doc.name
            payload = result.to_dict()
            payload["document"]["pages"] = []
            engines = sorted({p.engine for p in doc.pages if p.engine})
            con.execute(
                "INSERT INTO documents(id, sha256, source_path, title, kind, page_count, "
                "created_at, updated_at, tags_text, collection, favorite, notes, options_key, "
                "engine, job_id, char_count, elapsed_ms, result_json) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    doc_id,
                    doc.sha256,
                    str(doc.source_path),
                    final_title,
                    doc.kind.value,
                    doc.page_count,
                    created_at,
                    _iso(now),
                    json.dumps(final_tags, ensure_ascii=False),
                    collection if collection is not None else keep_collection,
                    keep_fav,
                    keep_notes,
                    options_key,
                    ",".join(engines),
                    job_id,
                    len(document_text(doc)),
                    float(result.elapsed_ms),
                    json.dumps(payload, ensure_ascii=False),
                ),
            )
            for page in doc.pages:
                con.execute(
                    "INSERT INTO pages(doc_id, idx, text, page_json, width, height, engine, "
                    "mean_conf, thumbnail) VALUES (?,?,?,?,?,?,?,?,?)",
                    (
                        doc_id,
                        page.index,
                        page_text(doc, page),  # user corrections win (FTS + snippets)
                        json.dumps(page.to_dict(), ensure_ascii=False),
                        page.width,
                        page.height,
                        page.engine,
                        page.mean_confidence,
                        _thumb_for(thumbnails, page.index),
                    ),
                )
            for ent in result.entities:
                con.execute(
                    "INSERT INTO entities(doc_id, kind, value, normalized, page, key, "
                    "entity_json) VALUES (?,?,?,?,?,?,?)",
                    (
                        doc_id,
                        ent.kind.value,
                        ent.value,
                        ent.normalized,
                        ent.page,
                        ent.key,
                        json.dumps(ent.to_dict(), ensure_ascii=False),
                    ),
                )
            con.executemany(
                "INSERT OR IGNORE INTO tags(doc_id, tag) VALUES (?, ?)",
                [(doc_id, t) for t in final_tags],
            )
            self._index(con, doc_id)
        return doc_id

    def _delete_rows(self, con: sqlite3.Connection, doc_id: str) -> None:
        if self.fts_enabled:
            con.execute(f"DELETE FROM {schema.FTS_TABLE} WHERE doc_id = ?", (doc_id,))
        con.execute("DELETE FROM documents WHERE id = ?", (doc_id,))  # cascades

    def _index(self, con: sqlite3.Connection, doc_id: str) -> None:
        """(Re)build the FTS rows of one document from ``pages`` + ``documents``."""
        if not self.fts_enabled:
            return
        con.execute(f"DELETE FROM {schema.FTS_TABLE} WHERE doc_id = ?", (doc_id,))
        row = con.execute(
            "SELECT title, tags_text FROM documents WHERE id = ?", (doc_id,)
        ).fetchone()
        if row is None:
            return
        title, tags_json = row
        tags_text = " ".join(_tags_from_text(tags_json))
        pages = con.execute(
            "SELECT idx, text FROM pages WHERE doc_id = ? ORDER BY idx", (doc_id,)
        ).fetchall() or [(0, "")]
        con.executemany(
            f"INSERT INTO {schema.FTS_TABLE}(doc_id, page, title, tags, body) VALUES (?,?,?,?,?)",
            [(doc_id, idx, title, tags_text, text) for idx, text in pages],
        )

    def delete(self, doc_id: str) -> bool:
        """Delete a document with its pages, entities, tags and thumbnails."""
        with self._tx() as con:
            exists = con.execute("SELECT 1 FROM documents WHERE id = ?", (doc_id,)).fetchone()
            if not exists:
                return False
            self._delete_rows(con, doc_id)
        return True

    def update(
        self,
        doc_id: str,
        *,
        title: str | None = None,
        tags: Sequence[str] | None = None,
        favorite: bool | None = None,
        notes: str | None = None,
        collection: str | None = None,
        clear_collection: bool = False,
    ) -> bool:
        """Change user metadata. ``None`` leaves a field unchanged; ``tags`` *replaces*
        the tag list. Returns False if the document does not exist."""
        sets: list[str] = []
        args: list[Any] = []
        norm_tags = normalize_tags(tags) if tags is not None else None
        if title is not None:
            sets.append("title = ?")
            args.append(title.strip() or "untitled")
        if norm_tags is not None:
            sets.append("tags_text = ?")
            args.append(json.dumps(norm_tags, ensure_ascii=False))
        if favorite is not None:
            sets.append("favorite = ?")
            args.append(1 if favorite else 0)
        if notes is not None:
            sets.append("notes = ?")
            args.append(notes)
        if collection is not None or clear_collection:
            sets.append("collection = ?")
            args.append(None if clear_collection else collection)
        with self._tx() as con:
            if not con.execute("SELECT 1 FROM documents WHERE id = ?", (doc_id,)).fetchone():
                return False
            if not sets:
                return True
            sets.append("updated_at = ?")
            args.append(_iso(utcnow()))
            con.execute(f"UPDATE documents SET {', '.join(sets)} WHERE id = ?", (*args, doc_id))
            if norm_tags is not None:
                con.execute("DELETE FROM tags WHERE doc_id = ?", (doc_id,))
                con.executemany(
                    "INSERT OR IGNORE INTO tags(doc_id, tag) VALUES (?, ?)",
                    [(doc_id, t) for t in norm_tags],
                )
            if norm_tags is not None or title is not None:
                self._index(con, doc_id)
        return True

    def tag(self, doc_id: str, tags: list[str]) -> None:
        """Replace the tags of a document (§5 contract). Raises KeyError if unknown."""
        if not self.update(doc_id, tags=tags):
            raise KeyError(doc_id)

    def add_tags(self, doc_id: str, tags: Sequence[str]) -> list[str]:
        """Append tags (deduped); returns the resulting list."""
        current = self.tags_of(doc_id)
        merged = normalize_tags([*current, *tags])
        self.tag(doc_id, merged)
        return merged

    def remove_tags(self, doc_id: str, tags: Sequence[str]) -> list[str]:
        drop = {t.strip().casefold() for t in tags}
        kept = [t for t in self.tags_of(doc_id) if t.casefold() not in drop]
        self.tag(doc_id, kept)
        return kept

    def rename(self, doc_id: str, title: str) -> bool:
        return self.update(doc_id, title=title)

    def set_favorite(self, doc_id: str, favorite: bool = True) -> bool:
        return self.update(doc_id, favorite=favorite)

    def set_notes(self, doc_id: str, notes: str) -> bool:
        return self.update(doc_id, notes=notes)

    def set_thumbnail(self, doc_id: str, page: int, png: bytes | None) -> bool:
        with self._tx() as con:
            cur = con.execute(
                "UPDATE pages SET thumbnail = ? WHERE doc_id = ? AND idx = ?", (png, doc_id, page)
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------ read

    def get(self, doc_id: str) -> ExtractionResult | None:
        """Full result (pages, tables, entities) as stored; ``document.id == doc_id``."""
        con = self._con
        row = con.execute("SELECT result_json FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            return None
        payload = json.loads(row[0])
        pages = [
            Page.from_dict(json.loads(r[0]))
            for r in con.execute(
                "SELECT page_json FROM pages WHERE doc_id = ? ORDER BY idx", (doc_id,)
            )
        ]
        result = ExtractionResult.from_dict(payload)
        result.document.pages = pages
        result.document.id = doc_id
        return result

    def resolve_id(self, prefix: str) -> str | None:
        """Full document id for an unambiguous id prefix (≥ 4 chars), else None."""
        prefix = prefix.strip().lower()
        if len(prefix) < 4 or not prefix.isalnum():
            return None
        rows = self._con.execute(
            "SELECT id FROM documents WHERE id LIKE ? LIMIT 2", (prefix + "%",)
        ).fetchall()
        return rows[0][0] if len(rows) == 1 else None

    def get_document(self, doc_id: str) -> Document | None:
        res = self.get(doc_id)
        return res.document if res else None

    def get_entities(self, doc_id: str) -> list[Entity]:
        return [
            Entity.from_dict(json.loads(r[0]))
            for r in self._con.execute(
                "SELECT entity_json FROM entities WHERE doc_id = ? ORDER BY id", (doc_id,)
            )
        ]

    def get_thumbnail(self, doc_id: str, page: int = 0) -> bytes | None:
        row = self._con.execute(
            "SELECT thumbnail FROM pages WHERE doc_id = ? AND idx = ?", (doc_id, page)
        ).fetchone()
        return bytes(row[0]) if row and row[0] is not None else None

    def summary(self, doc_id: str) -> DocumentSummary | None:
        row = self._con.execute(
            f"SELECT {_SUMMARY_COLS} FROM documents d WHERE d.id = ?", (doc_id,)
        ).fetchone()
        return self._summary(row) if row else None

    def tags_of(self, doc_id: str) -> list[str]:
        row = self._con.execute(
            "SELECT tags_text FROM documents WHERE id = ?", (doc_id,)
        ).fetchone()
        if row is None:
            raise KeyError(doc_id)
        return _tags_from_text(row[0])

    def all_tags(self) -> list[tuple[str, int]]:
        """``(tag, document count)`` sorted by count desc then name."""
        return [
            (r[0], int(r[1]))
            for r in self._con.execute(
                "SELECT tag, COUNT(*) c FROM tags GROUP BY tag COLLATE NOCASE "
                "ORDER BY c DESC, tag COLLATE NOCASE"
            )
        ]

    def collections(self) -> list[tuple[str, int]]:
        return [
            (r[0], int(r[1]))
            for r in self._con.execute(
                "SELECT collection, COUNT(*) FROM documents WHERE collection IS NOT NULL "
                "GROUP BY collection ORDER BY collection COLLATE NOCASE"
            )
        ]

    @staticmethod
    def _summary(row: Sequence[Any]) -> DocumentSummary:
        return DocumentSummary(
            doc_id=row[0],
            source_path=row[1],
            kind=row[2],
            page_count=int(row[3]),
            created_at=_parse_dt(row[4]) or utcnow(),
            title=row[5],
            tags=_tags_from_text(row[6]),
            updated_at=_parse_dt(row[7]),
            sha256=row[8],
            collection=row[9],
            favorite=bool(row[10]),
            notes=row[11],
            char_count=int(row[12]),
            engine=row[13],
            job_id=row[14],
            entity_count=int(row[15]),
        )

    def _filters(
        self,
        *,
        kind: str | None,
        tag: str | Sequence[str] | None,
        date_from: DateLike | None,
        date_to: DateLike | None,
        entity_kind: str | None,
        favorite: bool | None,
        collection: str | None,
    ) -> tuple[list[str], list[Any]]:
        where: list[str] = []
        args: list[Any] = []
        if kind:
            where.append("d.kind = ?")
            args.append(str(kind))
        if tag:
            for t in [tag] if isinstance(tag, str) else list(tag):
                where.append("EXISTS (SELECT 1 FROM tags t WHERE t.doc_id = d.id AND t.tag = ?)")
                args.append(t.strip())
        if date_from is not None:
            op, val = _date_bound(date_from, end=False)
            where.append(f"d.created_at {op} ?")
            args.append(val)
        if date_to is not None:
            op, val = _date_bound(date_to, end=True)
            where.append(f"d.created_at {op} ?")
            args.append(val)
        if entity_kind:
            where.append("EXISTS (SELECT 1 FROM entities e WHERE e.doc_id = d.id AND e.kind = ?)")
            args.append(str(entity_kind))
        if favorite is not None:
            where.append("d.favorite = ?")
            args.append(1 if favorite else 0)
        if collection is not None:
            where.append("d.collection = ?")
            args.append(collection)
        return where, args

    def list_documents(
        self,
        sort: SortOrder | str = SortOrder.CREATED_DESC,
        limit: int = 100,
        offset: int = 0,
        *,
        kind: str | None = None,
        tag: str | Sequence[str] | None = None,
        date_from: DateLike | None = None,
        date_to: DateLike | None = None,
        entity_kind: str | None = None,
        favorite: bool | None = None,
        collection: str | None = None,
    ) -> list[DocumentSummary]:
        """Browse the library with filters (all ANDed; several tags = must have all)."""
        order = _SORT_SQL[SortOrder(sort)]
        where, args = self._filters(
            kind=kind,
            tag=tag,
            date_from=date_from,
            date_to=date_to,
            entity_kind=entity_kind,
            favorite=favorite,
            collection=collection,
        )
        sql = f"SELECT {_SUMMARY_COLS} FROM documents d"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += f" ORDER BY {order} LIMIT ? OFFSET ?"
        rows = self._con.execute(sql, (*args, int(limit), int(offset))).fetchall()
        return [self._summary(r) for r in rows]

    def count_documents(self, **filters: Any) -> int:
        where, args = self._filters(
            kind=filters.get("kind"),
            tag=filters.get("tag"),
            date_from=filters.get("date_from"),
            date_to=filters.get("date_to"),
            entity_kind=filters.get("entity_kind"),
            favorite=filters.get("favorite"),
            collection=filters.get("collection"),
        )
        sql = "SELECT COUNT(*) FROM documents d"
        if where:
            sql += " WHERE " + " AND ".join(where)
        return int(self._con.execute(sql, args).fetchone()[0])

    def history(self, limit: int = 100, offset: int = 0) -> list[DocumentSummary]:
        """Most recently added documents first (§5 contract)."""
        return self.list_documents(SortOrder.CREATED_DESC, limit, offset)

    def find_by_sha256(self, sha256: str) -> list[DocumentSummary]:
        rows = self._con.execute(
            f"SELECT {_SUMMARY_COLS} FROM documents d WHERE d.sha256 = ? ORDER BY d.created_at",
            (sha256,),
        ).fetchall()
        return [self._summary(r) for r in rows]

    def find_cached(self, sha256: str, options_key: str) -> ExtractionResult | None:
        """Stored result for identical content processed with identical options."""
        if not sha256 or not options_key:
            return None
        row = self._con.execute(
            "SELECT id FROM documents WHERE sha256 = ? AND options_key = ? "
            "ORDER BY updated_at DESC LIMIT 1",
            (sha256, options_key),
        ).fetchone()
        return self.get(row[0]) if row else None

    # ------------------------------------------------------------------ search

    def search(
        self,
        query: str,
        limit: int = 50,
        offset: int = 0,
        *,
        kind: str | None = None,
        tag: str | Sequence[str] | None = None,
        date_from: DateLike | None = None,
        date_to: DateLike | None = None,
        entity_kind: str | None = None,
        favorite: bool | None = None,
        collection: str | None = None,
        highlight: tuple[str, str] = ("[", "]"),
        snippet_tokens: int = 12,
    ) -> list[SearchHit]:
        """Full-text search over page text, titles and tags; one hit per matching page,
        best first. Accepts FTS5 syntax (``"exact phrase"``, ``inv*``, ``a OR b``,
        ``title:x``); input that is not valid FTS5 (e.g. ``hello@example.com``) is
        searched as plain terms (all must match). Diacritics/case are ignored."""
        query = query.strip()
        if not query:
            return []
        where, args = self._filters(
            kind=kind,
            tag=tag,
            date_from=date_from,
            date_to=date_to,
            entity_kind=entity_kind,
            favorite=favorite,
            collection=collection,
        )
        if self.fts_enabled:
            for q in (query, _safe_fts_query(query)):
                if not q:
                    continue
                try:
                    return self._fts_search(
                        q, where, args, limit, offset, highlight, snippet_tokens
                    )
                except sqlite3.OperationalError:
                    continue
            return []
        return self._like_search(query, where, args, limit, offset, highlight)

    def _fts_search(
        self,
        q: str,
        where: list[str],
        args: list[Any],
        limit: int,
        offset: int,
        highlight: tuple[str, str],
        snippet_tokens: int,
    ) -> list[SearchHit]:
        t = schema.FTS_TABLE
        sql = (
            f"SELECT f.doc_id, f.page, "
            f"snippet({t}, -1, ?, ?, '…', ?), bm25({t}, 0, 0, 5.0, 3.0, 1.0) AS r, "
            f"d.source_path, d.title, d.kind "
            f"FROM {t} f JOIN documents d ON d.id = f.doc_id "
            f"WHERE {t} MATCH ?"
        )
        if where:
            sql += " AND " + " AND ".join(where)
        sql += " ORDER BY r, d.created_at DESC, f.page LIMIT ? OFFSET ?"
        params = (highlight[0], highlight[1], int(snippet_tokens), q, *args, limit, offset)
        rows = self._con.execute(sql, params).fetchall()
        return [
            SearchHit(
                doc_id=r[0],
                page=int(r[1]),
                snippet=r[2] or "",
                rank=float(r[3]),
                source_path=r[4],
                title=r[5],
                kind=r[6],
            )
            for r in rows
        ]

    def _like_search(
        self,
        query: str,
        where: list[str],
        args: list[Any],
        limit: int,
        offset: int,
        highlight: tuple[str, str],
    ) -> list[SearchHit]:
        terms = _TOKEN_RE.findall(query) or [query]
        conds: list[str] = []
        largs: list[Any] = []
        for term in terms:
            pat = "%" + term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
            conds.append(
                "(p.text LIKE ? ESCAPE '\\' OR d.title LIKE ? ESCAPE '\\' "
                "OR d.tags_text LIKE ? ESCAPE '\\')"
            )
            largs += [pat, pat, pat]
        sql = (
            "SELECT p.doc_id, p.idx, p.text, d.source_path, d.title, d.kind "
            "FROM pages p JOIN documents d ON d.id = p.doc_id WHERE " + " AND ".join(conds + where)
        )
        rows = self._con.execute(sql, (*largs, *args)).fetchall()
        hits: list[SearchHit] = []
        for doc_id, idx, text, source_path, title, kind in rows:
            low = text.casefold()
            score = sum(low.count(t.casefold()) for t in terms)
            hits.append(
                SearchHit(
                    doc_id=doc_id,
                    page=int(idx),
                    snippet=_make_snippet(text, terms, highlight),
                    rank=-float(score),
                    source_path=source_path,
                    title=title,
                    kind=kind,
                )
            )
        hits.sort(key=lambda h: (h.rank, h.doc_id, h.page))
        return hits[offset : offset + limit]

    # ------------------------------------------------------------------ jobs

    def record_job(
        self,
        spec: dict[str, Any],
        status: str = "queued",
        *,
        job_id: str | None = None,
        started_at: datetime | None = None,
    ) -> str:
        """Insert (or reset) a job history entry for ``JobSpec.to_dict()``."""
        jid = job_id or spec.get("job_id") or ""
        if not jid:
            raise ValueError("job spec has no job_id")
        with self._tx() as con:
            con.execute(
                "INSERT INTO jobs(job_id, spec_json, status, created_at, started_at) "
                "VALUES (?,?,?,?,?) ON CONFLICT(job_id) DO UPDATE SET "
                "spec_json=excluded.spec_json, status=excluded.status, "
                "started_at=excluded.started_at",
                (
                    jid,
                    json.dumps(spec, ensure_ascii=False),
                    str(status),
                    _iso(utcnow()),
                    _iso(started_at) if started_at else None,
                ),
            )
        return jid

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        started_at: datetime | None = None,
        finished_at: datetime | None = None,
        elapsed_ms: float | None = None,
        error: str | None = None,
        n_files: int | None = None,
        n_done: int | None = None,
        n_failed: int | None = None,
        n_pages: int | None = None,
        doc_ids: Sequence[str] | None = None,
        failures: Sequence[Mapping[str, str]] | None = None,
    ) -> bool:
        cols: dict[str, Any] = {
            "status": None if status is None else str(status),
            "started_at": _iso(started_at) if started_at else None,
            "finished_at": _iso(finished_at) if finished_at else None,
            "elapsed_ms": elapsed_ms,
            "error": error,
            "n_files": n_files,
            "n_done": n_done,
            "n_failed": n_failed,
            "n_pages": n_pages,
            "doc_ids": None if doc_ids is None else json.dumps(list(doc_ids)),
            "failures": None
            if failures is None
            else json.dumps([dict(f) for f in failures], ensure_ascii=False),
        }
        sets = {k: v for k, v in cols.items() if v is not None}
        if not sets:
            return True
        with self._tx() as con:
            cur = con.execute(
                f"UPDATE jobs SET {', '.join(f'{k} = ?' for k in sets)} WHERE job_id = ?",
                (*sets.values(), job_id),
            )
            return cur.rowcount > 0

    @staticmethod
    def _job(row: Sequence[Any]) -> JobRecord:
        return JobRecord(
            job_id=row[0],
            spec=json.loads(row[1]),
            status=row[2],
            created_at=_parse_dt(row[3]) or utcnow(),
            started_at=_parse_dt(row[4]),
            finished_at=_parse_dt(row[5]),
            elapsed_ms=float(row[6]),
            error=row[7],
            n_files=int(row[8]),
            n_done=int(row[9]),
            n_failed=int(row[10]),
            n_pages=int(row[11]),
            doc_ids=json.loads(row[12]),
            failures=json.loads(row[13]),
        )

    _JOB_COLS = (
        "job_id, spec_json, status, created_at, started_at, finished_at, elapsed_ms, error, "
        "n_files, n_done, n_failed, n_pages, doc_ids, failures"
    )

    def get_job(self, job_id: str) -> JobRecord | None:
        row = self._con.execute(
            f"SELECT {self._JOB_COLS} FROM jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        return self._job(row) if row else None

    def list_jobs(
        self, limit: int = 100, offset: int = 0, *, status: str | None = None
    ) -> list[JobRecord]:
        """Job history, newest first."""
        sql = f"SELECT {self._JOB_COLS} FROM jobs"
        args: list[Any] = []
        if status:
            sql += " WHERE status = ?"
            args.append(str(status))
        sql += " ORDER BY created_at DESC, rowid DESC LIMIT ? OFFSET ?"
        return [self._job(r) for r in self._con.execute(sql, (*args, limit, offset))]

    def clear_jobs(self, *, before: DateLike | None = None) -> int:
        """Delete job history (all, or created before ``before``). Documents are kept."""
        with self._tx() as con:
            if before is None:
                cur = con.execute("DELETE FROM jobs")
            else:
                _, val = _date_bound(before, end=False)
                cur = con.execute("DELETE FROM jobs WHERE created_at < ?", (val,))
            return cur.rowcount

    def rerun_spec(self, doc_id: str) -> dict[str, Any] | None:
        """Spec dict to re-process a document: the job spec that produced it (if known)
        with ``inputs`` narrowed to the document's source and the ``job_id`` removed
        (``JobSpec.from_dict`` assigns a fresh one). None if the document is unknown."""
        row = self._con.execute(
            "SELECT source_path, job_id FROM documents WHERE id = ?", (doc_id,)
        ).fetchone()
        if row is None:
            return None
        source_path, job_id = row
        spec: dict[str, Any] = {}
        if job_id:
            job = self.get_job(job_id)
            if job is not None:
                spec = dict(job.spec)
        spec["inputs"] = [source_path]
        spec.pop("job_id", None)
        spec["recursive"] = False
        return spec

    # ------------------------------------------------------------------ maintenance

    def stats(self) -> LibraryStats:
        con = self._con

        def one(sql: str) -> int:
            return int(con.execute(sql).fetchone()[0] or 0)

        size = 0
        for suffix in ("", "-wal"):
            p = self.db_path.with_name(self.db_path.name + suffix)
            with contextlib.suppress(OSError):
                size += p.stat().st_size
        by_kind = {
            r[0]: int(r[1])
            for r in con.execute("SELECT kind, COUNT(*) FROM documents GROUP BY kind")
        }
        return LibraryStats(
            documents=one("SELECT COUNT(*) FROM documents"),
            pages=one("SELECT COUNT(*) FROM pages"),
            entities=one("SELECT COUNT(*) FROM entities"),
            tags=one("SELECT COUNT(DISTINCT tag) FROM tags"),
            jobs=one("SELECT COUNT(*) FROM jobs"),
            favorites=one("SELECT COUNT(*) FROM documents WHERE favorite = 1"),
            by_kind=by_kind,
            db_path=str(self.db_path),
            db_size_bytes=size,
            fts_enabled=self.fts_enabled,
            schema_version=self.schema_version,
        )

    def vacuum(self) -> None:
        """Checkpoint the WAL, optimize FTS and VACUUM (can take a while on big libraries)."""
        with self._write_lock:
            con = self._con
            if self.fts_enabled:
                con.execute(
                    f"INSERT INTO {schema.FTS_TABLE}({schema.FTS_TABLE}) VALUES ('optimize')"
                )
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            con.execute("VACUUM")

    def rebuild_index(self) -> None:
        """Recreate all FTS rows from the stored pages (repair tool)."""
        if not self.fts_enabled:
            return
        with self._tx() as con:
            con.execute(f"DELETE FROM {schema.FTS_TABLE}")
            for (doc_id,) in con.execute("SELECT id FROM documents").fetchall():
                self._index(con, doc_id)

    def backup(self, dest: Path) -> Path:
        """Write a consistent copy of the database to ``dest`` (SQLite online backup into
        a temp file, then atomic replace). Returns ``dest``."""
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f".{dest.name}.tmp")
        tmp.unlink(missing_ok=True)
        out = sqlite3.connect(str(tmp))
        try:
            with self._write_lock:
                self._con.backup(out)
        finally:
            out.close()
        tmp.replace(dest)
        return dest

    def export_json(self, dest: Path) -> Path:
        """Write every document (``ExtractionResult.to_dict()`` + library metadata) to a
        UTF-8 JSON file. Returns ``dest``."""
        dest = Path(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        docs: list[dict[str, Any]] = []
        for s in self.list_documents(SortOrder.CREATED_ASC, limit=-1):
            res = self.get(s.doc_id)
            if res is None:
                continue
            docs.append(
                {
                    "doc_id": s.doc_id,
                    "title": s.title,
                    "tags": s.tags,
                    "favorite": s.favorite,
                    "notes": s.notes,
                    "collection": s.collection,
                    "result": res.to_dict(),
                }
            )
        tmp = dest.with_name(f".{dest.name}.tmp")
        with tmp.open("w", encoding="utf-8", newline="\n") as fh:
            json.dump({"quarry_library_export": 1, "documents": docs}, fh, ensure_ascii=False)
        tmp.replace(dest)
        return dest

    def copy_db_file(self, dest: Path) -> Path:
        """Plain file copy after a WAL checkpoint (use :meth:`backup` when possible)."""
        with self._write_lock:
            self._con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            shutil.copy2(self.db_path, dest)
        return Path(dest)


# ---------------------------------------------------------------------- helpers


def _safe_fts_query(query: str) -> str:
    """Turn arbitrary user input into a valid FTS5 query: every word token quoted,
    implicitly ANDed (``hello@example.com`` -> ``"hello" "example" "com"``)."""
    tokens = _TOKEN_RE.findall(query)
    return " ".join('"' + t.replace('"', '""') + '"' for t in tokens)


def _make_snippet(text: str, terms: list[str], highlight: tuple[str, str], width: int = 60) -> str:
    """Excerpt around the first occurrence of any term, with terms highlighted."""
    low = text.casefold()
    positions = [low.find(t.casefold()) for t in terms]
    positions = [p for p in positions if p >= 0]
    start = max(0, min(positions) - width) if positions else 0
    end = min(len(text), start + 2 * width + 20)
    excerpt = text[start:end].replace("\n", " ")
    for t in sorted(set(terms), key=len, reverse=True):
        excerpt = re.sub(
            re.escape(t),
            lambda m: f"{highlight[0]}{m.group(0)}{highlight[1]}",
            excerpt,
            flags=re.IGNORECASE,
        )
    return ("…" if start > 0 else "") + excerpt + ("…" if end < len(text) else "")
