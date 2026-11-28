"""Quarry design tokens.

This module is the single source of truth for every colour, size and timing
used by the Quarry UI. It mirrors ``docs/brand.md`` exactly; if you change a
value here, update the guide (and re-run the contrast check listed there).

The module is deliberately free of Qt imports so it can be used by build
scripts, tests and documentation tooling without a GUI stack.
"""

from __future__ import annotations

import sys
from dataclasses import asdict, dataclass, field
from typing import Literal

ThemeName = Literal["light", "dark"]

__all__ = [
    "ThemeName",
    "Palette",
    "OverlayPalette",
    "Typography",
    "Spacing",
    "Radius",
    "Elevation",
    "Motion",
    "Theme",
    "LIGHT",
    "DARK",
    "LIGHT_OVERLAY",
    "DARK_OVERLAY",
    "TYPOGRAPHY",
    "SPACING",
    "RADIUS",
    "ELEVATION",
    "MOTION",
    "THEMES",
    "get_theme",
    "ui_font_families",
    "mono_font_families",
]


# --------------------------------------------------------------------------- #
# Colour
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Palette:
    """Semantic colour roles. All values are ``#RRGGBB``."""

    name: ThemeName

    # Grounds — the strata, from deepest to highest.
    bg: str  # window / content ground
    surface: str  # panels, cards, list backgrounds
    surface_alt: str  # sidebar, toolbars, table header
    surface_raised: str  # menus, popovers, dialogs, inputs
    surface_sunken: str  # wells: text editors, image canvas

    # Lines
    border: str  # dividers, card outlines (decorative)
    border_strong: str  # control boundaries — >= 3:1 vs. surfaces

    # Text
    text: str
    text_muted: str  # secondary text — AA on every ground
    text_disabled: str  # disabled only (exempt from contrast rules)

    # Brand accent — "Oxide"
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_text: str  # text/icons placed on accent fills
    accent_subtle: str  # tinted ground for selected nav items, chips

    # Status
    success: str
    success_subtle: str
    warning: str
    warning_subtle: str
    danger: str
    danger_hover: str
    danger_text: str  # text on danger fills
    danger_subtle: str
    info: str
    info_subtle: str

    # Interaction
    focus_ring: str
    selection: str  # text / row selection ground
    selection_text: str
    hover: str  # neutral hover wash for rows / ghost buttons
    pressed: str  # neutral pressed wash
    scrim: str  # modal backdrop, #RRGGBBAA
    shadow: str  # drop-shadow colour, #RRGGBBAA

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


LIGHT = Palette(
    name="light",
    bg="#F4F2EE",
    surface="#FBFAF8",
    surface_alt="#ECE9E3",
    surface_raised="#FFFFFF",
    surface_sunken="#EFECE6",
    border="#DDD8CF",
    border_strong="#8F877B",
    text="#1F1C18",
    text_muted="#5E584F",
    text_disabled="#A8A196",
    accent="#A3471A",
    accent_hover="#8C3C15",
    accent_pressed="#743110",
    accent_text="#FFFFFF",
    accent_subtle="#F5E6DC",
    success="#2E6B3A",
    success_subtle="#E4EFE5",
    warning="#875800",
    warning_subtle="#F6EBD3",
    danger="#B02A20",
    danger_hover="#952219",
    danger_text="#FFFFFF",
    danger_subtle="#F8E1DE",
    info="#2A5B88",
    info_subtle="#E0EAF4",
    focus_ring="#A3471A",
    selection="#F0DCCD",
    selection_text="#1F1C18",
    hover="#E6E2DB",
    pressed="#DCD7CE",
    scrim="#1F1C1866",
    shadow="#1F1C1826",
)

