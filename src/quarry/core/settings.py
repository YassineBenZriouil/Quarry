"""User settings persisted as JSON, plus the app's well-known directories.

* Config:  ``platformdirs.user_config_dir("Quarry")/settings.json``
* Data:    ``platformdirs.user_data_dir("Quarry")`` (library DB, saved page images)
* Cache:   ``platformdirs.user_cache_dir("Quarry")``
* Models:  ``<data>/models`` (downloaded/bundled OCR models; never fetched implicitly)

Set the ``QUARRY_HOME`` environment variable to put *all* of these under one folder
(portable installs, tests). Loading is forgiving: missing file -> defaults; unknown keys
are preserved and written back (forward compatibility); a value of the wrong type falls
back to that field's default; a corrupt file is renamed to ``settings.json.bak``.
"""

from __future__ import annotations

import contextlib
import json
import os
import tempfile
from dataclasses import MISSING, dataclass, field, fields
from pathlib import Path
from typing import Any

import platformdirs

APP_NAME = "Quarry"
APP_AUTHOR = False  # no vendor folder level on Windows: %APPDATA%\Quarry
SETTINGS_FILE = "settings.json"
LIBRARY_DB = "library.sqlite3"
SETTINGS_VERSION = 1

__all__ = [
    "APP_NAME",
    "Settings",
    "config_dir",
    "data_dir",
    "cache_dir",
    "models_dir",
    "settings_path",
    "library_db_path",
    "load",
    "save",
]


def _home_override() -> Path | None:
    v = os.environ.get("QUARRY_HOME")
    return Path(v).expanduser() if v else None


def _ensure(p: Path) -> Path:
    p.mkdir(parents=True, exist_ok=True)
    return p


def config_dir() -> Path:
    h = _home_override()
    return _ensure(h / "config" if h else Path(platformdirs.user_config_dir(APP_NAME, APP_AUTHOR)))


def data_dir() -> Path:
    h = _home_override()
    return _ensure(h / "data" if h else Path(platformdirs.user_data_dir(APP_NAME, APP_AUTHOR)))


def cache_dir() -> Path:
    h = _home_override()
    return _ensure(h / "cache" if h else Path(platformdirs.user_cache_dir(APP_NAME, APP_AUTHOR)))


def models_dir() -> Path:
    return _ensure(data_dir() / "models")


def settings_path() -> Path:
    return config_dir() / SETTINGS_FILE


def library_db_path() -> Path:
    return data_dir() / LIBRARY_DB


@dataclass(slots=True)
class Settings:
    # OCR
    engine: str = "auto"
    languages: list[str] = field(default_factory=lambda: ["eng"])
    layout: str = "auto"  # PageLayout value
    min_confidence: float = 0.0
    handwriting: bool = False
    dpi: int = 300
    tesseract_cmd: str | None = None  # explicit tesseract binary (overrides auto-detection)
    tessdata_dir: str | None = None  # explicit tessdata folder
    # Pipeline
    pdf_mode: str = "auto"  # PdfMode value
    enhance_preset: str = "auto"  # EnhancePreset value
    detect_tables: bool = True
    extract_entities: bool = True
    save_to_library: bool = True
    # Export
    default_export_format: str = "txt"  # ExportFormat value
    last_export_dir: str | None = None
    # UI
    theme: str = "system"  # system | light | dark
    last_open_dir: str | None = None
    recent_files: list[str] = field(default_factory=list)
    max_recent: int = 15
    window_geometry: str | None = None  # base64 of QWidget.saveGeometry()
    window_state: str | None = None  # base64 of QMainWindow.saveState()
    # Unknown keys from newer versions; round-tripped untouched.
    extra: dict[str, Any] = field(default_factory=dict)

    def add_recent(self, path: str | os.PathLike[str]) -> None:
        p = str(path)
        self.recent_files = [p, *[r for r in self.recent_files if r != p]][: self.max_recent]

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = dict(self.extra)
        for f in fields(self):
            if f.name != "extra":
                v = getattr(self, f.name)
                d[f.name] = list(v) if isinstance(v, list) else v
        d["settings_version"] = SETTINGS_VERSION
        return d

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Settings:
        s = cls()
        known = {f.name: f for f in fields(cls) if f.name != "extra"}
        for key, value in data.items():
            if key == "settings_version":
                continue
            f = known.get(key)
            if f is None:
                s.extra[key] = value
                continue
            default = getattr(s, key)
            if _type_ok(f, default, value):
                setattr(s, key, float(value) if isinstance(default, float) else value)
        return s


def _type_ok(f: Any, default: Any, value: Any) -> bool:
    """Accept ``value`` if it matches the default's type (None allowed for Optional fields)."""
    optional = "None" in str(f.type)
    if value is None:
        return optional
    if isinstance(default, bool) or (default is None and "bool" in str(f.type)):
        return isinstance(value, bool)
    if isinstance(default, float):
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if isinstance(default, int):
        return isinstance(value, int) and not isinstance(value, bool)
    if isinstance(default, list):
        return isinstance(value, list) and all(isinstance(v, str) for v in value)
    if isinstance(default, str) or (default is None and "str" in str(f.type)):
        return isinstance(value, str)
    return f.default is MISSING or isinstance(value, type(default))


def load(path: Path | None = None) -> Settings:
    path = path or settings_path()
    try:
        raw = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return Settings()
    except OSError:
        return Settings()
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError("settings root is not an object")
    except ValueError:
        with contextlib.suppress(OSError):
            path.replace(path.with_name(path.name + ".bak"))
        return Settings()
    return Settings.from_dict(data)


def save(settings: Settings, path: Path | None = None) -> Path:
    """Atomically write settings (temp file + replace). Returns the path written."""
    path = path or settings_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(settings.to_dict(), indent=2, ensure_ascii=False, sort_keys=True)
    fd, tmp = tempfile.mkstemp(prefix=".settings-", suffix=".json", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(payload + "\n")
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return path
