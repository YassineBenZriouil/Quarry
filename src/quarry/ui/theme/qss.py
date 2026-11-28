"""Qt stylesheet for Quarry: the ybz design system expressed as QSS.

``build_stylesheet(theme, scale)`` returns one complete stylesheet built from
:mod:`quarry.ui.theme.tokens`. Widgets opt into variants with dynamic
properties; see ``STYLE_HOOKS`` below (and ``docs/brand.md``) for the full
list. After changing a dynamic property at runtime call
:func:`quarry.ui.theme.palette.restyle` so Qt re-evaluates the selectors.

What QSS can't do is handled elsewhere:

* tracking (letter-spacing) and uppercase labels: ``palette._Typesetter``
  applies :data:`tokens.TEXT_STYLES` to ``QLabel[textStyle]`` and headers;
* opacity hover / press on the primary button: precomputed colours
  (``Palette.btn_hover`` / ``btn_pressed``);
* shadows: none, by design.

Keyboard focus is a 2 px ``text_1`` ring. Qt has no ``:focus-visible``; give
buttons and tool buttons ``Qt.FocusPolicy.TabFocus`` so a mouse click
doesn't leave a ring behind. Text inputs show focus the system way: the
1 px border turns ``text_1``.
"""

from __future__ import annotations

import hashlib
import tempfile
from functools import lru_cache
from pathlib import Path

from .tokens import (
    RADIUS,
    SPACING,
    TYPOGRAPHY,
    Palette,
    get_theme,
    mono_font_families,
    ui_font_families,
)

__all__ = ["build_stylesheet", "STYLE_HOOKS", "indicator_dir", "scrim_color"]

#: Dynamic properties / values understood by the stylesheet.
STYLE_HOOKS: dict[str, dict[str, tuple[str, ...]]] = {
    "QPushButton": {
        # secondary = default (LTB ghost-bordered button)
        "variant": ("primary", "secondary", "ghost", "danger"),
        # Not "size": QWidget already has a built-in ``size`` property, so a
        # [size="sm"] selector would never match.
        "btnSize": ("sm", "lg"),
        "iconOnly": ("true",),
        "role": ("nav",),
    },
    "QToolButton": {
        "variant": ("primary", "secondary", "ghost", "danger"),
        "btnSize": ("sm", "lg"),
        "role": ("nav",),
    },
    "QFrame / QWidget": {
        "role": (
            "card",
            "dropzone",
            "sidebar",
            "toolbar",
            "panel",
            "inspector",
            "canvas",
            "well",
            "statusbar",
            "divider",
        ),
        "active": ("true",),  # dropzone drag-over
        "interactive": ("true",),  # card hover state
        "selected": ("true",),  # card selected state
    },
    "QLabel": {
        "textStyle": (
            "headline",
            "display",
            "heading",
            "title",
            "value",
            "body",
            "muted",
            "caption",
            "label",
            "overline",
            "mono",
        ),
        "tone": ("accent", "success", "warning", "danger", "info", "muted"),
        "role": ("badge", "kbd"),
    },
    "QLineEdit": {"role": ("search",), "invalid": ("true",)},
    "QTextEdit / QPlainTextEdit": {"role": ("extracted", "code"), "invalid": ("true",)},
    "QProgressBar": {"tone": ("success", "warning", "danger"), "barSize": ("lg",)},
    "QTabBar / QTabWidget": {"variant": ("segmented",)},
    "QListView / QListWidget": {"role": ("nav",)},
}

# --------------------------------------------------------------------------- #
# Indicator images (checkmarks, arrows) — QSS needs real files.
# --------------------------------------------------------------------------- #

_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="{s}" height="{s}" viewBox="0 0 24 24" '
    'fill="none" stroke="{c}" stroke-width="{w}" '
    'stroke-linecap="round" stroke-linejoin="round">{body}</svg>'
)
_GLYPHS = {
    "check": ("m6 12.5 4 4L18 8", 2.5),
    "dash": ("M7 12h10", 2.5),
    "chevron-down": ("M6 9l6 6 6-6", 2.0),
    "chevron-up": ("M6 15l6-6 6 6", 2.0),
    "chevron-right": ("M9 6l6 6-6 6", 2.0),
    "close": ("m7 7 10 10M17 7 7 17", 2.0),
}


def indicator_dir() -> Path:
    d = Path(tempfile.gettempdir()) / "quarry-theme-indicators"
    d.mkdir(parents=True, exist_ok=True)
    return d


@lru_cache(maxsize=128)
def _indicator(name: str, color: str) -> str:
    """Write a tinted indicator SVG once and return a QSS-safe url path."""
    body, width = _GLYPHS[name]
    svg = _SVG.format(s=24, c=color, w=width, body=f'<path d="{body}"/>')
    digest = hashlib.sha1(svg.encode()).hexdigest()[:10]
    path = indicator_dir() / f"{name}-{digest}.svg"
    if not path.exists():
        path.write_text(svg, encoding="utf-8")
    return path.as_posix()


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #


def _rgba(hex_color: str, alpha: float) -> str:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    return f"rgba({r}, {g}, {b}, {round(alpha * 255)})"


def _qss_color(value: str) -> str:
    """Tokens may carry ``#rrggbbaa``; QSS wants ``#AARRGGBB`` or rgba()."""
    h = value.lstrip("#")
    if len(h) == 8:
        return _rgba("#" + h[:6], int(h[6:], 16) / 255)
    return value


