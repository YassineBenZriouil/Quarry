"""Apply a Quarry theme to a running QApplication."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette
from PySide6.QtWidgets import QAbstractSpinBox, QApplication, QLineEdit, QWidget

from . import icons as _icons
from .qss import build_stylesheet
from .tokens import TYPOGRAPHY, Palette, get_theme, mono_font_families, ui_font_families

__all__ = [
    "apply_theme",
    "build_palette",
    "system_prefers_dark",
    "resolve_theme",
    "current_theme",
    "ui_font",
    "mono_font",
    "restyle",
]

_current: str = "light"
_scale: float = 1.0


class _SpinBoxMargins(QObject):
    """Qt ignores QSS padding on spin boxes; pad the inner line edit instead."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Polish and isinstance(obj, QAbstractSpinBox):
            edit = obj.findChild(QLineEdit)
            if edit is not None:
                m = round(9 * _scale)
                edit.setTextMargins(m, 0, 0, 0)
        return False


_spin_filter: _SpinBoxMargins | None = None


def system_prefers_dark() -> bool:
    """True when the OS colour scheme is dark (Qt >= 6.5)."""
    app = QGuiApplication.instance()
    if app is None:
        return False
    hints = QGuiApplication.styleHints()
    scheme = getattr(hints, "colorScheme", None)
    if scheme is not None:
        value = scheme()
        if value == Qt.ColorScheme.Dark:
            return True
        if value == Qt.ColorScheme.Light:
            return False
    # Unknown: infer from the platform palette.
    window = QGuiApplication.palette().color(QPalette.ColorRole.Window)
    return window.lightness() < 128


def resolve_theme(theme: str) -> str:
    """Map ``"light" | "dark" | "system"`` to a concrete theme name."""
    if theme == "system":
        return "dark" if system_prefers_dark() else "light"
    if theme not in ("light", "dark"):
        raise ValueError(f"Unknown theme {theme!r}")
    return theme


def current_theme() -> str:
    """The concrete theme most recently applied with :func:`apply_theme`."""
    return _current


def _pick_family(candidates: list[str]) -> str:
    available = set(QFontDatabase.families())
    for fam in candidates:
        if fam in available:
            return fam
    return ""


def ui_font(size: int | None = None, scale: float = 1.0) -> QFont:
    """The platform UI font at ``size`` logical px (default: body)."""
    fam = _pick_family(ui_font_families())
    if fam:
        font = QFont(fam)
    else:  # e.g. macOS, where the system face is only reachable this way
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    font.setPixelSize(round((size or TYPOGRAPHY.body) * scale))
    return font


def mono_font(size: int | None = None, scale: float = 1.0) -> QFont:
    """Monospace font for extracted text (default: body_large)."""
    fam = _pick_family(mono_font_families())
    font = QFont(fam) if fam else QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPixelSize(round((size or TYPOGRAPHY.body_large) * scale))
    return font


def build_palette(theme: str) -> QPalette:
    """A QPalette matching the tokens (used by native-drawn bits and icons)."""
    p: Palette = get_theme(theme).palette
    pal = QPalette()
    R, G = QPalette.ColorRole, QPalette.ColorGroup

    def setc(role: QPalette.ColorRole, color: str, disabled: str | None = None) -> None:
        pal.setColor(G.Active, role, QColor(color))
        pal.setColor(G.Inactive, role, QColor(color))
        pal.setColor(G.Disabled, role, QColor(disabled or color))

    setc(R.Window, p.bg)
    setc(R.WindowText, p.text, p.text_disabled)
    setc(R.Base, p.surface_raised, p.surface_alt)
    setc(R.AlternateBase, p.bg)
    setc(R.ToolTipBase, "#1F1C18" if theme == "light" else "#3A3732")
    setc(R.ToolTipText, "#F4F2EE" if theme == "light" else "#F4F1EB")
    setc(R.PlaceholderText, p.text_muted)
    setc(R.Text, p.text, p.text_disabled)
    setc(R.Button, p.surface_raised, p.surface_alt)
    setc(R.ButtonText, p.text, p.text_disabled)
    setc(R.BrightText, p.danger)
    setc(R.Light, p.surface_raised)
    setc(R.Midlight, p.border)
    setc(R.Mid, p.border_strong)
    setc(R.Dark, p.border_strong)
    setc(R.Shadow, p.shadow[:7])
    setc(R.Highlight, p.selection, p.pressed)
    setc(R.HighlightedText, p.selection_text, p.text_disabled)
    setc(R.Link, p.accent)
    setc(R.LinkVisited, p.accent_pressed)
    if hasattr(R, "Accent"):
        setc(R.Accent, p.accent)
    return pal


def apply_theme(app: QApplication, theme: str = "system", scale: float = 1.0) -> str:
    """Apply palette, fonts, stylesheet and default icon colour.

    ``theme`` may be ``"light"``, ``"dark"`` or ``"system"``. Returns the
    concrete theme that was applied. Safe to call again at runtime (e.g. when
    the user toggles the theme or the OS scheme changes); widgets that build
    icons should re-request them afterwards.
    """
    global _current, _scale, _spin_filter
    name = resolve_theme(theme)
    _scale = scale
    if _spin_filter is None:
        _spin_filter = _SpinBoxMargins(app)
        app.installEventFilter(_spin_filter)
    p = get_theme(name).palette
    app.setStyle("Fusion")  # predictable base for QSS on every platform
    app.setPalette(build_palette(name))
    base = ui_font(scale=scale)
    app.setFont(base)
    _icons.set_default_icon_color(p.text)
    app.setStyleSheet(
        build_stylesheet(
            name,
            scale,
            ui_family=base.family() or None,
            mono_family=_pick_family(mono_font_families()) or None,
        )
    )
    _current = name
    return name


def restyle(widget: QWidget, **props: object) -> None:
    """Set dynamic properties and re-polish so QSS selectors update.

    Example: ``restyle(zone, active=True)`` for the dropzone drag-over state.
    Booleans are stored as the strings ``"true"`` / ``"false"`` to match the
    stylesheet selectors.
    """
    for key, value in props.items():
        if isinstance(value, bool):
            value = "true" if value else "false"
        widget.setProperty(key, value)
    style = widget.style()
    style.unpolish(widget)
    style.polish(widget)
    widget.update()
