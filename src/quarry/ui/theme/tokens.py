"""Quarry design tokens: the ybz design system, in Python.

Quarry shares its visual language with Life Toolbox (LTB) and FlipClock: the
**ybz design system**. It is Apple-HIG derived, black and white, flat, with depth
from surface luminance steps. The only colour is Apple system red ``#ff3b30``
and it means "error". This module is the single source of truth for every
colour, size and timing in the Quarry UI and mirrors ``docs/brand.md``; if you
change a value here, update the guide and re-run the contrast check there.

The canonical values come from LTB ``src/index.css`` (``--c-*`` tokens) and
``context/design.md``. The ``c_*``-style names (``surface_1``, ``border_in``,
``text_4`` ...) are those tokens one-to-one. The older semantic role names
(``surface``, ``accent``, ``success`` ...) are kept as aliases onto the system so
existing UI code keeps working; see the mapping table in ``docs/brand.md``.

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
    "TextStyle",
    "TEXT_STYLES",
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
    "ERROR_RED",
    "get_theme",
    "blend",
    "ui_font_families",
    "mono_font_families",
]

#: Apple system red. The only hue in the system; used for errors only.
ERROR_RED = "#ff3b30"


def blend(fg: str, bg: str, alpha: float) -> str:
    """``fg`` composited over ``bg`` at ``alpha`` (both ``#RRGGBB``).

    Qt stylesheets have no ``opacity`` for widgets, so the web system's
    "hover = opacity .85, press = opacity .65" is precomputed with this.
    """
    f = [int(fg[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(bg[i : i + 2], 16) for i in (1, 3, 5)]
    mixed = (round(x * alpha + y * (1 - alpha)) for x, y in zip(f, b, strict=True))
    return "#" + "".join(f"{c:02x}" for c in mixed)


# --------------------------------------------------------------------------- #
# Colour
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Palette:
    """Colour tokens. Values are ``#rrggbb`` (``#rrggbbaa`` for ``scrim`` / ``shadow``)."""

    name: ThemeName

    # ---- ybz design system tokens (LTB ``--c-*``) -------------------------
    bg: str  # --c-bg         page ground; also the recessed input / well ground
    surface_1: str  # --c-surface-1  sidebar, status bar, menus, segmented track
    surface_2: str  # --c-surface-2  cards, panels, dialogs
    border_main: str  # --c-border     structural borders (sidebar edge, bars)
    border_sub: str  # --c-border-sub card edges, hairline dividers
    border_in: str  # --c-border-in  input / ghost-button borders
    hover: str  # --c-hover      hover wash (rows, ghost buttons)
    active: str  # --c-active     selected / pressed fill (nav item, tab pill)
    text_1: str  # --c-text-1     headlines, active labels, key values
    text_2: str  # --c-text-2     secondary values
    text_3: str  # --c-text-3     sublabels (decorative only in light: 3.3:1)
    text_4: str  # --c-text-4     labels, metadata, inactive nav
    text_5: str  # --c-text-5     ghost icons (decorative only in light: 3.0:1)
    text_6: str  # --c-text-6     placeholder / disabled (exempt)
    btn_bg: str  # --c-btn-bg     primary button fill
    btn_text: str  # --c-btn-text   primary button label
    error: str  # --c-error      #ff3b30, errors only

    # ---- Derived (Qt has no opacity; see :func:`blend`) -------------------
    btn_hover: str  # btn_bg at .85 over surface_2
    btn_pressed: str  # btn_bg at .65 over surface_2
    error_text: str  # error *copy*: red where it passes 4.5:1 (dark), text_1 in light
    selection: str  # text selection / highlighted rows in text widgets
    selection_text: str
    scrim: str  # modal backdrop, #rrggbbaa (--c-scrim)
    shadow: str  # always transparent: the system has no shadows

    # ---- Legacy role aliases (kept so UI code keeps working) --------------
    surface: str  # = surface_2
    surface_alt: str  # = surface_1
    surface_raised: str  # = surface_2 (menus use surface_1 in QSS)
    surface_sunken: str  # = bg (recessed wells)
    border: str  # = border_main
    border_strong: str  # = border_in
    text: str  # = text_1
    text_muted: str  # = text_4
    text_disabled: str  # = text_6
    accent: str  # = text_1   (the "accent" is monochrome)
    accent_hover: str  # = btn_hover
    accent_pressed: str  # = btn_pressed
    accent_text: str  # = btn_text
    accent_subtle: str  # = active
    success: str  # = text_2   neutral grey, never green
    success_subtle: str  # = hover
    warning: str  # = text_1   strongest neutral (QSS adds weight 600)
    warning_subtle: str  # = active
    danger: str  # = error
    danger_hover: str  # = hover (danger buttons are bordered, never filled)
    danger_text: str  # = error_text
    danger_subtle: str  # = hover
    info: str  # = text_4
    info_subtle: str  # = hover
    focus_ring: str  # = text_1
    pressed: str  # = active

    def as_dict(self) -> dict[str, str]:
        return asdict(self)


def _palette(name: ThemeName, t: dict[str, str], *, selection: str, error_text: str) -> Palette:
    return Palette(
        name=name,
        **t,
        btn_hover=blend(t["btn_bg"], t["surface_2"], 0.85),
        btn_pressed=blend(t["btn_bg"], t["surface_2"], 0.65),
        error_text=error_text,
        selection=selection,
        selection_text=t["text_1"],
        scrim="#00000099" if name == "dark" else "#00000040",
        shadow="#00000000",
        surface=t["surface_2"],
        surface_alt=t["surface_1"],
        surface_raised=t["surface_2"],
        surface_sunken=t["bg"],
        border=t["border_main"],
        border_strong=t["border_in"],
        text=t["text_1"],
        text_muted=t["text_4"],
        text_disabled=t["text_6"],
        accent=t["text_1"],
        accent_hover=blend(t["btn_bg"], t["surface_2"], 0.85),
        accent_pressed=blend(t["btn_bg"], t["surface_2"], 0.65),
        accent_text=t["btn_text"],
        accent_subtle=t["active"],
        success=t["text_2"],
        success_subtle=t["hover"],
        warning=t["text_1"],
        warning_subtle=t["active"],
        danger=t["error"],
        danger_hover=t["hover"],
        danger_text=error_text,
        danger_subtle=t["hover"],
        info=t["text_4"],
        info_subtle=t["hover"],
        focus_ring=t["text_1"],
        pressed=t["active"],
    )


_DARK_TOKENS = {
    "bg": "#000000",
    "surface_1": "#0a0a0a",
    "surface_2": "#111111",
    "border_main": "#1a1a1a",
    "border_sub": "#1e1e1e",
    "border_in": "#2a2a2a",
    "hover": "#141414",
    "active": "#1a1a1a",
    "text_1": "#ffffff",
    "text_2": "#c7c7c7",
    "text_3": "#999999",
    "text_4": "#8a8a8a",
    "text_5": "#6e6e6e",
    "text_6": "#4a4a4a",
    "btn_bg": "#ffffff",
    "btn_text": "#000000",
    "error": ERROR_RED,
}

_LIGHT_TOKENS = {
    "bg": "#f5f5f7",
    "surface_1": "#ffffff",
    "surface_2": "#fafafa",
    "border_main": "#d5d5d5",
    "border_sub": "#e5e5e5",
    "border_in": "#c7c7c7",
    "hover": "#f0f0f2",
    "active": "#e8e8ed",
    "text_1": "#1d1d1f",
    "text_2": "#555555",
    "text_3": "#888888",
    "text_4": "#6e6e73",
    "text_5": "#8e8e93",
    "text_6": "#aeaeb2",
    "btn_bg": "#1d1d1f",
    "btn_text": "#ffffff",
    "error": ERROR_RED,
}

DARK = _palette("dark", _DARK_TOKENS, selection="#4a4a4a", error_text=ERROR_RED)
LIGHT = _palette("light", _LIGHT_TOKENS, selection="#c7c7c7", error_text="#1d1d1f")


@dataclass(frozen=True)
class OverlayPalette:
    """Colours for OCR boxes drawn over page images.

    The overlay is drawn on the *document*, which is almost always light
    paper, not on the UI ground, so the ink is the same in both themes: the
    light theme's greys. Confidence is told apart by stroke style first
    (solid / dashed / dotted for high / medium / low, drawn by the page canvas)
    and grey level second. Low confidence is the one place the overlay uses
    ``#ff3b30``: a low-confidence word is a probable misread the user should
    correct, the same "this value is wrong, fix it" signal the system reserves
    red for. It is never shown by colour alone (dotted stroke + tooltip).

    Fills reuse the stroke colour at ``fill_alpha`` / ``hover_fill_alpha``
    (0-255). ``selected`` is the 2 px selection stroke; the selection and
    find-highlight fill is ``text_1`` at ``selection_fill_alpha`` (the canvas
    uses ``block_title`` + ``hover_fill_alpha`` for it, which is the same ink).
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
    fill_alpha: int = 20  # ~8 %: enough to see the box, never greys out the word
    hover_fill_alpha: int = 46  # ~18 %
    selection_fill_alpha: int = 46  # text_1 at ~18 %

    def as_dict(self) -> dict[str, object]:
        return asdict(self)


_OVERLAY = {
    "conf_high": "#1d1d1f",  # text_1 (light)  solid
    "conf_medium": "#6e6e73",  # text_4 (light)  dashed 4/3
    "conf_low": ERROR_RED,  # error           dotted 1/3
    "block_text": "#6e6e73",  # text_4
    "block_title": "#1d1d1f",  # text_1 (also the find-highlight fill)
    "block_table": "#555555",  # text_2
    "block_figure": "#8e8e93",  # text_5
    "block_list": "#6e6e73",  # text_4
    "block_handwriting": "#555555",  # text_2
    "selected": "#1d1d1f",  # text_1
}

LIGHT_OVERLAY = OverlayPalette(**_OVERLAY)
DARK_OVERLAY = OverlayPalette(**_OVERLAY)


# --------------------------------------------------------------------------- #
# Typography
# --------------------------------------------------------------------------- #

_UI_FONTS = {
    # .AppleSystemUIFont is SF Pro with automatic Text/Display optical sizes.
    "darwin": [".AppleSystemUIFont", "SF Pro Text", "SF Pro", "Helvetica Neue"],
    "win32": ["Segoe UI Variable", "Segoe UI Variable Text", "Segoe UI"],
    "linux": ["Helvetica Neue", "Noto Sans", "Cantarell", "Ubuntu", "DejaVu Sans"],
}
_MONO_FONTS = {
    "darwin": ["SF Mono", "Menlo"],
    "win32": ["Cascadia Mono", "Consolas"],
    "linux": ["Noto Sans Mono", "DejaVu Sans Mono", "Liberation Mono"],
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
    """Type scale in logical px (multiplied by the UI scale factor).

    The web scale uses rem fractions (11.2, 12.8, 14.4, 25.6 px); Qt pixel
    sizes are integers, so they round to 11, 13, 14 and 26.
    """

    label: int = 11  # uppercase micro-labels, +0.12em, 500 / 600
    caption: int = 12  # badges, meta, status bar
    small: int = 12  # tooltips, ghost sm buttons, code
    body: int = 13  # default UI text, nav items, tabs (12.8)
    value: int = 14  # result values (14.4)
    body_large: int = 14  # extracted text (mono)
    button: int = 14  # button labels, 600, -0.01em
    input: int = 16  # text inputs
    title: int = 16  # card / dialog-section titles, 600, -0.01em
    heading: int = 24  # dialog titles, 700, -0.04em (FlipClock 1.5rem)
    display: int = 26  # key output values, 700, -0.03em (25.6)
    headline: int = 32  # page headline, 700, -0.04em
    weight_regular: int = 400
    weight_medium: int = 500
    weight_semibold: int = 600
    weight_bold: int = 700
    line_height: float = 1.5  # multi-line body copy
    line_height_mono: float = 1.6  # extracted text (LTB textarea 1.6)


TYPOGRAPHY = Typography()


@dataclass(frozen=True)
class TextStyle:
    """Font treatment QSS can't express (tracking, capitalisation).

    ``apply_theme`` installs a filter that applies these to ``QLabel`` with the
    matching ``textStyle`` and to table headers.
    """

    size: int
    tracking_em: float = 0.0
    uppercase: bool = False


TEXT_STYLES: dict[str, TextStyle] = {
    "headline": TextStyle(TYPOGRAPHY.headline, -0.04),
    "heading": TextStyle(TYPOGRAPHY.heading, -0.04),
    "display": TextStyle(TYPOGRAPHY.display, -0.03),
    "title": TextStyle(TYPOGRAPHY.title, -0.01),
    "label": TextStyle(TYPOGRAPHY.label, 0.12, True),
    "overline": TextStyle(TYPOGRAPHY.label, 0.12, True),
    "header": TextStyle(TYPOGRAPHY.label, 0.12, True),  # QHeaderView sections
}


# --------------------------------------------------------------------------- #
# Space, shape, depth, motion
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class Spacing:
    """4 / 8 px grid (LTB ``space-1`` … ``space-12``)."""

    none: int = 0
    xxs: int = 2  # gap between nav rows
    xs: int = 4  # space-1: icon-to-label micro gap
    sm: int = 8  # space-2: tight internal padding
    md: int = 12  # space-3: gap between rows
    lg: int = 16  # space-4: standard padding
    xl: int = 24  # space-6: card padding, section gaps
    xxl: int = 32  # space-8: panel top padding
    xxxl: int = 40  # space-10: panel horizontal padding
    section: int = 48  # space-12: page rhythm / panel top
    page: int = 40  # panel horizontal padding

    card_padding: int = 24
    panel_padding_top: int = 48
    panel_padding_x: int = 40
    panel_max_width: int = 400  # narrow content column (560 for wide)
    panel_max_width_wide: int = 560

    control_height: int = 40  # inputs, combos, buttons
    control_height_sm: int = 32  # small / ghost buttons
    control_height_lg: int = 44  # touch-size buttons
    tool_button: int = 32  # icon-only tool buttons (square)
    nav_item_height: int = 36  # sidebar rows
    sidebar_width: int = 200
    toolbar_height: int = 48


@dataclass(frozen=True)
class Radius:
    sm: int = 6  # chips, kbd, checkbox (small elements 4-6)
    tab: int = 8  # tab items, nav rows, menu items
    md: int = 10  # inputs, buttons, segmented track, menus
    lg: int = 16  # cards, panels, dialogs
    xl: int = 16  # command palette, drop zone (never above 16)
    pill: int = 999


@dataclass(frozen=True)
class Shadow:
    blur: int
    offset_y: int
    alpha: float  # multiplied into the palette's shadow colour


def _flat() -> Shadow:
    return Shadow(0, 0, 0.0)


@dataclass(frozen=True)
class Elevation:
    """The system has no shadows: depth comes from surface luminance steps.

    Every level is flat (alpha 0) so existing ``apply_shadow`` calls draw
    nothing. Floating things (menus, popovers, palette) are separated by a
    1 px ``border`` and, for modals, the scrim.
    """

    level0: Shadow = field(default_factory=_flat)
    level1: Shadow = field(default_factory=_flat)
    level2: Shadow = field(default_factory=_flat)
    level3: Shadow = field(default_factory=_flat)


@dataclass(frozen=True)
class Motion:
    """Durations in ms (all ≤ 300); easings are ``QEasingCurve.Type`` names.

    No bounce, no spring, no entrance animations: content appears.
    """

    instant: int = 150  # button hover / colour changes (LTB 150 ms)
    fast: int = 150  # toggles, chevrons
    base: int = 200  # focus border, tab pill, sidebar collapse
    slow: int = 250  # dialog / scrim fade (FlipClock 250 ms)
    shake: int = 250  # error shake, linear, two oscillations
    shake_distance: int = 5  # ± px
    progress_pulse: int = 1200  # indeterminate progress slide
    ease_out: str = "OutCubic"  # entering
    ease_in: str = "InCubic"  # leaving
    ease_in_out: str = "InOutCubic"  # moving / resizing
    ease_linear: str = "Linear"  # progress, shake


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