def _families(fams: list[str]) -> str:
    return ", ".join(f'"{f}"' if f not in ("sans-serif", "monospace") else f for f in fams)


# --------------------------------------------------------------------------- #
# Stylesheet
# --------------------------------------------------------------------------- #


def build_stylesheet(
    theme: str = "dark",
    scale: float = 1.0,
    *,
    ui_family: str | None = None,
    mono_family: str | None = None,
) -> str:
    """Return the full application stylesheet for ``"light"`` or ``"dark"``.

    ``scale`` multiplies every size (fonts, padding, radii, control heights)
    for the user's UI-density / zoom preference; 1.0 is the default density.
    ``ui_family`` / ``mono_family`` pin concrete installed font families
    (``apply_theme`` resolves them via QFontDatabase); without them the
    platform fallback lists from the tokens are emitted.
    """
    t = get_theme(theme)
    p: Palette = t.palette
    ty = TYPOGRAPHY
    sp = SPACING
    rd = RADIUS

    def n(v: float) -> int:
        return max(1, round(v * scale)) if v else 0

    def px(v: float) -> str:
        return f"{n(v)}px"

    def inner(total: float, pad_v: float = 0, border: int = 1) -> str:
        """``min-height`` for a control that should be ``total`` px tall overall.

        Qt applies ``min-height`` / ``min-width`` to the *content* box, so the
        vertical padding and the (unscaled) border are subtracted here.
        """
        return f"{max(0, n(total) - 2 * n(pad_v) - 2 * border)}px"

    ui = _families([ui_family] if ui_family else ui_font_families())
    mono = _families([mono_family, "monospace"] if mono_family else mono_font_families())

    check = _indicator("check", p.btn_text)
    check_dis = _indicator("check", p.text_6)
    dash = _indicator("dash", p.btn_text)
    chev_down = _indicator("chevron-down", p.text_4)
    chev_down_dis = _indicator("chevron-down", p.text_6)
    chev_up = _indicator("chevron-up", p.text_4)
    chev_right = _indicator("chevron-right", p.text_4)
    tab_close = _indicator("close", p.text_4)
    menu_check = _indicator("check", p.text_1)

    ctl, ctl_sm, ctl_lg = sp.control_height, sp.control_height_sm, sp.control_height_lg
    tool = sp.tool_button
    ph, ph_sm, ph_lg = 16, 12, 20  # button horizontal padding by size

    # Focus: bordered buttons swap their 1 px border for a 2 px text_1 ring and
    # lose 1 px of padding so the label never moves. The primary button is
    # filled with text_1 already, so its ring is drawn "outline-offset" style:
    # a 6 px double border (2 px ring, 2 px gap, 2 px edge) with the fill
    # clipped to the padding box. Padding shrinks by 5 px to compensate.

    css = f"""
/* ==========================================================================
   Quarry — {theme} theme · ybz design system
   (generated by quarry.ui.theme.qss; do not edit output)
   ========================================================================== */

* {{
    font-family: {ui};
    font-size: {px(ty.body)};
    outline: 0;
}}

QWidget {{
    color: {p.text_1};
    background-color: transparent;
    selection-background-color: {p.selection};
    selection-color: {p.selection_text};
}}

QMainWindow, QStackedWidget#centralStack {{ background-color: {p.bg}; }}
QDialog, QMessageBox {{ background-color: {p.surface_2}; }}
QMainWindow::separator {{ background: {p.border_main}; width: 1px; height: 1px; }}
QMainWindow::separator:hover {{ background: {p.border_in}; }}

QWidget:disabled {{ color: {p.text_6}; }}

/* ---- Typography (tracking + uppercase applied by palette._Typesetter) --- */
QLabel {{ background: transparent; }}
QLabel[textStyle="headline"] {{
    font-size: {px(ty.headline)}; font-weight: 700; color: {p.text_1};
}}
QLabel[textStyle="heading"] {{ font-size: {px(ty.heading)}; font-weight: 700; color: {p.text_1}; }}
QLabel[textStyle="display"] {{ font-size: {px(ty.display)}; font-weight: 700; color: {p.text_1}; }}
QLabel[textStyle="title"]   {{ font-size: {px(ty.title)}; font-weight: 600; color: {p.text_1}; }}
QLabel[textStyle="value"]   {{ font-size: {px(ty.value)}; color: {p.text_2}; }}
QLabel[textStyle="body"]    {{ font-size: {px(ty.body)}; color: {p.text_4}; }}
QLabel[textStyle="muted"]   {{ color: {p.text_4}; }}
QLabel[textStyle="caption"] {{ font-size: {px(ty.caption)}; color: {p.text_4}; }}
QLabel[textStyle="label"], QLabel[textStyle="overline"] {{
    font-size: {px(ty.label)};
    font-weight: 500;
    color: {p.text_4};
}}
QLabel[textStyle="mono"]    {{ font-family: {mono}; font-size: {px(ty.small)}; color: {p.text_2}; }}

QLabel[tone="accent"]  {{ color: {p.text_1}; font-weight: 500; }}
QLabel[tone="success"] {{ color: {p.text_2}; }}
QLabel[tone="warning"] {{ color: {p.text_1}; font-weight: 600; }}
QLabel[tone="danger"]  {{ color: {p.error_text}; }}
QLabel[tone="info"]    {{ color: {p.text_4}; }}
QLabel[tone="muted"]   {{ color: {p.text_4}; }}

/* Neutral chip. Tone changes border weight and grey level, never hue —
   except danger, whose border is the error red (copy stays legible). */
QLabel[role="badge"] {{
    font-size: {px(ty.caption)};
    font-weight: 500;
    padding: {px(2)} {px(8)};
    border-radius: {px(rd.sm)};
    background-color: transparent;
    color: {p.text_4};
    border: 1px solid {p.border_in};
}}
QLabel[role="badge"][tone="accent"] {{
    background-color: {p.active}; color: {p.text_1}; border-color: {p.active};
}}
QLabel[role="badge"][tone="success"] {{ color: {p.text_2}; }}
QLabel[role="badge"][tone="warning"] {{ color: {p.text_1}; border-color: {p.text_1}; }}
QLabel[role="badge"][tone="danger"] {{ color: {p.error_text}; border-color: {p.error}; }}
QLabel[role="badge"][tone="info"] {{ color: {p.text_4}; }}
QLabel[role="badge"][tone="muted"] {{ color: {p.text_4}; border-color: {p.border_sub}; }}

QLabel[role="kbd"] {{
    font-size: {px(ty.label)};
    font-weight: 500;
    padding: 0 {px(6)};
    border: 1px solid {p.border_in};
    border-radius: {px(5)};
    background-color: transparent;
    color: {p.text_4};
}}

/* ---- Structural frames ----------------------------------------------- */
QFrame[role="sidebar"], QWidget[role="sidebar"] {{
    background-color: {p.surface_1};
    border: none;
    border-right: 1px solid {p.border_main};
}}
QFrame[role="inspector"], QWidget[role="inspector"] {{
    background-color: {p.surface_1};
    border: none;
    border-left: 1px solid {p.border_main};
}}
QFrame[role="toolbar"], QWidget[role="toolbar"] {{
    background-color: {p.bg};
    border: none;
    border-bottom: 1px solid {p.border_main};
    min-height: {px(sp.toolbar_height)};
}}
QFrame[role="statusbar"], QWidget[role="statusbar"], QStatusBar {{
    background-color: {p.surface_1};
    border: none;
    border-top: 1px solid {p.border_main};
    color: {p.text_4};
    font-size: {px(ty.caption)};
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {p.text_4}; font-size: {px(ty.caption)}; }}

QFrame[role="card"], QWidget[role="card"],
QFrame[role="panel"], QWidget[role="panel"] {{
    background-color: {p.surface_2};
    border: 1px solid {p.border_sub};
    border-radius: {px(rd.lg)};
}}
QFrame[role="card"][interactive="true"]:hover {{ border-color: {p.border_in}; }}
QFrame[role="card"][selected="true"] {{
    background-color: {p.active};
    border-color: {p.text_1};
}}
QFrame[role="canvas"], QWidget[role="canvas"],
QFrame[role="well"], QWidget[role="well"] {{
    background-color: {p.bg};
    border: 1px solid {p.border_sub};
    border-radius: {px(rd.md)};
}}
QFrame[role="divider"] {{
    background-color: {p.border_sub};
    border: none;
    max-height: 1px;
    min-height: 1px;
}}

/* Drop zone: a recessed input. Drag-over behaves like focus (border text_1). */
QFrame[role="dropzone"], QWidget[role="dropzone"] {{
    background-color: {p.bg};
    border: 1px dashed {p.border_in};
    border-radius: {px(rd.lg)};
}}
QFrame[role="dropzone"]:hover {{ border-color: {p.text_4}; }}
QFrame[role="dropzone"][active="true"], QWidget[role="dropzone"][active="true"] {{
    background-color: {p.active};
    border: 1px solid {p.text_1};
}}

/* ---- Buttons ---------------------------------------------------------- */
/* Default = secondary = LTB ghost-bordered button. */
QPushButton {{
    min-height: {inner(ctl)};
    padding: 0 {px(ph)};
    border-radius: {px(rd.md)};
    border: 1px solid {p.border_in};
    background-color: transparent;
    color: {p.text_4};
    font-size: {px(ty.button)};
    font-weight: 500;
}}
QPushButton:hover {{ border-color: {p.text_1}; color: {p.text_1}; }}
QPushButton:pressed {{ background-color: {p.active}; border-color: {p.text_1}; color: {p.text_1}; }}
QPushButton:checked {{
    background-color: {p.active};
    border-color: {p.text_1};
    color: {p.text_1};
}}
QPushButton:focus {{
    border: 2px solid {p.focus_ring};
    padding: 0 {px(ph - 1)};
    min-height: {inner(ctl, 0, 2)};
    color: {p.text_1};
}}
QPushButton:disabled {{
    background-color: transparent;
    border-color: {p.border_sub};
    color: {p.text_6};
}}
QPushButton::menu-indicator {{
    image: url("{chev_down}");
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: {px(12)}; height: {px(12)};
    right: {px(4)};
}}

QPushButton[variant="secondary"] {{ /* explicit alias of the default */ }}

QPushButton[variant="primary"] {{
    background-color: {p.btn_bg};
    border: 1px solid {p.btn_bg};
    color: {p.btn_text};
    font-weight: 600;
}}
QPushButton[variant="primary"]:hover {{
    background-color: {p.btn_hover};
    border-color: {p.btn_hover};
    color: {p.btn_text};
}}
QPushButton[variant="primary"]:pressed {{
    background-color: {p.btn_pressed};
    border-color: {p.btn_pressed};
    color: {p.btn_text};
}}
QPushButton[variant="primary"]:focus {{
    border: 6px double {p.focus_ring};
    background-clip: padding;
    padding: 0 {px(ph - 5)};
    min-height: {inner(ctl, 0, 6)};
    color: {p.btn_text};
}}
QPushButton[variant="primary"]:disabled {{
    background-color: {p.active};
    border-color: {p.active};
    color: {p.text_6};
}}

/* Danger: bordered in error red, never filled (white on #ff3b30 is 3.6:1). */
QPushButton[variant="danger"] {{
    background-color: transparent;
    border: 1px solid {p.error};
    color: {p.text_1};
    font-weight: 600;
}}
QPushButton[variant="danger"]:hover {{ background-color: {p.hover}; border-color: {p.error}; }}
QPushButton[variant="danger"]:pressed {{ background-color: {p.active}; border-color: {p.error}; }}
QPushButton[variant="danger"]:focus {{
    border: 2px solid {p.focus_ring};
    padding: 0 {px(ph - 1)};
    min-height: {inner(ctl, 0, 2)};
}}
QPushButton[variant="danger"]:disabled {{
    background-color: transparent; border-color: {p.border_sub}; color: {p.text_6};
}}

/* Ghost: FlipClock toolbar-toggle style; no border until focused. */
QPushButton[variant="ghost"] {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {p.text_4};
}}
QPushButton[variant="ghost"]:hover {{ background-color: {p.hover}; color: {p.text_1}; }}
QPushButton[variant="ghost"]:pressed {{ background-color: {p.active}; color: {p.text_1}; }}
QPushButton[variant="ghost"]:checked {{
    background-color: {p.active}; border-color: {p.active}; color: {p.text_1};
}}
QPushButton[variant="ghost"]:focus {{ border: 2px solid {p.focus_ring}; color: {p.text_1}; }}
QPushButton[variant="ghost"]:disabled {{ background-color: transparent; color: {p.text_6}; }}

/* Sizes. Focus rules repeat per size so the ring never changes the height. */
QPushButton[btnSize="sm"] {{
    min-height: {inner(ctl_sm)}; padding: 0 {px(ph_sm)};
    font-size: {px(ty.body)}; border-radius: {px(rd.tab)};
}}
QPushButton[btnSize="sm"]:focus {{ min-height: {inner(ctl_sm, 0, 2)}; padding: 0 {px(ph_sm - 1)}; }}
QPushButton[btnSize="sm"][variant="primary"]:focus {{
    min-height: {inner(ctl_sm, 0, 6)}; padding: 0 {px(ph_sm - 5)};
}}
QPushButton[btnSize="lg"] {{ min-height: {inner(ctl_lg)}; padding: 0 {px(ph_lg)}; }}
QPushButton[btnSize="lg"]:focus {{ min-height: {inner(ctl_lg, 0, 2)}; padding: 0 {px(ph_lg - 1)}; }}
QPushButton[btnSize="lg"][variant="primary"]:focus {{
    min-height: {inner(ctl_lg, 0, 6)}; padding: 0 {px(ph_lg - 5)};
}}
QPushButton[iconOnly="true"] {{ padding: 0; min-width: {inner(ctl)}; }}
QPushButton[iconOnly="true"]:focus {{ padding: 0; min-width: {inner(ctl, 0, 2)}; }}
QPushButton[iconOnly="true"][btnSize="sm"] {{ min-width: {inner(ctl_sm)}; }}
QPushButton[iconOnly="true"][btnSize="sm"]:focus {{ min-width: {inner(ctl_sm, 0, 2)}; }}
QPushButton[iconOnly="true"][btnSize="lg"] {{ min-width: {inner(ctl_lg)}; }}
QPushButton[iconOnly="true"][btnSize="lg"]:focus {{ min-width: {inner(ctl_lg, 0, 2)}; }}

/* Sidebar navigation rows: fill only, no accent bar. */
QPushButton[role="nav"], QToolButton[role="nav"] {{
    text-align: left;
    min-height: {inner(sp.nav_item_height)};
    max-height: {inner(sp.nav_item_height)};
    padding: 0 {px(12)};
    border: 1px solid transparent;
    border-radius: {px(rd.tab)};
    background-color: transparent;
    color: {p.text_4};
    font-size: {px(ty.body)};
    font-weight: 400;
}}
/* Hover lifts the label to text_2: text_4 on hover is 4.46:1 in light. */
QPushButton[role="nav"]:hover, QToolButton[role="nav"]:hover {{
    background-color: {p.hover}; color: {p.text_2};
}}
QPushButton[role="nav"]:pressed, QToolButton[role="nav"]:pressed {{
    background-color: {p.active};
}}
QPushButton[role="nav"]:checked, QToolButton[role="nav"]:checked {{
    background-color: {p.active};
    border-color: {p.active};
    color: {p.text_1};
    font-weight: 500;
}}
QPushButton[role="nav"]:focus, QToolButton[role="nav"]:focus {{
    border: 2px solid {p.focus_ring};
    padding: 0 {px(11)};
    min-height: {inner(sp.nav_item_height, 0, 2)};
    max-height: {inner(sp.nav_item_height, 0, 2)};
}}

/* ---- Tool buttons (ghost by default, icon-sized squares) -------------- */
QToolButton {{
    /* QToolButton's own size hint pads the icon by a few px, so pin the height. */
    min-height: {inner(tool, 3)}; max-height: {inner(tool, 3)};
    min-width: {inner(tool, 3)};
    padding: {px(3)};
    border: 1px solid transparent;
    border-radius: {px(rd.tab)};
    background-color: transparent;
    color: {p.text_4};
}}
QToolButton:hover {{ background-color: {p.hover}; color: {p.text_1}; }}
QToolButton:pressed {{ background-color: {p.active}; }}
QToolButton:checked {{ background-color: {p.active}; color: {p.text_1}; }}
QToolButton:focus {{ border: 2px solid {p.focus_ring}; padding: {px(2)}; }}
QToolButton:disabled {{ color: {p.text_6}; background-color: transparent; }}
QToolButton[popupMode="1"] {{ padding-right: {px(16)}; }}
QToolButton::menu-button {{ border: none; width: {px(14)}; }}
QToolButton::menu-arrow, QToolButton::menu-indicator {{
    image: url("{chev_down}");
    width: {px(10)};
    height: {px(10)};
}}
QToolButton[variant="secondary"] {{ border: 1px solid {p.border_in}; }}
QToolButton[variant="secondary"]:hover {{
    border-color: {p.text_1}; background-color: transparent;
}}
QToolButton[variant="primary"] {{
    background-color: {p.btn_bg};
    color: {p.btn_text};
    border: 1px solid {p.btn_bg};
}}
QToolButton[variant="primary"]:hover {{
    background-color: {p.btn_hover}; border-color: {p.btn_hover};
}}
QToolButton[variant="primary"]:pressed {{
    background-color: {p.btn_pressed}; border-color: {p.btn_pressed};
}}
QToolButton[variant="primary"]:focus {{
    border: 4px double {p.focus_ring}; background-clip: padding; padding: 0;
}}
QToolButton[variant="danger"] {{ color: {p.error}; }}
QToolButton[variant="danger"]:hover {{ background-color: {p.hover}; color: {p.error}; }}
QToolButton[btnSize="sm"] {{
    min-height: {inner(28, 2)}; max-height: {inner(28, 2)};
    min-width: {inner(28, 2)}; padding: {px(2)};
}}
QToolButton[btnSize="sm"]:focus {{ padding: {px(1)}; }}
QToolButton[btnSize="lg"] {{
    min-height: {inner(ctl, 6)}; max-height: {inner(ctl, 6)};
    min-width: {inner(ctl, 6)}; padding: {px(6)};
}}
QToolButton[btnSize="lg"]:focus {{ padding: {px(5)}; }}

QToolBar {{
    background-color: {p.bg};
    border: none;
    border-bottom: 1px solid {p.border_main};
    padding: {px(4)} {px(8)};
    spacing: {px(4)};
}}
QToolBar::separator {{ background: {p.border_sub}; width: 1px; margin: {px(8)} {px(4)}; }}

/* ---- Text inputs: recessed, border turns text_1 on focus, no glow ----- */
QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox, QDateEdit, QTimeEdit {{
    background-color: {p.bg};
    border: 1px solid {p.border_in};
    border-radius: {px(rd.md)};
    color: {p.text_1};
    selection-background-color: {p.selection};
    selection-color: {p.selection_text};
}}
QLineEdit {{ font-size: {px(ty.input)}; }}
QAbstractSpinBox, QComboBox {{ font-size: {px(ty.button)}; }}
QLineEdit, QAbstractSpinBox, QComboBox {{
    min-height: {inner(ctl)};
    padding: 0 {px(12)};
}}
QTextEdit, QPlainTextEdit {{ padding: {px(8)} {px(10)}; font-size: {px(ty.value)}; }}

QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QAbstractSpinBox:focus, QComboBox:focus {{
    border-color: {p.text_1};
}}
QComboBox:on {{ border-color: {p.text_1}; }}
QLineEdit:disabled,
QTextEdit:disabled,
QPlainTextEdit:disabled,
QAbstractSpinBox:disabled,
QComboBox:disabled {{
    background-color: {p.bg};
    border-color: {p.border_sub};
    color: {p.text_6};
}}
QLineEdit:read-only {{ color: {p.text_2}; border-color: {p.border_sub}; }}
QLineEdit[invalid="true"], QTextEdit[invalid="true"], QPlainTextEdit[invalid="true"],
QLineEdit[invalid="true"]:focus, QTextEdit[invalid="true"]:focus,
QPlainTextEdit[invalid="true"]:focus {{
    border-color: {p.error};
}}
/* Sidebar search: LTB sidebar search (smaller text, bg, border_in). */
QLineEdit[role="search"] {{
    font-size: {px(ty.body)};
    min-height: {inner(sp.control_height_sm)};
    padding: 0 {px(10)};
    border-radius: {px(rd.tab)};
}}

QTextEdit[role="extracted"], QPlainTextEdit[role="extracted"],
QTextEdit[role="code"], QPlainTextEdit[role="code"] {{
    font-family: {mono};
    font-size: {px(ty.body_large)};
    color: {p.text_2};
    background-color: {p.bg};
    border: 1px solid {p.border_sub};
    border-radius: {px(rd.md)};
    padding: {px(12)} {px(14)};
}}
QTextEdit[role="code"], QPlainTextEdit[role="code"] {{ font-size: {px(ty.small)}; }}
QTextEdit[role="extracted"]:focus, QPlainTextEdit[role="extracted"]:focus,
QTextEdit[role="code"]:focus, QPlainTextEdit[role="code"]:focus {{
    border-color: {p.text_1};
}}

/* ---- Combo box (LTB select) ------------------------------------------ */
QComboBox {{ padding-right: {px(32)}; }}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: {px(28)};
    border: none;
    background: transparent;
}}
QComboBox::down-arrow {{ image: url("{chev_down}"); width: {px(14)}; height: {px(14)}; }}
QComboBox::down-arrow:disabled {{ image: url("{chev_down_dis}"); }}
QComboBox QAbstractItemView {{
    background-color: {p.surface_1};
    border: 1px solid {p.border_main};
    border-radius: {px(rd.md)};
    padding: {px(4)};
    outline: 0;
    selection-background-color: {p.active};
    selection-color: {p.text_1};
}}
QComboBox QAbstractItemView::item {{
    min-height: {px(32)};
    padding: 0 {px(10)};
    border-radius: {px(rd.tab)};
    color: {p.text_2};
}}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {{ background-color: {p.active}; color: {p.text_1}; }}

/* ---- Spin boxes ------------------------------------------------------- */
/* Qt ignores padding on spin boxes; apply_theme() sets the inner line edit's
   text margins instead (see palette._SpinBoxMargins). */
QAbstractSpinBox {{ padding: 0; max-height: {inner(ctl)}; }}
QAbstractSpinBox QLineEdit {{
    background: transparent; border: none; min-height: 0; padding: 0;
    font-size: {px(ty.button)};
}}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    subcontrol-origin: border;
    width: {px(24)};
    border: none;
    background: transparent;
}}
QAbstractSpinBox::up-button {{
    subcontrol-position: top right;
    border-top-right-radius: {px(rd.md)};
}}
QAbstractSpinBox::down-button {{
    subcontrol-position: bottom right;
    border-bottom-right-radius: {px(rd.md)};
}}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{
    background-color: {p.hover};
}}
QAbstractSpinBox::up-arrow {{ image: url("{chev_up}"); width: {px(10)}; height: {px(10)}; }}
QAbstractSpinBox::down-arrow {{ image: url("{chev_down}"); width: {px(10)}; height: {px(10)}; }}

/* ---- Check boxes & radios -------------------------------------------- */
QCheckBox, QRadioButton {{
    spacing: {px(8)}; padding: {px(2)} 0; background: transparent; color: {p.text_2};
}}
QCheckBox:hover, QRadioButton:hover {{ color: {p.text_1}; }}
/* Indicators use text_4 (not border_in) so an unchecked box passes 3:1. */
QCheckBox::indicator, QRadioButton::indicator {{
    width: {px(16)}; height: {px(16)};
    border: 1px solid {p.text_4};
    background-color: {p.bg};
}}
QCheckBox::indicator {{ border-radius: {px(5)}; }}
QRadioButton::indicator {{ border-radius: {px(9)}; }}
QRadioButton::indicator:focus {{ border-radius: {px(9)}; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {p.text_1}; }}
QCheckBox::indicator:focus, QRadioButton::indicator:focus {{
    width: {px(14)}; height: {px(14)};
    border: 2px solid {p.focus_ring};
}}
QCheckBox:focus, QRadioButton:focus {{ color: {p.text_1}; }}
QCheckBox::indicator:checked, QCheckBox::indicator:indeterminate {{
    background-color: {p.btn_bg};
    border-color: {p.btn_bg};
    image: url("{check}");
}}
QCheckBox::indicator:indeterminate {{ image: url("{dash}"); }}
QCheckBox::indicator:checked:hover {{
    background-color: {p.btn_hover};
    border-color: {p.btn_hover};
}}
QCheckBox::indicator:checked:focus, QCheckBox::indicator:indeterminate:focus {{
    width: {px(12)}; height: {px(12)};
    border: 2px double {p.focus_ring};
}}
QRadioButton::indicator:checked {{
    width: {px(6)}; height: {px(6)};
    border: {px(5)} solid {p.btn_bg};
    border-radius: {px(8)};
    background-color: {p.bg};
}}
QRadioButton::indicator:checked:focus {{
    width: {px(6)}; height: {px(6)};
    border: {px(5)} solid {p.text_1};
    border-radius: {px(8)};
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    background-color: {p.bg};
    border-color: {p.border_sub};
}}
QCheckBox::indicator:checked:disabled {{
    background-color: {p.active}; border-color: {p.active}; image: url("{check_dis}");
}}

/* ---- Slider (FlipClock size slider) ----------------------------------- */
QSlider {{ background: transparent; min-height: {px(20)}; }}
QSlider::groove:horizontal {{ height: {px(4)}; background: {p.border_in}; border-radius: {px(2)}; }}
QSlider::sub-page:horizontal {{ background: {p.text_1}; border-radius: {px(2)}; }}
QSlider::add-page:horizontal {{ background: {p.border_in}; border-radius: {px(2)}; }}
QSlider::handle:horizontal {{
    width: {px(16)}; height: {px(16)};
    margin: -{px(6)} 0;
    border-radius: {px(8)};
    background: {p.text_1};
    border: none;
}}
QSlider::handle:horizontal:hover {{ background: {p.btn_hover}; }}
QSlider::handle:horizontal:pressed {{ background: {p.btn_pressed}; }}
QSlider::handle:horizontal:focus {{
    width: {px(12)}; height: {px(12)}; margin: -{px(6)} 0;
    border: 2px double {p.text_1}; border-radius: {px(8)};
}}
QSlider::groove:vertical {{ width: {px(4)}; background: {p.border_in}; border-radius: {px(2)}; }}
QSlider::add-page:vertical {{ background: {p.text_1}; border-radius: {px(2)}; }}
QSlider::handle:vertical {{
    width: {px(16)}; height: {px(16)};
    margin: 0 -{px(6)};
    border-radius: {px(8)};
    background: {p.text_1};
}}
QSlider::sub-page:disabled, QSlider::add-page:vertical:disabled {{ background: {p.text_6}; }}
QSlider::handle:disabled {{ background: {p.text_6}; }}

/* ---- Progress (LTB ProgressBar: 6 px track on surface_1, text_1 fill) - */
QProgressBar {{
    min-height: {px(6)}; max-height: {px(6)};
    border: 1px solid {p.border_sub};
    border-radius: {px(4)};
    background-color: {p.surface_1};
    color: transparent;
    text-align: center;
}}
QProgressBar::chunk {{ background-color: {p.text_1}; border-radius: {px(3)}; }}
QProgressBar[tone="success"]::chunk {{ background-color: {p.text_2}; }}
QProgressBar[tone="warning"]::chunk {{ background-color: {p.text_4}; }}
QProgressBar[tone="danger"]::chunk {{ background-color: {p.error}; }}
/* Large bar carries its percentage inside, so the fill is text_5 (label stays legible). */
QProgressBar[barSize="lg"] {{
    min-height: {px(18)}; max-height: {px(18)};
    border-radius: {px(rd.sm)};
    color: {p.text_1};
    font-size: {px(ty.label)};
    font-weight: 600;
}}
QProgressBar[barSize="lg"]::chunk {{ background-color: {p.text_5}; border-radius: {px(5)}; }}

/* ---- Tabs: LTB TabSwitcher. Fill pill, no underline, no accent bar ---- */
QTabWidget::pane {{ border: none; border-top: 1px solid {p.border_sub}; top: -1px; }}
QTabBar {{ background: transparent; qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent;
    color: {p.text_4};
    min-height: {px(28)};
    padding: 0 {px(12)};
    margin: {px(4)} {px(2)} {px(4)} 0;
    border: 1px solid transparent;
    border-radius: {px(rd.tab)};
    font-size: {px(ty.body)};
    font-weight: 500;
}}
QTabBar::tab:hover {{ color: {p.text_2}; }}
QTabBar::tab:selected {{
    color: {p.text_1}; background-color: {p.active}; border-color: {p.active};
}}
QTabBar::tab:focus {{ border: 2px solid {p.focus_ring}; padding: 0 {px(11)}; }}
QTabBar::tab:disabled {{ color: {p.text_6}; }}
QTabBar::close-button {{ image: url("{tab_close}"); subcontrol-position: right; margin: {px(2)}; }}
QTabBar::close-button:hover {{ background: {p.hover}; border-radius: {px(rd.sm)}; }}

QTabBar[variant="segmented"], QTabWidget[variant="segmented"] > QTabBar {{
    background-color: {p.surface_1};
    border: 1px solid {p.border_sub};
    border-radius: {px(rd.md)};
}}
QTabBar[variant="segmented"]::tab, QTabWidget[variant="segmented"] > QTabBar::tab {{
    margin: {px(3)};
    min-width: {px(48)};
    min-height: {px(28)};
    padding: 0 {px(12)};
    border: 1px solid transparent;
    border-radius: {px(rd.tab)};
}}
QTabBar[variant="segmented"]::tab:selected,
QTabWidget[variant="segmented"] > QTabBar::tab:selected {{
    background-color: {p.active};
    border-color: {p.active};
    color: {p.text_1};
}}
QTabBar[variant="segmented"]::tab:hover:!selected {{ color: {p.text_2}; }}
QTabBar[variant="segmented"]::tab:focus {{ border: 2px solid {p.focus_ring}; padding: 0 {px(11)}; }}

/* ---- Item views (LTB result card) ------------------------------------ */
QAbstractItemView {{
    background-color: {p.surface_2};
    alternate-background-color: {p.surface_2};
    border: 1px solid {p.border_sub};
    border-radius: {px(rd.md)};
    outline: 0;
    color: {p.text_2};
    selection-background-color: {p.active};
    selection-color: {p.text_1};
    show-decoration-selected: 1;
}}
QAbstractItemView:focus {{ border-color: {p.border_in}; }}
QAbstractItemView:disabled {{ color: {p.text_6}; }}
QListView::item, QTreeView::item {{
    min-height: {px(32)};
    padding: 0 {px(8)};
    border: none;
}}
QListView::item {{ border-radius: {px(rd.tab)}; }}
QListView::item:hover, QTreeView::item:hover, QTableView::item:hover {{
    background-color: {p.hover};
}}
QListView::item:selected, QTreeView::item:selected, QTableView::item:selected {{
    background-color: {p.active};
    color: {p.text_1};
}}
QListView::item:selected:!active,
QTreeView::item:selected:!active,
QTableView::item:selected:!active {{
    background-color: {p.active};
    color: {p.text_2};
}}
QTreeView::branch {{ background: transparent; }}
QTreeView::branch:has-children:closed {{ image: url("{chev_right}"); }}
QTreeView::branch:has-children:open {{ image: url("{chev_down}"); }}

QTableView {{ gridline-color: {p.border_sub}; }}
QTableView::item {{ padding: 0 {px(12)}; border-bottom: 1px solid {p.border_sub}; }}
QTableCornerButton::section {{
    background-color: {p.surface_2};
    border: none;
    border-bottom: 1px solid {p.border_sub};
}}

QListView[role="nav"], QListWidget[role="nav"] {{
    background: transparent;
    border: none;
    padding: 0;
}}
QListView[role="nav"]::item, QListWidget[role="nav"]::item {{
    min-height: {px(sp.nav_item_height)};
    padding: 0 {px(12)};
    margin: {px(1)} 0;
    border-radius: {px(rd.tab)};
    color: {p.text_4};
}}
QListView[role="nav"]::item:hover, QListWidget[role="nav"]::item:hover {{
    background-color: {p.hover}; color: {p.text_2};
}}
QListView[role="nav"]::item:selected, QListWidget[role="nav"]::item:selected {{
    background-color: {p.active};
    color: {p.text_1};
}}

/* Header labels are uppercase + tracked (palette._Typesetter). */
QHeaderView {{ background-color: transparent; border: none; }}
QHeaderView::section {{
    background-color: {p.surface_2};
    color: {p.text_4};
    font-size: {px(ty.label)};
    font-weight: 500;
    padding: {px(8)} {px(12)};
    border: none;
    border-bottom: 1px solid {p.border_sub};
}}
QHeaderView::section:hover {{ color: {p.text_1}; }}
QHeaderView::up-arrow {{ image: url("{chev_up}"); width: {px(10)}; height: {px(10)}; }}
QHeaderView::down-arrow {{ image: url("{chev_down}"); width: {px(10)}; height: {px(10)}; }}

/* ---- Scroll bars (slim, solid greys — no opacity hacks) -------------- */
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ width: {px(10)}; margin: 0; background: transparent; border: none; }}
QScrollBar:horizontal {{ height: {px(10)}; margin: 0; background: transparent; border: none; }}
QScrollBar::handle:vertical {{
    min-height: {px(32)};
    margin: {px(2)} {px(2)} {px(2)} {px(3)};
    border-radius: {px(2.5)};
    background: {p.border_in};
}}
QScrollBar::handle:horizontal {{
    min-width: {px(32)};
    margin: {px(3)} {px(2)} {px(2)} {px(2)};
    border-radius: {px(2.5)};
    background: {p.border_in};
}}
QScrollBar::handle:hover {{ background: {p.text_6}; }}
QScrollBar::handle:pressed {{ background: {p.text_5}; }}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0;
    height: 0;
    border: none;
    background: none;
}}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

/* ---- Menus (command-palette surface) --------------------------------- */
QMenuBar {{ background-color: {p.bg}; border-bottom: 1px solid {p.border_main}; }}
QMenuBar::item {{ padding: {px(4)} {px(10)}; background: transparent; border-radius: {px(rd.sm)}; }}
QMenuBar::item:selected {{ background-color: {p.hover}; }}
QMenu {{
    background-color: {p.surface_1};
    border: 1px solid {p.border_main};
    border-radius: {px(rd.md)};
    padding: {px(4)};
}}
QMenu::item {{
    padding: {px(7)} {px(24)} {px(7)} {px(12)};
    border-radius: {px(rd.tab)};
    background: transparent;
    color: {p.text_2};
}}
QMenu::item:selected {{ background-color: {p.active}; color: {p.text_1}; }}
QMenu::item:disabled {{ color: {p.text_6}; }}
QMenu::icon {{ padding-left: {px(8)}; }}
QMenu::separator {{ height: 1px; background: {p.border_sub}; margin: {px(4)} {px(8)}; }}
QMenu::indicator {{ width: {px(14)}; height: {px(14)}; padding-left: {px(6)}; }}
QMenu::indicator:checked {{ image: url("{menu_check}"); }}
QMenu::right-arrow {{
    image: url("{chev_right}");
    width: {px(12)};
    height: {px(12)};
    padding-right: {px(6)};
}}

/* ---- Tooltip ---------------------------------------------------------- */
QToolTip {{
    background-color: {p.surface_1};
    color: {p.text_2};
    border: 1px solid {p.border_in};
    border-radius: {px(rd.sm)};
    padding: {px(4)} {px(8)};
    font-size: {px(ty.small)};
}}

/* ---- Splitter --------------------------------------------------------- */
QSplitter {{ background: transparent; }}
QSplitter::handle {{ background-color: {p.border_main}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QSplitter::handle:hover, QSplitter::handle:pressed {{ background-color: {p.border_in}; }}

/* ---- Group box (a card with a micro-label title) ---------------------- */
QGroupBox {{
    background-color: {p.surface_2};
    border: 1px solid {p.border_sub};
    border-radius: {px(rd.lg)};
    margin-top: {px(24)};
    padding: {px(16)} {px(16)} {px(16)} {px(16)};
    font-size: {px(ty.label)};
    font-weight: 500;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: {px(4)};
    padding: 0 0 {px(6)} 0;
    color: {p.text_4};
    background: transparent;
}}
QGroupBox::indicator {{ width: {px(16)}; height: {px(16)}; }}

/* ---- Dialogs (FlipClock Options dialog) ------------------------------ */
QDialogButtonBox {{ button-layout: 0; }}
QMessageBox QLabel {{ color: {p.text_1}; }}

QDockWidget {{ titlebar-close-icon: none; color: {p.text_1}; }}
QDockWidget::title {{
    background-color: {p.surface_1};
    padding: {px(6)} {px(12)};
    border-bottom: 1px solid {p.border_main};
    text-align: left;
}}

QSizeGrip {{ width: {px(12)}; height: {px(12)}; }}
"""
    return css.strip() + "\n"


def scrim_color(theme: str) -> str:
    """Modal backdrop colour in QSS ``rgba()`` form."""
    return _qss_color(get_theme(theme).palette.scrim)
