"""Library: local SQLite (FTS5) store of processed documents.

Public API (see :mod:`quarry.core.library.store` for details and threading notes)::

    lib = Library(db_path=None)          # default settings.library_db_path()
    lib.add(result, thumbnails=None, *, title, tags, collection, options_key, job_id,
            dedupe=True) -> doc_id
    lib.get(doc_id) -> ExtractionResult | None
    lib.search(query, limit=50, offset=0, *, kind, tag, date_from, date_to, entity_kind,
               favorite, collection, highlight=("[", "]")) -> list[SearchHit]
    lib.list_documents(sort, limit, offset, *, filters...) -> list[DocumentSummary]
    lib.history(limit, offset); lib.find_by_sha256(sha); lib.find_cached(sha, options_key)
    lib.update(doc_id, *, title, tags, favorite, notes, collection); lib.tag(doc_id, tags)
    lib.delete(doc_id); lib.stats(); lib.vacuum(); lib.backup(dest); lib.export_json(dest)
    lib.record_job / update_job / get_job / list_jobs / clear_jobs / rerun_spec
    lib.close()   # also a context manager

One SQLite connection per thread (a Library instance may be shared across threads).
"""

from quarry.core.library.schema import SCHEMA_VERSION, fts5_available
from quarry.core.library.store import Library, normalize_tags
from quarry.core.library.thumbnails import THUMBNAIL_MAX, make_thumbnail
from quarry.core.library.types import (
    DocumentSummary,
    JobRecord,
    LibraryStats,
    LibraryWarning,
    SearchHit,
    SortOrder,
)

__all__ = [
    "Library",
    "SearchHit",
    "DocumentSummary",
    "JobRecord",
    "LibraryStats",
    "LibraryWarning",
    "SortOrder",
    "SCHEMA_VERSION",
    "THUMBNAIL_MAX",
    "fts5_available",
    "make_thumbnail",
    "normalize_tags",
]
