"""Value types returned by :class:`quarry.core.library.Library` (pure data, Qt-free)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

__all__ = [
    "SearchHit",
    "DocumentSummary",
    "JobRecord",
    "LibraryStats",
    "SortOrder",
    "LibraryWarning",
]


class LibraryWarning(UserWarning):
    """Emitted (``warnings.warn``) when the library had to recover, e.g. from a corrupt DB."""


class SortOrder(StrEnum):
    """Sort keys accepted by :meth:`Library.list_documents`."""

    CREATED_DESC = "created_desc"  # newest first (default)
    CREATED_ASC = "created_asc"
    UPDATED_DESC = "updated_desc"
    TITLE_ASC = "title_asc"
    TITLE_DESC = "title_desc"
    PAGES_DESC = "pages_desc"
    FAVORITES_FIRST = "favorites_first"  # favorites, then newest


@dataclass(frozen=True, slots=True)
class SearchHit:
    """One matching page. ``page`` is 0-based. ``rank``: lower is better (FTS5 bm25).

    ``snippet`` is a short excerpt with the matched terms wrapped in the ``highlight``
    markers passed to :meth:`Library.search` (default ``[`` / ``]``)."""

    doc_id: str
    page: int
    snippet: str
    rank: float
    source_path: str
    title: str = ""
    kind: str = ""


@dataclass(frozen=True, slots=True)
class DocumentSummary:
    """Library row without page content (cheap to list)."""

    doc_id: str
    source_path: str
    kind: str
    page_count: int
    created_at: datetime
    title: str
    tags: list[str] = field(default_factory=list)
    updated_at: datetime | None = None
    sha256: str = ""
    collection: str | None = None
    favorite: bool = False
    notes: str = ""
    char_count: int = 0
    entity_count: int = 0
    engine: str = ""
    job_id: str | None = None


@dataclass(frozen=True, slots=True)
class JobRecord:
    """One entry of the job history (``jobs`` table)."""

    job_id: str
    spec: dict[str, Any]  # JobSpec.to_dict(); rebuild with JobSpec.from_dict(record.spec)
    status: str  # JobStatus value
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    elapsed_ms: float = 0.0
    error: str | None = None
    n_files: int = 0
    n_done: int = 0
    n_failed: int = 0
    n_pages: int = 0
    doc_ids: list[str] = field(default_factory=list)
    failures: list[dict[str, str]] = field(default_factory=list)  # [{"file":..., "error":...}]


@dataclass(frozen=True, slots=True)
class LibraryStats:
    documents: int
    pages: int
    entities: int
    tags: int
    jobs: int
    favorites: int
    by_kind: dict[str, int]
    db_path: str
    db_size_bytes: int
    fts_enabled: bool
    schema_version: int
