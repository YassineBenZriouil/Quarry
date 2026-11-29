"""Application state shared by every view: settings, theme, services.

UI-only preferences that have no field in :class:`quarry.core.settings.Settings`
live in ``Settings.extra["ui"]`` (round-tripped untouched by the core).
"""

from __future__ import annotations

import contextlib
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtGui import QGuiApplication, QIcon
from PySide6.QtWidgets import QApplication, QWidget

from quarry.core import settings as core_settings
from quarry.core.settings import Settings
from quarry.ui.services import Services
from quarry.ui.theme import apply_theme, current_theme, get_theme, icon

UI_DEFAULTS: dict[str, Any] = {
    "ui_scale": 1.0,
    "reduce_motion": False,
    "parallel_jobs": 1,
    "cache_enabled": True,
    "sidebar_collapsed": False,
    "sidebar_groups_collapsed": [],
    "library_view": "grid",
    "library_sort": "newest",
    "name_template": "{name}",
    "merge_exports": False,
    "open_after_export": True,
    "export_formats": ["txt"],
    "export_options": {},  # {format id: {option key: last-used value}}
    "overlay_visible": True,
    "splitters": {},
    "active_preset": "quick",
}


class AppState(QObject):
    """Owns the Settings object and broadcasts changes."""

    settingChanged = Signal(str)  # key  # noqa: N815
    themeChanged = Signal(str)  # concrete theme name  # noqa: N815
    recentChanged = Signal()  # noqa: N815

    def __init__(self, services: Services, settings_path: Path | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.services = services
        self._path = settings_path
        self.settings: Settings = core_settings.load(settings_path)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(400)
        self._save_timer.timeout.connect(self.save_now)
        app = QGuiApplication.instance()
        if app is not None:
            hints = QGuiApplication.styleHints()
            if hasattr(hints, "colorSchemeChanged"):
                hints.colorSchemeChanged.connect(self._on_system_scheme)

    # -- generic access --------------------------------------------------------------------
    def ui(self, key: str) -> Any:
        store = self.settings.extra.get("ui")
        if isinstance(store, dict) and key in store:
            return store[key]
        default = UI_DEFAULTS.get(key)
        return list(default) if isinstance(default, list) else (
            dict(default) if isinstance(default, dict) else default)

    def set_ui(self, key: str, value: Any) -> None:
        store = self.settings.extra.setdefault("ui", {})
        if not isinstance(store, dict):
            store = {}
            self.settings.extra["ui"] = store
        if store.get(key) == value:
            return
        store[key] = value
        self.schedule_save()
        self.settingChanged.emit(key)

    # Settings.extra keys the *core* reads (canonical location: top level of extra).
    def core_extra(self, key: str, default: Any = None) -> Any:
        """A core-owned ``Settings.extra`` key (e.g. ``allow_model_downloads``, read by
        the TrOCR engine). Falls back to a legacy copy under ``extra["ui"]``."""
        if key in self.settings.extra:
            return self.settings.extra[key]
        store = self.settings.extra.get("ui")
        if isinstance(store, dict) and key in store:
            return store[key]
        return default

    def set_core_extra(self, key: str, value: Any) -> None:
        store = self.settings.extra.get("ui")
        if isinstance(store, dict):
            store.pop(key, None)  # drop the legacy UI-only copy
        if self.settings.extra.get(key) == value:
            return
        self.settings.extra[key] = value
        self.schedule_save()
        self.settingChanged.emit(key)

    def set(self, key: str, value: Any) -> None:
        if getattr(self.settings, key) == value:
            return
        setattr(self.settings, key, value)
        self.schedule_save()
        self.settingChanged.emit(key)

    def schedule_save(self) -> None:
        self._save_timer.start()

    def save_now(self) -> None:
        self._save_timer.stop()
        with contextlib.suppress(OSError):
            core_settings.save(self.settings, self._path)

    # -- recent files -------------------------------------------------------------------------
    def add_recent(self, paths: list[Path]) -> None:
        for p in paths:
            self.settings.add_recent(p)
        self.schedule_save()
        self.recentChanged.emit()

    def clear_recent(self) -> None:
        self.settings.recent_files = []
        self.schedule_save()
        self.recentChanged.emit()

    # -- theme ---------------------------------------------------------------------------------
    def apply_theme(self, theme: str | None = None) -> str:
        if theme is not None and theme != self.settings.theme:
            self.settings.theme = theme
            self.schedule_save()
            self.settingChanged.emit("theme")
        app = QApplication.instance()
        if not isinstance(app, QApplication):
            return current_theme()
        scale = float(self.ui("ui_scale") or 1.0)
        name = apply_theme(app, self.settings.theme, scale)
        from quarry.ui.extra_qss import extra_qss

        app.setStyleSheet(app.styleSheet() + extra_qss(name, scale))
        refresh_icons()
        self.themeChanged.emit(name)
        return name

    def _on_system_scheme(self, *_: object) -> None:
        if self.settings.theme == "system":
            self.apply_theme()

    @property
    def reduce_motion(self) -> bool:
        return bool(self.ui("reduce_motion"))


# --------------------------------------------------------------------------- themed icons


@dataclass
class _IconBinding:
    name: str
    role: str
    size: int
    active_role: str | None
    setter: Callable[[QIcon], None] | None  # None: widget.setIcon


_bindings: weakref.WeakKeyDictionary[QObject, list[_IconBinding]] = weakref.WeakKeyDictionary()


def color(role: str) -> str:
    """Hex colour of a palette role in the current theme."""
    return str(getattr(get_theme(current_theme()).palette, role))


def overlay_palette() -> Any:
    return get_theme(current_theme()).overlay


def themed_icon(name: str, role: str = "text", size: int = 16,
                active_role: str | None = None) -> QIcon:
    return icon(name, color(role), size,
                active_color=color(active_role) if active_role else None)


def bind_icon(widget: QObject, name: str, role: str = "text", size: int = 16,
              active_role: str | None = None,
              setter: Callable[[QIcon], None] | None = None) -> None:
    """Set an icon now and re-tint it whenever the theme changes."""
    if setter is None and not hasattr(widget, "setIcon"):
        raise TypeError("widget has no setIcon; pass setter")
    b = _IconBinding(name, role, size, active_role, setter)
    lst = _bindings.get(widget)
    if lst is None:
        lst = []
        _bindings[widget] = lst
    lst[:] = [x for x in lst if x.setter != setter]
    lst.append(b)
    _apply_binding(widget, b)


def _apply_binding(widget: QObject, b: _IconBinding) -> None:
    ic = themed_icon(b.name, b.role, b.size, b.active_role)
    if b.setter is None:
        widget.setIcon(ic)  # type: ignore[attr-defined]
    else:
        b.setter(ic)


def refresh_icons() -> None:
    for widget, lst in list(_bindings.items()):
        if isinstance(widget, QWidget):
            try:
                widget.objectName()
            except RuntimeError:  # deleted C++ object
                continue
        for b in lst:
            with contextlib.suppress(RuntimeError):
                _apply_binding(widget, b)
