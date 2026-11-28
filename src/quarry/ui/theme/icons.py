"""Tintable SVG icons.

Icons live in ``assets/icons/*.svg`` and are drawn with ``currentColor``.
:func:`icon` substitutes a concrete colour and renders the SVG into a
:class:`QIcon` with crisp pixmaps for normal, disabled and active modes.

Asset lookup order (first hit wins):

1. ``$QUARRY_ASSETS_DIR`` (explicit override, useful for tests)
2. ``sys._MEIPASS/assets`` (PyInstaller one-file / one-dir bundles)
3. ``<package>/assets`` (assets shipped inside the wheel)
4. ``<repo>/assets`` (src-layout development checkout)
"""

from __future__ import annotations

import os
import sys
from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

__all__ = [
    "assets_dir",
    "icons_dir",
    "brand_dir",
    "icon_path",
    "icon_names",
    "icon",
    "pixmap",
    "svg_markup",
    "set_default_icon_color",
    "ALIASES",
]

#: Friendly alternative names accepted by :func:`icon`.
ALIASES: dict[str, str] = {
    "cancel": "stop",
    "language": "globe",
    "pen": "handwriting",
    "sidebar": "sidebar-toggle",
    "start": "play",
    "delete": "trash",
    "plus": "add",
    "x": "close",
    "contrast": "enhance",
    "spreadsheet": "xlsx",
    "excel": "xlsx",
    "document": "file",
    "grip": "drag-handle",
    "ellipsis": "more",
    "success": "check",
    "danger": "error",
}

_default_color: str | None = None


def _candidate_roots() -> list[Path]:
    roots: list[Path] = []
    env = os.environ.get("QUARRY_ASSETS_DIR")
    if env:
        roots.append(Path(env))
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        roots.append(Path(meipass) / "assets")
        roots.append(Path(meipass) / "quarry" / "assets")
    here = Path(__file__).resolve()
    pkg = here.parents[2]  # .../quarry
    roots.append(pkg / "assets")
    # src/quarry/ui/theme/icons.py -> parents[4] is the repo root
    if len(here.parents) > 4:
        roots.append(here.parents[4] / "assets")
    return roots


@lru_cache(maxsize=1)
def assets_dir() -> Path:
    """Directory containing ``icons/`` and ``brand/``."""
    for root in _candidate_roots():
        if (root / "icons").is_dir():
            return root
    raise FileNotFoundError(
        "Quarry assets not found. Looked in: " + ", ".join(str(p) for p in _candidate_roots())
    )


def icons_dir() -> Path:
    return assets_dir() / "icons"


def brand_dir() -> Path:
    return assets_dir() / "brand"


def icon_names() -> list[str]:
    """All available icon names (without aliases), sorted."""
    return sorted(p.stem for p in icons_dir().glob("*.svg"))


def icon_path(name: str) -> Path:
    name = ALIASES.get(name, name)
    path = icons_dir() / f"{name}.svg"
    if not path.is_file():
        raise KeyError(f"Unknown icon {name!r}")
    return path


@lru_cache(maxsize=256)
def _raw_svg(name: str) -> str:
    return icon_path(name).read_text(encoding="utf-8")


def svg_markup(name: str, color: str) -> str:
    """SVG source of ``name`` with ``currentColor`` replaced by ``color``."""
    return _raw_svg(name).replace("currentColor", QColor(color).name())


def set_default_icon_color(color: str | None) -> None:
    """Colour used when :func:`icon` is called without ``color``.

    :func:`quarry.ui.theme.palette.apply_theme` sets this to the theme's
    text colour. Clears the render cache.
    """
    global _default_color
    _default_color = color
    _render.cache_clear()
    _icon_cached.cache_clear()


def _resolve_color(color: str | QColor | None) -> str:
    if color is None:
        if _default_color:
            return _default_color
        app = QGuiApplication.instance()
        if app is not None:
            return QGuiApplication.palette().windowText().color().name()
        return "#1F1C18"
    return QColor(color).name(QColor.NameFormat.HexArgb)


def _dpr() -> float:
    app = QGuiApplication.instance()
    if app is None:
        return 1.0
    screen = QGuiApplication.primaryScreen()
    return max(1.0, screen.devicePixelRatio() if screen else 1.0)


@lru_cache(maxsize=1024)
def _render(name: str, color: str, size: int, dpr: float, opacity: float) -> QPixmap:
    c = QColor(color)
    alpha = c.alphaF() * opacity
    markup = svg_markup(name, c.name()).encode("utf-8")
    renderer = QSvgRenderer(QByteArray(markup))
    px = QPixmap(QSize(round(size * dpr), round(size * dpr)))
    px.fill(Qt.GlobalColor.transparent)
    painter = QPainter(px)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setOpacity(alpha)
    renderer.render(painter, QRectF(0, 0, px.width(), px.height()))
    painter.end()
    px.setDevicePixelRatio(dpr)
    return px


def pixmap(name: str, color: str | QColor | None = None, size: int = 24) -> QPixmap:
    """Render a single tinted pixmap at the current device pixel ratio."""
    return _render(ALIASES.get(name, name), _resolve_color(color), size, _dpr(), 1.0)


@lru_cache(maxsize=512)
def _icon_cached(name: str, color: str, size: int, active: str | None) -> QIcon:
    dpr = _dpr()
    ic = QIcon()
    for scale in sorted({1.0, 2.0, dpr}):
        ic.addPixmap(_render(name, color, size, scale, 1.0), QIcon.Mode.Normal, QIcon.State.Off)
        ic.addPixmap(_render(name, color, size, scale, 0.38), QIcon.Mode.Disabled, QIcon.State.Off)
        if active:
            ic.addPixmap(
                _render(name, active, size, scale, 1.0), QIcon.Mode.Active, QIcon.State.Off
            )
            ic.addPixmap(
                _render(name, active, size, scale, 1.0), QIcon.Mode.Selected, QIcon.State.Off
            )
    return ic


def icon(
    name: str,
    color: str | QColor | None = None,
    size: int = 24,
    *,
    active_color: str | QColor | None = None,
) -> QIcon:
    """Return a :class:`QIcon` for ``name`` tinted with ``color``.

    ``color`` defaults to the current theme's text colour. ``active_color``
    (optional) is used for the Active/Selected icon modes, e.g. the accent
    colour for a selected sidebar item. Disabled mode is rendered at 38 %
    opacity automatically.
    """
    resolved = ALIASES.get(name, name)
    icon_path(resolved)  # raise early for unknown names
    active = _resolve_color(active_color) if active_color is not None else None
    return _icon_cached(resolved, _resolve_color(color), int(size), active)
