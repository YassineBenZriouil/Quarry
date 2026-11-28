"""Library: local SQLite (FTS5) store of processed documents. OWNER: library agent.

Contract:

    class Library:
        def __init__(self, db_path: Path | None = None)  # default settings.library_db_path()
        def add(self, result: ExtractionResult) -> str          # returns document id
        def get(self, doc_id: str) -> ExtractionResult | None
        def delete(self, doc_id: str) -> bool
        def search(self, query: str, limit: int = 50, offset: int = 0) -> list[SearchHit]
        def history(self, limit: int = 100, offset: int = 0) -> list[DocumentSummary]
        def find_by_sha256(self, sha256: str) -> list[DocumentSummary]
        def tag(self, doc_id: str, tags: list[str]) -> None
        def close(self) -> None   # also a context manager

One connection per thread (sqlite3 objects are not shared across threads).
"""
