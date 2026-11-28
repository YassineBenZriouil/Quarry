"""Quarry theme: design tokens, Qt stylesheet, palette and icons.

Typical use::

    from quarry.ui.theme import apply_theme, icon
    apply_theme(app, "system")            # or "light" / "dark"
    button.setIcon(icon("import"))
    button.setProperty("variant", "primary")

``tokens`` and ``qss`` are importable without a display; ``icons`` and
``palette`` import PySide6 and are loaded lazily on first attribute access.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from .qss import STYLE_HOOKS, build_stylesheet
from .tokens import (
    DARK,
    DARK_OVERLAY,
    LIGHT,
    LIGHT_OVERLAY,
    MOTION,
    RADIUS,
    SPACING,
    TYPOGRAPHY,
    Theme,
    get_theme,
)

__all__ = [
    "build_stylesheet",
    "STYLE_HOOKS",
    "get_theme",
    "Theme",
    "LIGHT",
    "DARK",
    "LIGHT_OVERLAY",
    "DARK_OVERLAY",
    "TYPOGRAPHY",
    "SPACING",
    "RADIUS",
    "MOTION",
    # lazy (Qt)
    "apply_theme",
    "system_prefers_dark",
    "resolve_theme",
    "current_theme",
    "restyle",
    "ui_font",
    "mono_font",
    "icon",
    "pixmap",
    "icon_names",
    "assets_dir",
    "brand_dir",
    "build_palette",
]

_LAZY = {
    "apply_theme": "palette",
    "system_prefers_dark": "palette",
    "resolve_theme": "palette",
    "current_theme": "palette",
    "restyle": "palette",
    "ui_font": "palette",
    "mono_font": "palette",
    "build_palette": "palette",
    "icon": "icons",
    "pixmap": "icons",
    "icon_names": "icons",
    "assets_dir": "icons",
    "brand_dir": "icons",
}

if TYPE_CHECKING:  # pragma: no cover
    from .icons import assets_dir, brand_dir, icon, icon_names, pixmap
    from .palette import (
        apply_theme,
        build_palette,
        current_theme,
        mono_font,
        resolve_theme,
        restyle,
        system_prefers_dark,
        ui_font,
    )


def __getattr__(name: str) -> Any:
    mod = _LAZY.get(name)
    if mod is None:
        raise AttributeError(name)
    from importlib import import_module

    return getattr(import_module(f"{__name__}.{mod}"), name)
