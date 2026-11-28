# ADR 0005 — Local library in SQLite with FTS5

Status: accepted · 2026-11

## Context
Users want to find text across everything they have processed, see history and re-export
without re-running OCR. This must be local, zero-config and embedded.

## Decision
A single SQLite database at `settings.library_db_path()` (platformdirs data dir). Documents
are stored as their `ExtractionResult.to_dict()` JSON plus normalized tables (documents,
pages, entities, tags) and an **FTS5** virtual table over page text (unicode61 tokenizer
with diacritics removal) for ranked search with snippets. Schema versioned with
`PRAGMA user_version` and forward migrations. WAL mode; one connection per thread.

## Consequences
+ Python stdlib only; FTS5 is compiled into CPython's SQLite on Windows and macOS builds.
+ The whole library is one file — easy backup, delete, or move.
− FTS5 is token-based (no semantic search); embeddings can be added later as a side table.
− JSON blobs duplicate some data; acceptable at desktop scale.