DARK = Palette(
    name="dark",
    bg="#161513",
    surface="#1C1B18",
    surface_alt="#121110",
    surface_raised="#262420",
    surface_sunken="#11100E",
    border="#34312C",
    border_strong="#7A7368",
    text="#ECE8E1",
    text_muted="#A49D92",
    text_disabled="#5F5A52",
    accent="#E08A52",
    accent_hover="#EBA06F",
    accent_pressed="#D07740",
    accent_text="#1A0E06",
    accent_subtle="#33231A",
    success="#6DC287",
    success_subtle="#1D2B20",
    warning="#E2B445",
    warning_subtle="#2E2614",
    danger="#F07C70",
    danger_hover="#F59489",
    danger_text="#1A0806",
    danger_subtle="#341C19",
    info="#80B3E6",
    info_subtle="#18242F",
    focus_ring="#E08A52",
    selection="#4B3022",
    selection_text="#ECE8E1",
    hover="#2A2824",
    pressed="#33302B",
    scrim="#000000A6",
    shadow="#00000080",
)


@dataclass(frozen=True)
class OverlayPalette:
    """Colours for OCR bounding boxes drawn over page images.

    Strokes are opaque; fills use the same hue at ``fill_alpha`` (0-255).
    Confidence colours are chosen to stay distinguishable for the common
    colour-vision deficiencies when combined with the stroke *style* rule in
    the brand guide (solid / dashed / dotted for high / medium / low).
    """

    conf_high: str
    conf_medium: str
    conf_low: str
    block_text: str
    block_title: str
    block_table: str
    block_figure: str
    block_list: str
    block_handwriting: str
    selected: str
    stroke_width: float = 1.5
    fill_alpha: int = 38  # ~15 %
    hover_fill_alpha: int = 64  # ~25 %

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


LIGHT_OVERLAY = OverlayPalette(
    conf_high="#2E7D4F",
    conf_medium="#B07A00",
    conf_low="#C2362B",
    block_text="#2F6FB0",
    block_title="#A3471A",
    block_table="#7A5AA8",
    block_figure="#2D8A86",
    block_list="#6B7A2E",
    block_handwriting="#B8457A",
    selected="#1F1C18",
)

DARK_OVERLAY = OverlayPalette(
    conf_high="#5FCB8A",
    conf_medium="#F0C04A",
    conf_low="#FF7A6E",
    block_text="#6FAEF0",
    block_title="#F09A62",
    block_table="#B497E6",
    block_figure="#5CC9C2",
    block_list="#B6C75A",
    block_handwriting="#F08BB8",
    selected="#FFFFFF",
)


# --------------------------------------------------------------------------- #
# Typography
# --------------------------------------------------------------------------- #

_UI_FONTS = {
    "darwin": ["SF Pro Text", ".AppleSystemUIFont", "Helvetica Neue"],
    "win32": ["Segoe UI Variable Text", "Segoe UI Variable", "Segoe UI"],
    "linux": ["Inter", "Noto Sans", "Cantarell", "DejaVu Sans"],
}
_MONO_FONTS = {
    "darwin": ["SF Mono", "Menlo"],
    "win32": ["Cascadia Mono", "Consolas"],
    "linux": ["JetBrains Mono", "Noto Sans Mono", "DejaVu Sans Mono"],
}


def _platform_key(platform: str | None = None) -> str:
    p = platform or sys.platform
    if p.startswith("darwin"):
        return "darwin"
    if p.startswith("win"):
        return "win32"
    return "linux"


def ui_font_families(platform: str | None = None) -> list[str]:
    """Ordered UI font fallbacks for the given (or current) platform."""
    return list(_UI_FONTS[_platform_key(platform)]) + ["sans-serif"]


def mono_font_families(platform: str | None = None) -> list[str]:
    """Ordered monospace fallbacks for extracted text and code."""
    return list(_MONO_FONTS[_platform_key(platform)]) + ["monospace"]


