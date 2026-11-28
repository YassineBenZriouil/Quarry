"""SQLite schema and forward-only migrations for the library database.

Every migration is a list of SQL statements applied in one transaction; the applied
version is recorded in ``schema_migrations`` *and* mirrored in ``PRAGMA user_version``
(ADR 0005). Never edit a released migration — append a new one.

The FTS5 table is created separately (:func:`ensure_fts`) because FTS5 may be missing
from exotic SQLite builds; in that case the library falls back to ``LIKE`` search.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

MIGRATIONS: list[tuple[int, list[str]]] = [
    (
        1,
        [
            """
            CREATE TABLE IF NOT EXISTS documents (
                id           TEXT PRIMARY KEY,
                sha256       TEXT NOT NULL DEFAULT '',
                source_path  TEXT NOT NULL,
                title        TEXT NOT NULL DEFAULT '',
                kind         TEXT NOT NULL,
                page_count   INTEGER NOT NULL DEFAULT 0,
                created_at   TEXT NOT NULL,
                updated_at   TEXT NOT NULL,
                tags_text    TEXT NOT NULL DEFAULT '',
                collection   TEXT,
                favorite     INTEGER NOT NULL DEFAULT 0,
                notes        TEXT NOT NULL DEFAULT '',
                options_key  TEXT,
                engine       TEXT NOT NULL DEFAULT '',
                job_id       TEXT,
                char_count   INTEGER NOT NULL DEFAULT 0,
                elapsed_ms   REAL NOT NULL DEFAULT 0,
                result_json  TEXT NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS ix_documents_sha ON documents(sha256)",
            "CREATE INDEX IF NOT EXISTS ix_documents_created ON documents(created_at)",
            "CREATE INDEX IF NOT EXISTS ix_documents_collection ON documents(collection)",
            """
            CREATE TABLE IF NOT EXISTS pages (
                doc_id     TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                idx        INTEGER NOT NULL,
                text       TEXT NOT NULL DEFAULT '',
                page_json  TEXT NOT NULL,
                width      INTEGER NOT NULL DEFAULT 0,
                height     INTEGER NOT NULL DEFAULT 0,
                engine     TEXT NOT NULL DEFAULT '',
                mean_conf  REAL,
                thumbnail  BLOB,
                PRIMARY KEY (doc_id, idx)
            )
            """,
            """
            CREATE TABLE IF NOT EXISTS entities (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                doc_id      TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                kind        TEXT NOT NULL,
                value       TEXT NOT NULL,
                normalized  TEXT,
                page        INTEGER,
                key         TEXT,
                entity_json TEXT NOT NULL
            )
            """,
            "CREATE INDEX IF NOT EXISTS ix_entities_doc ON entities(doc_id)",
            "CREATE INDEX IF NOT EXISTS ix_entities_kind ON entities(kind)",
            """
            CREATE TABLE IF NOT EXISTS tags (
                doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
                tag    TEXT NOT NULL COLLATE NOCASE,
                PRIMARY KEY (doc_id, tag)
            )
            """,
            "CREATE INDEX IF NOT EXISTS ix_tags_tag ON tags(tag)",
            """
            CREATE TABLE IF NOT EXISTS jobs (
                job_id       TEXT PRIMARY KEY,
                spec_json    TEXT NOT NULL,
                status       TEXT NOT NULL,
                created_at   TEXT NOT NULL,
                started_at   TEXT,
                finished_at  TEXT,
                elapsed_ms   REAL NOT NULL DEFAULT 0,
                error        TEXT,
                n_files      INTEGER NOT NULL DEFAULT 0,
                n_done       INTEGER NOT NULL DEFAULT 0,
                n_failed     INTEGER NOT NULL DEFAULT 0,
                n_pages      INTEGER NOT NULL DEFAULT 0,
                doc_ids      TEXT NOT NULL DEFAULT '[]',
                failures     TEXT NOT NULL DEFAULT '[]'
            )
            """,
            "CREATE INDEX IF NOT EXISTS ix_jobs_created ON jobs(created_at)",
            """
            CREATE TABLE IF NOT EXISTS meta (
                key   TEXT PRIMARY KEY,
                value TEXT
            )
            """,
        ],
    ),
]

SCHEMA_VERSION = MIGRATIONS[-1][0]

FTS_TABLE = "page_fts"
FTS_SQL = (
    f"CREATE VIRTUAL TABLE {FTS_TABLE} USING fts5("
    "doc_id UNINDEXED, page UNINDEXED, title, tags, body, "
    "tokenize = 'unicode61 remove_diacritics 2')"
)


def fts5_available() -> bool:
    """True if this Python's SQLite was compiled with FTS5 (checked on a throwaway DB)."""
    try:
        con = sqlite3.connect(":memory:")
        try:
            con.execute("CREATE VIRTUAL TABLE _probe USING fts5(x)")
        finally:
            con.close()
    except sqlite3.Error:
        return False
    return True


def current_version(con: sqlite3.Connection) -> int:
    """Highest applied migration (0 for a fresh database)."""
    has_table = con.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
    ).fetchone()
    if not has_table:
        return 0
    row = con.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    return int(row[0] or 0)


def migrate(con: sqlite3.Connection) -> int:
    """Apply pending migrations; return the resulting schema version.

    Raises RuntimeError if the database comes from a *newer* Quarry (unknown version)."""
    con.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
    )
    version = current_version(con)
    if version > SCHEMA_VERSION:
        raise RuntimeError(
            f"library schema v{version} is newer than this Quarry supports (v{SCHEMA_VERSION})"
        )
    for target, statements in MIGRATIONS:
        if target <= version:
            continue
        con.execute("BEGIN IMMEDIATE")
        try:
            for stmt in statements:
                con.execute(stmt)
            con.execute(
                "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (target, datetime.now(UTC).isoformat()),
            )
            con.execute("COMMIT")
        except BaseException:
            con.execute("ROLLBACK")
            raise
        con.execute(f"PRAGMA user_version = {int(target)}")
        version = target
    return version


def ensure_fts(con: sqlite3.Connection) -> bool:
    """Create (and back-fill) the FTS5 table if FTS5 exists. Returns whether FTS is usable."""
    exists = con.execute("SELECT 1 FROM sqlite_master WHERE name = ?", (FTS_TABLE,)).fetchone()
    if exists:
        try:
            con.execute(f"SELECT 1 FROM {FTS_TABLE} LIMIT 1").fetchall()
            return True
        except sqlite3.Error:
            return False  # table exists but this build cannot read it (no FTS5)
    if not fts5_available():
        return False
    con.execute("BEGIN IMMEDIATE")
    try:
        con.execute(FTS_SQL)
        con.execute(
            f"INSERT INTO {FTS_TABLE}(doc_id, page, title, tags, body) "
            "SELECT p.doc_id, p.idx, d.title, d.tags_text, p.text "
            "FROM pages p JOIN documents d ON d.id = p.doc_id"
        )
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise
    return True
