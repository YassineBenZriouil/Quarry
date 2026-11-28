"""Qt stylesheet for Quarry.

``build_stylesheet(theme, scale)`` returns one complete stylesheet built from
:mod:`quarry.ui.theme.tokens`. Widgets opt into variants with dynamic
properties; see ``STYLE_HOOKS`` below (and ``docs/brand.md``) for the full
list. After changing a dynamic property at runtime call
:func:`quarry.ui.theme.palette.restyle` so Qt re-evaluates the selectors.

Keyboard focus is drawn as a 2 px ring. Qt has no ``:focus-visible``; give
buttons and tool buttons ``Qt.FocusPolicy.TabFocus`` (or ``StrongFocus`` only
where clicking should focus) so mouse users don't see rings after a click.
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

__all__ = ["build_stylesheet", "STYLE_HOOKS", "indicator_dir"]

#: Dynamic properties / values understood by the stylesheet.
STYLE_HOOKS: dict[str, dict[str, tuple[str, ...]]] = {
    "QPushButton": {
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
            "statusbar",
            "divider",
        ),
        "active": ("true",),  # dropzone drag-over
        "interactive": ("true",),  # card hover state
        "selected": ("true",),  # card selected state
    },
    "QLabel": {
        "textStyle": (
            "display",
            "heading",
            "title",
            "body",
            "muted",
            "caption",
            "mono",
            "overline",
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
    "check": ("m5.5 12.5 4 4L18.5 7.5", 3.0),
    "dash": ("M7 12h10", 3.0),
    "chevron-down": ("m7 10 5 5 5-5", 2.0),
    "chevron-up": ("m7 14 5-5 5 5", 2.0),
    "chevron-right": ("m10 7 5 5-5 5", 2.0),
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
    """Tokens may carry ``#RRGGBBAA``; QSS wants ``#AARRGGBB`` or rgba()."""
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
    theme: str = "light",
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

    def inner(total: float, pad_v: float, border: int = 1) -> str:
        """``min-height`` for a control that should be ``total`` px tall overall.

        Qt applies ``min-height`` / ``min-width`` to the *content* box, so the
        vertical padding and the (unscaled) border are subtracted here.
        """
        return f"{max(0, n(total) - 2 * n(pad_v) - 2 * border)}px"

    ui = _families([ui_family] if ui_family else ui_font_families())
    mono = _families([mono_family, "monospace"] if mono_family else mono_font_families())

    tooltip_bg = "#1F1C18" if theme == "light" else "#3A3732"
    tooltip_fg = "#F4F2EE" if theme == "light" else "#F4F1EB"

    check = _indicator("check", p.accent_text)
    check_dis = _indicator("check", p.text_disabled)
    dash = _indicator("dash", p.accent_text)
    chev_down = _indicator("chevron-down", p.text_muted)
    chev_down_dis = _indicator("chevron-down", p.text_disabled)
    chev_up = _indicator("chevron-up", p.text_muted)
    chev_right = _indicator("chevron-right", p.text_muted)
    tab_close = _indicator("close", p.text_muted)

    ctl, ctl_sm, ctl_lg = sp.control_height, sp.control_height_sm, sp.control_height_lg
    tool = ctl - 4  # default (toolbar) tool buttons are 28 px square

    # Button padding is reduced by 1px when the border thickens on focus,
    # so content never shifts.
    btn_pad = f"{px(5)} {px(14)}"
    btn_pad_focus = f"{px(4)} {px(13)}"

    css = f"""
/* ==========================================================================
   Quarry — {theme} theme (generated by quarry.ui.theme.qss; do not edit output)
   ========================================================================== */

* {{
    font-family: {ui};
    font-size: {px(ty.body)};
    outline: 0;
}}

QWidget {{
    color: {p.text};
    background-color: transparent;
    selection-background-color: {p.selection};
    selection-color: {p.selection_text};
}}

QMainWindow, QDialog, QMessageBox, QStackedWidget#centralStack {{
    background-color: {p.bg};
}}
QMainWindow::separator {{ background: {p.border}; width: 1px; height: 1px; }}
QMainWindow::separator:hover {{ background: {p.accent}; }}

QWidget:disabled {{ color: {p.text_disabled}; }}

/* ---- Typography roles ------------------------------------------------- */
QLabel {{ background: transparent; }}
QLabel[textStyle="display"] {{ font-size: {px(ty.display)}; font-weight: 600; }}
QLabel[textStyle="heading"] {{ font-size: {px(ty.heading)}; font-weight: 600; }}
QLabel[textStyle="title"]   {{ font-size: {px(ty.title)}; font-weight: 600; }}
QLabel[textStyle="body"]    {{ font-size: {px(ty.body)}; }}
QLabel[textStyle="muted"]   {{ color: {p.text_muted}; }}
QLabel[textStyle="caption"] {{ font-size: {px(ty.caption)}; color: {p.text_muted}; }}
QLabel[textStyle="overline"] {{
    font-size: {px(ty.caption)};
    font-weight: 600;
    color: {p.text_muted};
}}
QLabel[textStyle="mono"]    {{ font-family: {mono}; font-size: {px(ty.small)}; }}

QLabel[tone="accent"]  {{ color: {p.accent}; }}
QLabel[tone="success"] {{ color: {p.success}; }}
QLabel[tone="warning"] {{ color: {p.warning}; }}
QLabel[tone="danger"]  {{ color: {p.danger}; }}
QLabel[tone="info"]    {{ color: {p.info}; }}
QLabel[tone="muted"]   {{ color: {p.text_muted}; }}

QLabel[role="badge"] {{
    font-size: {px(ty.caption)};
    font-weight: 600;
    padding: {px(1)} {px(7)};
    border-radius: {px(rd.sm)};
    background-color: {p.surface_alt};
    color: {p.text_muted};
    border: 1px solid {p.border};
}}
QLabel[role="badge"][tone="accent"] {{
    background-color: {p.accent_subtle};
    color: {p.accent};
    border-color: {p.accent_subtle};
}}
QLabel[role="badge"][tone="success"] {{
    background-color: {p.success_subtle};
    color: {p.success};
    border-color: {p.success_subtle};
}}
QLabel[role="badge"][tone="warning"] {{
    background-color: {p.warning_subtle};
    color: {p.warning};
    border-color: {p.warning_subtle};
}}
QLabel[role="badge"][tone="danger"] {{
    background-color: {p.danger_subtle};
    color: {p.danger};
    border-color: {p.danger_subtle};
}}
QLabel[role="badge"][tone="info"] {{
    background-color: {p.info_subtle};
    color: {p.info};
    border-color: {p.info_subtle};
}}

QLabel[role="kbd"] {{
    font-family: {mono};
    font-size: {px(ty.caption)};
    padding: 0 {px(5)};
    border: 1px solid {p.border};
    border-bottom-width: 2px;
    border-radius: {px(rd.sm)};
    background-color: {p.surface_raised};
    color: {p.text_muted};
}}

/* ---- Structural frames ----------------------------------------------- */
QFrame[role="sidebar"], QWidget[role="sidebar"] {{
    background-color: {p.surface_alt};
    border: none;
    border-right: 1px solid {p.border};
}}
QFrame[role="inspector"], QWidget[role="inspector"] {{
    background-color: {p.surface};
    border: none;
    border-left: 1px solid {p.border};
}}
QFrame[role="toolbar"], QWidget[role="toolbar"] {{
    background-color: {p.bg};
    border: none;
    border-bottom: 1px solid {p.border};
    min-height: {px(sp.toolbar_height)};
}}
QFrame[role="statusbar"], QWidget[role="statusbar"], QStatusBar {{
    background-color: {p.surface_alt};
    border: none;
    border-top: 1px solid {p.border};
    color: {p.text_muted};
    font-size: {px(ty.small)};
}}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {p.text_muted}; font-size: {px(ty.small)}; }}

QFrame[role="panel"], QWidget[role="panel"] {{
    background-color: {p.surface};
    border: 1px solid {p.border};
    border-radius: {px(rd.lg)};
}}
QFrame[role="canvas"], QWidget[role="canvas"] {{
    background-color: {p.surface_sunken};
    border: 1px solid {p.border};
    border-radius: {px(rd.lg)};
}}
QFrame[role="divider"] {{
    background-color: {p.border};
    border: none;
    max-height: 1px;
    min-height: 1px;
}}

QFrame[role="card"], QWidget[role="card"] {{
    background-color: {p.surface};
    border: 1px solid {p.border};
    border-radius: {px(rd.lg)};
}}
QFrame[role="card"][interactive="true"]:hover {{
    border-color: {p.border_strong};
}}
QFrame[role="card"][selected="true"] {{
    border: 1px solid {p.accent};
    background-color: {p.accent_subtle};
}}

QFrame[role="dropzone"], QWidget[role="dropzone"] {{
    background-color: {p.surface};
    border: 2px dashed {p.border_strong};
    border-radius: {px(rd.xl)};
}}
QFrame[role="dropzone"]:hover {{
    border-color: {p.text_muted};
}}
QFrame[role="dropzone"][active="true"], QWidget[role="dropzone"][active="true"] {{
    background-color: {p.accent_subtle};
    border: 2px solid {p.accent};
}}

/* ---- Buttons ---------------------------------------------------------- */
QPushButton {{
    min-height: {inner(ctl, 5)};
    padding: {btn_pad};
    border-radius: {px(rd.md)};
    border: 1px solid {p.border_strong};
    background-color: {p.surface_raised};
    color: {p.text};
    font-weight: 500;
}}
QPushButton:hover {{ background-color: {p.hover}; }}
QPushButton:pressed {{ background-color: {p.pressed}; }}
QPushButton:checked {{
    background-color: {p.accent_subtle};
    border-color: {p.accent};
    color: {p.accent};
}}
QPushButton:focus {{ border: 2px solid {p.focus_ring}; padding: {btn_pad_focus}; }}
QPushButton:disabled {{
    background-color: {p.surface_alt};
    border-color: {p.border};
    color: {p.text_disabled};
}}
QPushButton::menu-indicator {{
    image: url("{chev_down}");
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: {px(12)}; height: {px(12)};
    right: {px(6)};
}}

QPushButton[variant="secondary"] {{ /* explicit alias of the default */ }}

QPushButton[variant="primary"] {{
    background-color: {p.accent};
    border: 1px solid {p.accent};
    color: {p.accent_text};
    font-weight: 600;
}}
QPushButton[variant="primary"]:hover {{
    background-color: {p.accent_hover};
    border-color: {p.accent_hover};
}}
QPushButton[variant="primary"]:pressed {{
    background-color: {p.accent_pressed};
    border-color: {p.accent_pressed};
}}
QPushButton[variant="primary"]:focus {{ border: 2px solid {p.text}; }}
QPushButton[variant="primary"]:disabled {{
    background-color: {p.surface_alt};
    border-color: {p.border};
    color: {p.text_disabled};
}}

QPushButton[variant="danger"] {{
    background-color: {p.danger};
    border: 1px solid {p.danger};
    color: {p.danger_text};
    font-weight: 600;
}}
QPushButton[variant="danger"]:hover {{
    background-color: {p.danger_hover};
    border-color: {p.danger_hover};
}}
QPushButton[variant="danger"]:pressed {{ background-color: {p.danger_hover}; }}
QPushButton[variant="danger"]:focus {{ border: 2px solid {p.text}; }}
QPushButton[variant="danger"]:disabled {{
    background-color: {p.surface_alt};
    border-color: {p.border};
    color: {p.text_disabled};
}}

QPushButton[variant="ghost"] {{
    background-color: transparent;
    border: 1px solid transparent;
    color: {p.text};
}}
QPushButton[variant="ghost"]:hover {{ background-color: {p.hover}; }}
QPushButton[variant="ghost"]:pressed {{ background-color: {p.pressed}; }}
QPushButton[variant="ghost"]:checked {{ background-color: {p.accent_subtle}; color: {p.accent}; }}
QPushButton[variant="ghost"]:focus {{ border: 2px solid {p.focus_ring}; }}
QPushButton[variant="ghost"]:disabled {{ background-color: transparent; color: {p.text_disabled}; }}

QPushButton[btnSize="sm"] {{
    min-height: {inner(ctl_sm, 2)}; padding: {px(2)} {px(10)}; font-size: {px(ty.small)};
}}
QPushButton[btnSize="sm"]:focus {{ padding: {px(1)} {px(9)}; }}
QPushButton[btnSize="lg"] {{
    min-height: {inner(ctl_lg, 8)}; padding: {px(8)} {px(20)}; font-size: {px(ty.body_large)};
}}
QPushButton[btnSize="lg"]:focus {{ padding: {px(7)} {px(19)}; }}
QPushButton[iconOnly="true"] {{ padding: {px(5)}; min-width: {inner(ctl, 5)}; }}
QPushButton[iconOnly="true"]:focus {{ padding: {px(4)}; }}
QPushButton[iconOnly="true"][btnSize="sm"] {{
    padding: {px(3)}; min-height: {inner(ctl_sm, 3)}; min-width: {inner(ctl_sm, 3)};
}}
QPushButton[iconOnly="true"][btnSize="sm"]:focus {{ padding: {px(2)}; }}
QPushButton[iconOnly="true"][btnSize="lg"] {{
    padding: {px(8)}; min-height: {inner(ctl_lg, 8)}; min-width: {inner(ctl_lg, 8)};
}}
QPushButton[iconOnly="true"][btnSize="lg"]:focus {{ padding: {px(7)}; }}

/* Sidebar navigation items */
QPushButton[role="nav"], QToolButton[role="nav"] {{
    text-align: left;
    min-height: {inner(sp.nav_item_height, 4)};
    padding: {px(4)} {px(10)};
    border: 1px solid transparent;
    border-radius: {px(rd.md)};
    background-color: transparent;
    color: {p.text};
    font-weight: 500;
}}
QPushButton[role="nav"]:hover, QToolButton[role="nav"]:hover {{ background-color: {p.hover}; }}
QPushButton[role="nav"]:checked, QToolButton[role="nav"]:checked {{
    background-color: {p.accent_subtle};
    color: {p.accent};
    font-weight: 600;
}}
QPushButton[role="nav"]:focus, QToolButton[role="nav"]:focus {{
    border: 2px solid {p.focus_ring};
    padding: {px(3)} {px(9)};
}}

/* ---- Tool buttons (ghost by default) ---------------------------------- */
QToolButton {{
    /* QToolButton's own size hint pads the icon by a few px, so pin the height. */
    min-height: {inner(tool, 3)}; max-height: {inner(tool, 3)};
    min-width: {inner(tool, 3)};
    padding: {px(3)};
    border: 1px solid transparent;
    border-radius: {px(rd.md)};
    background-color: transparent;
    color: {p.text};
}}
QToolButton:hover {{ background-color: {p.hover}; }}
QToolButton:pressed {{ background-color: {p.pressed}; }}
QToolButton:checked {{ background-color: {p.accent_subtle}; color: {p.accent}; }}
QToolButton:focus {{ border: 2px solid {p.focus_ring}; padding: {px(2)}; }}
QToolButton:disabled {{ color: {p.text_disabled}; background-color: transparent; }}
QToolButton[popupMode="1"] {{ padding-right: {px(16)}; }}
QToolButton::menu-button {{ border: none; width: {px(14)}; }}
QToolButton::menu-arrow, QToolButton::menu-indicator {{
    image: url("{chev_down}");
    width: {px(10)};
    height: {px(10)};
}}
QToolButton[variant="secondary"] {{
    border: 1px solid {p.border_strong};
    background-color: {p.surface_raised};
}}
QToolButton[variant="secondary"]:hover {{ background-color: {p.hover}; }}
QToolButton[variant="primary"] {{
    background-color: {p.accent};
    color: {p.accent_text};
    border: 1px solid {p.accent};
}}
QToolButton[variant="primary"]:hover {{ background-color: {p.accent_hover}; }}
QToolButton[variant="primary"]:focus {{ border: 2px solid {p.text}; }}
QToolButton[variant="danger"] {{ color: {p.danger}; }}
QToolButton[variant="danger"]:hover {{ background-color: {p.danger_subtle}; }}
QToolButton[btnSize="sm"] {{
    min-height: {inner(ctl_sm, 2)}; max-height: {inner(ctl_sm, 2)};
    min-width: {inner(ctl_sm, 2)}; padding: {px(2)};
}}
QToolButton[btnSize="sm"]:focus {{ padding: {px(1)}; }}
QToolButton[btnSize="lg"] {{
    min-height: {inner(ctl_lg, 6)}; max-height: {inner(ctl_lg, 6)};
    min-width: {inner(ctl_lg, 6)}; padding: {px(6)};
}}
QToolButton[btnSize="lg"]:focus {{ padding: {px(5)}; }}

QToolBar {{
    background-color: {p.bg};
    border: none;
    border-bottom: 1px solid {p.border};
    padding: {px(4)} {px(8)};
    spacing: {px(4)};
}}
QToolBar::separator {{ background: {p.border}; width: 1px; margin: {px(6)} {px(4)}; }}

/* ---- Text inputs ------------------------------------------------------ */
QLineEdit, QTextEdit, QPlainTextEdit, QAbstractSpinBox, QComboBox, QDateEdit, QTimeEdit {{
    background-color: {p.surface_raised};
    border: 1px solid {p.border_strong};
    border-radius: {px(rd.md)};
    color: {p.text};
    selection-background-color: {p.selection};
    selection-color: {p.selection_text};
}}
QLineEdit, QAbstractSpinBox, QComboBox {{
    min-height: {inner(ctl, 0)};
    padding: 0 {px(10)};
}}
QTextEdit, QPlainTextEdit {{ padding: {px(6)} {px(8)}; }}

QLineEdit:hover, QTextEdit:hover, QPlainTextEdit:hover, QAbstractSpinBox:hover, QComboBox:hover {{
    border-color: {p.text_muted};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QAbstractSpinBox:focus, QComboBox:focus {{
    border: 2px solid {p.focus_ring};
}}
/* The 2 px focus border eats 1 px per side, so the content box shrinks to keep 32 px. */
QLineEdit:focus, QComboBox:focus {{ padding: 0 {px(9)}; min-height: {inner(ctl, 0, 2)}; }}
QAbstractSpinBox:focus {{ min-height: {inner(ctl, 0, 2)}; max-height: {inner(ctl, 0, 2)}; }}
QTextEdit:focus, QPlainTextEdit:focus {{ padding: {px(5)} {px(7)}; }}
QLineEdit:disabled,
QTextEdit:disabled,
QPlainTextEdit:disabled,
QAbstractSpinBox:disabled,
QComboBox:disabled {{
    background-color: {p.surface_alt};
    border-color: {p.border};
    color: {p.text_disabled};
}}
QLineEdit:read-only {{ background-color: {p.surface_alt}; }}
QLineEdit[invalid="true"], QTextEdit[invalid="true"], QPlainTextEdit[invalid="true"] {{
    border: 2px solid {p.danger};
}}
QLineEdit[invalid="true"] {{ padding: 0 {px(9)}; min-height: {inner(ctl, 0, 2)}; }}
QLineEdit[role="search"] {{
    border-radius: {px(rd.md)};
    background-color: {p.surface_raised};
    padding-left: {px(6)};
}}

QTextEdit[role="extracted"], QPlainTextEdit[role="extracted"],
QTextEdit[role="code"], QPlainTextEdit[role="code"] {{
    font-family: {mono};
    font-size: {px(ty.body_large)};
    background-color: {p.surface_raised};
    border: 1px solid {p.border};
    border-radius: {px(rd.lg)};
    padding: {px(12)} {px(14)};
}}
QTextEdit[role="code"], QPlainTextEdit[role="code"] {{
    font-size: {px(ty.small)};
    background-color: {p.surface_sunken};
}}
QTextEdit[role="extracted"]:focus, QPlainTextEdit[role="extracted"]:focus,
QTextEdit[role="code"]:focus, QPlainTextEdit[role="code"]:focus {{
    border: 2px solid {p.focus_ring};
    padding: {px(11)} {px(13)};
}}

/* ---- Combo box -------------------------------------------------------- */
QComboBox {{ padding-right: {px(28)}; }}
QComboBox:focus {{ padding-right: {px(27)}; }}
QComboBox::drop-down {{
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: {px(24)};
    border: none;
    background: transparent;
}}
QComboBox::down-arrow {{ image: url("{chev_down}"); width: {px(14)}; height: {px(14)}; }}
QComboBox::down-arrow:disabled {{ image: url("{chev_down_dis}"); }}
QComboBox QAbstractItemView {{
    background-color: {p.surface_raised};
    border: 1px solid {p.border};
    border-radius: {px(rd.lg)};
    padding: {px(4)};
    outline: 0;
    selection-background-color: {p.hover};
    selection-color: {p.text};
}}
QComboBox QAbstractItemView::item {{
    min-height: {px(28)};
    padding: 0 {px(8)};
    border-radius: {px(rd.sm)};
}}
QComboBox QAbstractItemView::item:hover,
QComboBox QAbstractItemView::item:selected {{ background-color: {p.hover}; color: {p.text}; }}

/* ---- Spin boxes ------------------------------------------------------- */
/* Qt ignores padding on spin boxes; apply_theme() sets the inner line edit's
   text margins instead (see palette._SpinBoxMargins). */
QAbstractSpinBox {{ padding: 0; max-height: {inner(ctl, 0)}; }}
QAbstractSpinBox QLineEdit {{ background: transparent; border: none; min-height: 0; padding: 0; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{
    subcontrol-origin: border;
    width: {px(20)};
    border: none;
    border-left: 1px solid {p.border};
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
QCheckBox, QRadioButton {{ spacing: {px(8)}; padding: {px(2)} 0; background: transparent; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: {px(14)}; height: {px(14)};
    border: 1px solid {p.border_strong};
    background-color: {p.surface_raised};
}}
QCheckBox::indicator {{ border-radius: {px(rd.sm)}; }}
QRadioButton::indicator {{ border-radius: {px(8)}; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {p.text_muted}; }}
QCheckBox::indicator:focus, QRadioButton::indicator:focus {{
    width: {px(12)}; height: {px(12)};
    border: 2px solid {p.focus_ring};
}}
QCheckBox:focus, QRadioButton:focus {{ color: {p.text}; }}
QCheckBox::indicator:checked {{
    background-color: {p.accent};
    border-color: {p.accent};
    image: url("{check}");
}}
QCheckBox::indicator:checked:hover {{
    background-color: {p.accent_hover};
    border-color: {p.accent_hover};
}}
QCheckBox::indicator:indeterminate {{
    background-color: {p.accent};
    border-color: {p.accent};
    image: url("{dash}");
}}
QCheckBox::indicator:checked:focus, QCheckBox::indicator:indeterminate:focus {{
    width: {px(12)}; height: {px(12)};
    border: 2px solid {p.text};
}}
QRadioButton::indicator:checked {{
    width: {px(6)}; height: {px(6)};
    border: {px(5)} solid {p.accent};
    background-color: {p.surface_raised};
}}
QRadioButton::indicator:checked:focus {{
    width: {px(6)}; height: {px(6)};
    border: {px(5)} solid {p.text};
}}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{
    background-color: {p.surface_alt};
    border-color: {p.border};
}}
QCheckBox::indicator:checked:disabled {{ image: url("{check_dis}"); }}

/* ---- Slider ----------------------------------------------------------- */
QSlider {{ background: transparent; min-height: {px(20)}; }}
QSlider::groove:horizontal {{ height: {px(4)}; background: {p.border}; border-radius: {px(2)}; }}
QSlider::sub-page:horizontal {{ background: {p.accent}; border-radius: {px(2)}; }}
QSlider::add-page:horizontal {{ background: {p.border}; border-radius: {px(2)}; }}
QSlider::handle:horizontal {{
    width: {px(16)}; height: {px(16)};
    margin: -{px(6)} 0;
    border-radius: {px(8)};
    background: {p.surface_raised};
    border: 1px solid {p.border_strong};
}}
QSlider::handle:horizontal:hover {{ border-color: {p.accent}; }}
QSlider::handle:horizontal:focus {{ border: 2px solid {p.focus_ring}; }}
QSlider::groove:vertical {{ width: {px(4)}; background: {p.border}; border-radius: {px(2)}; }}
QSlider::add-page:vertical {{ background: {p.accent}; border-radius: {px(2)}; }}
QSlider::handle:vertical {{
    width: {px(16)}; height: {px(16)};
    margin: 0 -{px(6)};
    border-radius: {px(8)};
    background: {p.surface_raised};
    border: 1px solid {p.border_strong};
}}
QSlider::sub-page:disabled, QSlider::add-page:vertical:disabled {{ background: {p.text_disabled}; }}

/* ---- Progress --------------------------------------------------------- */
QProgressBar {{
    min-height: {px(6)}; max-height: {px(6)};
    border: none;
    border-radius: {px(3)};
    background-color: {p.border};
    color: transparent;
    text-align: center;
}}
QProgressBar::chunk {{ background-color: {p.accent}; border-radius: {px(3)}; }}
QProgressBar[tone="success"]::chunk {{ background-color: {p.success}; }}
QProgressBar[tone="warning"]::chunk {{ background-color: {p.warning}; }}
QProgressBar[tone="danger"]::chunk {{ background-color: {p.danger}; }}
QProgressBar[barSize="lg"] {{
    min-height: {px(18)}; max-height: {px(18)};
    border-radius: {px(rd.sm)};
    color: {p.text};
    font-size: {px(ty.caption)};
    font-weight: 600;
}}
QProgressBar[barSize="lg"]::chunk {{ border-radius: {px(rd.sm)}; }}

/* ---- Tabs ------------------------------------------------------------- */
QTabWidget::pane {{ border: none; border-top: 1px solid {p.border}; top: -1px; }}
QTabBar {{ background: transparent; qproperty-drawBase: 0; }}
QTabBar::tab {{
    background: transparent;
    color: {p.text_muted};
    padding: {px(7)} {px(12)};
    margin-right: {px(4)};
    border: none;
    border-bottom: 2px solid transparent;
    font-weight: 500;
}}
QTabBar::tab:hover {{ color: {p.text}; border-bottom-color: {p.border_strong}; }}
QTabBar::tab:selected {{ color: {p.text}; border-bottom: 2px solid {p.accent}; font-weight: 600; }}
QTabBar::tab:focus {{ color: {p.text}; background-color: {p.hover}; border-radius: {px(rd.sm)}; }}
QTabBar::tab:disabled {{ color: {p.text_disabled}; }}
QTabBar::close-button {{ image: url("{tab_close}"); subcontrol-position: right; margin: {px(2)}; }}
QTabBar::close-button:hover {{ background: {p.hover}; border-radius: {px(rd.sm)}; }}

QTabBar[variant="segmented"], QTabWidget[variant="segmented"] > QTabBar {{
    background-color: {p.surface_alt};
    border: 1px solid {p.border};
    border-radius: {px(rd.md)};
}}
QTabBar[variant="segmented"]::tab, QTabWidget[variant="segmented"] > QTabBar::tab {{
    margin: {px(2)};
    padding: {px(4)} {px(12)};
    border: 1px solid transparent;
    border-radius: {px(rd.sm)};
}}
QTabBar[variant="segmented"]::tab:selected,
QTabWidget[variant="segmented"] > QTabBar::tab:selected {{
    background-color: {p.surface_raised};
    border: 1px solid {p.border};
    color: {p.text};
}}
QTabBar[variant="segmented"]::tab:hover:!selected {{ background-color: {p.hover}; }}

/* ---- Item views ------------------------------------------------------- */
QAbstractItemView {{
    background-color: {p.surface};
    alternate-background-color: {p.bg};
    border: 1px solid {p.border};
    border-radius: {px(rd.lg)};
    outline: 0;
    selection-background-color: {p.selection};
    selection-color: {p.selection_text};
    show-decoration-selected: 1;
}}
QAbstractItemView:focus {{ border-color: {p.focus_ring}; }}
QAbstractItemView:disabled {{ color: {p.text_disabled}; }}
QListView::item, QTreeView::item {{
    min-height: {px(28)};
    padding: 0 {px(6)};
    border: none;
}}
QListView::item {{ border-radius: {px(rd.sm)}; }}
QListView::item:hover, QTreeView::item:hover, QTableView::item:hover {{
    background-color: {p.hover};
}}
QListView::item:selected, QTreeView::item:selected, QTableView::item:selected {{
    background-color: {p.selection};
    color: {p.selection_text};
}}
QListView::item:selected:!active,
QTreeView::item:selected:!active,
QTableView::item:selected:!active {{
    background-color: {p.pressed};
    color: {p.text};
}}
QTreeView::branch {{ background: transparent; }}
QTreeView::branch:has-children:closed {{ image: url("{chev_right}"); }}
QTreeView::branch:has-children:open {{ image: url("{chev_down}"); }}

QTableView {{ gridline-color: {p.border}; }}
QTableView::item {{ padding: 0 {px(8)}; }}
QTableCornerButton::section {{
    background-color: {p.surface_alt};
    border: none;
    border-bottom: 1px solid {p.border};
}}

QListView[role="nav"], QListWidget[role="nav"] {{
    background: transparent;
    border: none;
    padding: 0;
}}
QListView[role="nav"]::item, QListWidget[role="nav"]::item {{
    min-height: {px(30)};
    padding: 0 {px(10)};
    margin: {px(1)} 0;
    border-radius: {px(rd.md)};
    color: {p.text};
}}
QListView[role="nav"]::item:hover, QListWidget[role="nav"]::item:hover {{
    background-color: {p.hover};
}}
QListView[role="nav"]::item:selected, QListWidget[role="nav"]::item:selected {{
    background-color: {p.accent_subtle};
    color: {p.accent};
}}

QHeaderView {{ background-color: transparent; border: none; }}
QHeaderView::section {{
    background-color: {p.surface_alt};
    color: {p.text_muted};
    font-size: {px(ty.small)};
    font-weight: 600;
    padding: {px(6)} {px(8)};
    border: none;
    border-bottom: 1px solid {p.border};
    border-right: 1px solid {p.border};
}}
QHeaderView::section:last {{ border-right: none; }}
QHeaderView::section:hover {{ color: {p.text}; }}
QHeaderView::up-arrow {{ image: url("{chev_up}"); width: {px(10)}; height: {px(10)}; }}
QHeaderView::down-arrow {{ image: url("{chev_down}"); width: {px(10)}; height: {px(10)}; }}

/* ---- Scroll bars (slim, overlay-like) -------------------------------- */
QScrollArea, QScrollArea > QWidget > QWidget {{ background: transparent; border: none; }}
QScrollBar:vertical {{ width: {px(10)}; margin: 0; background: transparent; border: none; }}
QScrollBar:horizontal {{ height: {px(10)}; margin: 0; background: transparent; border: none; }}
QScrollBar::handle:vertical {{
    min-height: {px(32)};
    margin: {px(2)} {px(2)} {px(2)} {px(3)};
    border-radius: {px(2.5)};
    background: {_rgba(p.text, 0.22)};
}}
QScrollBar::handle:horizontal {{
    min-width: {px(32)};
    margin: {px(3)} {px(2)} {px(2)} {px(2)};
    border-radius: {px(2.5)};
    background: {_rgba(p.text, 0.22)};
}}
QScrollBar::handle:hover {{ background: {_rgba(p.text, 0.40)}; }}
QScrollBar::handle:pressed {{ background: {_rgba(p.text, 0.55)}; }}
QScrollBar::add-line, QScrollBar::sub-line {{
    width: 0;
    height: 0;
    border: none;
    background: none;
}}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}

/* ---- Menus ------------------------------------------------------------ */
QMenuBar {{ background-color: {p.bg}; border-bottom: 1px solid {p.border}; }}
QMenuBar::item {{ padding: {px(4)} {px(10)}; background: transparent; border-radius: {px(rd.sm)}; }}
QMenuBar::item:selected {{ background-color: {p.hover}; }}
QMenu {{
    background-color: {p.surface_raised};
    border: 1px solid {p.border};
    border-radius: {px(rd.lg)};
    padding: {px(4)};
}}
QMenu::item {{
    padding: {px(6)} {px(24)} {px(6)} {px(10)};
    border-radius: {px(rd.sm)};
    background: transparent;
}}
QMenu::item:selected {{ background-color: {p.hover}; color: {p.text}; }}
QMenu::item:disabled {{ color: {p.text_disabled}; }}
QMenu::icon {{ padding-left: {px(8)}; }}
QMenu::separator {{ height: 1px; background: {p.border}; margin: {px(4)} {px(6)}; }}
QMenu::indicator {{ width: {px(14)}; height: {px(14)}; padding-left: {px(6)}; }}
QMenu::indicator:checked {{ image: url("{_indicator("check", p.accent)}"); }}
QMenu::right-arrow {{
    image: url("{chev_right}");
    width: {px(12)};
    height: {px(12)};
    padding-right: {px(6)};
}}

/* ---- Tooltip ---------------------------------------------------------- */
QToolTip {{
    background-color: {tooltip_bg};
    color: {tooltip_fg};
    border: 1px solid {tooltip_bg};
    border-radius: {px(rd.sm)};
    padding: {px(4)} {px(8)};
    font-size: {px(ty.small)};
}}

/* ---- Splitter --------------------------------------------------------- */
QSplitter {{ background: transparent; }}
QSplitter::handle {{ background-color: {p.border}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QSplitter::handle:vertical {{ height: 1px; }}
QSplitter::handle:hover, QSplitter::handle:pressed {{ background-color: {p.accent}; }}

/* ---- Group box -------------------------------------------------------- */
QGroupBox {{
    background-color: {p.surface};
    border: 1px solid {p.border};
    border-radius: {px(rd.lg)};
    margin-top: {px(22)};
    padding: {px(14)} {px(12)} {px(12)} {px(12)};
    font-weight: 600;
}}
QGroupBox::title {{
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: {px(2)};
    padding: 0 {px(2)} {px(4)} {px(2)};
    color: {p.text};
    background: transparent;
}}
QGroupBox::indicator {{ width: {px(16)}; height: {px(16)}; }}

/* ---- Dialogs ---------------------------------------------------------- */
QDialog {{ background-color: {p.bg}; }}
QDialogButtonBox {{ button-layout: 0; }}
QMessageBox QLabel {{ color: {p.text}; }}

QDockWidget {{ titlebar-close-icon: none; color: {p.text}; }}
QDockWidget::title {{
    background-color: {p.surface_alt};
    padding: {px(6)} {px(10)};
    border-bottom: 1px solid {p.border};
    text-align: left;
}}

QSizeGrip {{ width: {px(12)}; height: {px(12)}; }}
"""
    return css.strip() + "\n"


def scrim_color(theme: str) -> str:
    """Modal backdrop colour in QSS ``rgba()`` form."""
    return _qss_color(get_theme(theme).palette.scrim)