@dataclass(frozen=True)
class Typography:
    """Type scale in logical pixels (multiplied by the UI scale factor)."""

    caption: int = 11  # badges, table meta, status bar
    small: int = 12  # secondary labels, tooltips
    body: int = 13  # default UI text
    body_large: int = 14  # extracted-text reading size (mono)
    title: int = 15  # card / panel titles
    heading: int = 20  # page headings
    display: int = 26  # empty states, onboarding
    weight_regular: int = 400
    weight_medium: int = 500
    weight_semibold: int = 600
    line_height: float = 1.45  # body copy
    line_height_mono: float = 1.55  # extracted text


TYPOGRAPHY = Typography()


# --------------------------------------------------------------------------- #
# Space, shape, depth, motion
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Spacing:
    """4-px based spacing scale."""

    none: int = 0
    xxs: int = 2
    xs: int = 4
    sm: int = 6
    md: int = 8
    lg: int = 12
    xl: int = 16
    xxl: int = 20
    xxxl: int = 24
    section: int = 32
    page: int = 40

    control_height: int = 32  # buttons, inputs, combos
    control_height_sm: int = 26
    control_height_lg: int = 40
    nav_item_height: int = 36  # sidebar / settings nav rows
    sidebar_width: int = 232
    toolbar_height: int = 44


@dataclass(frozen=True)
class Radius:
    sm: int = 4  # checkboxes, chips, scrollbar handle
    md: int = 6  # buttons, inputs
    lg: int = 8  # cards, menus
    xl: int = 12  # dialogs, dropzone
    pill: int = 999


@dataclass(frozen=True)
class Shadow:
    blur: int
    offset_y: int
    alpha: float  # multiplied into the palette's shadow colour


@dataclass(frozen=True)
class Elevation:
    """Qt stylesheets cannot draw shadows; apply with QGraphicsDropShadowEffect.

    Level 0 is flat (separated by borders only), which is the default for
    almost everything. Shadows are reserved for things that float.
    """

    level0: Shadow = field(default_factory=lambda: Shadow(0, 0, 0.0))
    level1: Shadow = field(default_factory=lambda: Shadow(8, 1, 0.6))  # cards on hover, toasts
    level2: Shadow = field(default_factory=lambda: Shadow(18, 4, 0.8))  # menus, popovers
    level3: Shadow = field(default_factory=lambda: Shadow(32, 10, 1.0))  # dialogs


@dataclass(frozen=True)
class Motion:
    """Durations in ms; easings are ``QEasingCurve.Type`` member names."""

    instant: int = 80  # hover / press colour changes
    fast: int = 140  # toggles, checkmarks, chevrons
    base: int = 200  # panels sliding, list item insert
    slow: int = 280  # dialogs, page transitions
    progress_pulse: int = 1400  # indeterminate progress sweep
    ease_out: str = "OutCubic"  # entering
    ease_in: str = "InCubic"  # leaving
    ease_in_out: str = "InOutCubic"  # moving / resizing
    ease_linear: str = "Linear"  # progress only


SPACING = Spacing()
RADIUS = Radius()
ELEVATION = Elevation()
MOTION = Motion()


@dataclass(frozen=True)
class Theme:
    palette: Palette
    overlay: OverlayPalette
    typography: Typography = TYPOGRAPHY
    spacing: Spacing = SPACING
    radius: Radius = RADIUS
    elevation: Elevation = ELEVATION
    motion: Motion = MOTION

    @property
    def name(self) -> ThemeName:
        return self.palette.name

    @property
    def is_dark(self) -> bool:
        return self.palette.name == "dark"


THEMES: dict[str, Theme] = {
    "light": Theme(LIGHT, LIGHT_OVERLAY),
    "dark": Theme(DARK, DARK_OVERLAY),
}


def get_theme(name: str) -> Theme:
    """Return the :class:`Theme` for ``"light"`` or ``"dark"``."""
    try:
        return THEMES[name]
    except KeyError:  # pragma: no cover - defensive
        raise ValueError(f"Unknown theme {name!r}; expected 'light' or 'dark'") from None
