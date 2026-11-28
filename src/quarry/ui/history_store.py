"""Job history: one record per finished batch, stored as JSON in the data dir."""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from quarry.core import settings as core_settings

MAX_RECORDS = 300


@dataclass
class JobRecord:
    id: str
    started: float  # unix time
    duration_s: float
    files: list[str]
    ok: int
    failed: int
    cancelled: int
    pages: int
    spec: dict[str, Any]  # JobSpec.to_dict() without inputs
    doc_ids: list[str] = field(default_factory=list)
    exports: list[str] = field(default_factory=list)
    preset: str | None = None

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> JobRecord:
        names = {f for f in cls.__dataclass_fields__}
        return cls(**{k: v for k, v in d.items() if k in names})


class HistoryStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or core_settings.data_dir() / "job-history.json"
        self.records: list[JobRecord] = self._load()

    def _load(self) -> list[JobRecord]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        out = []
        for d in data if isinstance(data, list) else []:
            with contextlib.suppress(TypeError, KeyError):
                out.append(JobRecord.from_dict(d))
        return out

    def add(self, rec: JobRecord) -> None:
        self.records.insert(0, rec)
        del self.records[MAX_RECORDS:]
        self.save()

    def clear(self) -> None:
        self.records = []
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps([asdict(r) for r in self.records], indent=1, ensure_ascii=False)
        fd, tmp = tempfile.mkstemp(prefix=".history-", suffix=".json", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(payload)
            os.replace(tmp, self.path)
        except OSError:
            Path(tmp).unlink(missing_ok=True)
