"""Apply a Quarry theme to a running QApplication."""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QPalette
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QHeaderView,
    QLabel,
    QLineEdit,
    QWidget,
)

from . import icons as _icons
from .qss import build_stylesheet
from .tokens import (
    TEXT_STYLES,
    TYPOGRAPHY,
    Palette,
    get_theme,
    mono_font_families,
    ui_font_families,
)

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

_current: str = "dark"
_scale: float = 1.0


class _SpinBoxMargins(QObject):
    """Qt ignores QSS padding on spin boxes; pad the inner line edit instead."""

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Polish and isinstance(obj, QAbstractSpinBox):
            edit = obj.findChild(QLineEdit)
            if edit is not None:
                m = round(12 * _scale)
                edit.setTextMargins(m, 0, 0, 0)
        return False


_spin_filter: _SpinBoxMargins | None = None


def _text_style_for(obj: QObject) -> str | None:
    if isinstance(obj, QHeaderView):
        return "header"
    if isinstance(obj, QLabel):
        value = obj.property("textStyle")
        return str(value) if value else ""
    return None


class _Typesetter(QObject):
    """Apply tracking and capitalisation, which QSS can't express.

    Reads :data:`tokens.TEXT_STYLES` for ``QLabel[textStyle]`` and for table
    headers (uppercase micro-labels). Runs on polish and whenever the
    ``textStyle`` property changes, so ``restyle(label, textStyle=...)`` works.
    """

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:  # noqa: N802
        et = event.type()
        if et == QEvent.Type.Polish or (
            et == QEvent.Type.DynamicPropertyChange
            and bytes(event.propertyName().data()) == b"textStyle"  # type: ignore[attr-defined]
        ):
            style = _text_style_for(obj)
            if style is not None:
                _typeset(obj, style)  # type: ignore[arg-type]
        return False


def _typeset(widget: QWidget, style: str) -> None:
    spec = TEXT_STYLES.get(style)
    font = QFont(widget.font())
    if spec is None:
        if font.letterSpacing() == 0 and font.capitalization() == QFont.Capitalization.MixedCase:
            return
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.0)
        font.setCapitalization(QFont.Capitalization.MixedCase)
    else:
        font.setLetterSpacing(
            QFont.SpacingType.AbsoluteSpacing, spec.tracking_em * spec.size * _scale
        )
        font.setCapitalization(
            QFont.Capitalization.AllUppercase if spec.uppercase else QFont.Capitalization.MixedCase
        )
    if font != widget.font():
        widget.setFont(font)


_typesetter: _Typesetter | None = None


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


def _smooth(font: QFont) -> QFont:
    """Greyscale antialiasing: Qt's ``-webkit-font-smoothing: antialiased``."""
    font.setStyleStrategy(
        QFont.StyleStrategy.PreferAntialias | QFont.StyleStrategy.NoSubpixelAntialias
    )
    return font


def ui_font(size: int | None = None, scale: float = 1.0) -> QFont:
    """The platform UI font (SF Pro / Segoe UI Variable / …) at ``size`` px (default: body)."""
    fam = _pick_family(ui_font_families())
    # Without a family (e.g. macOS) the system face is only reachable via systemFont().
    font = QFont(fam) if fam else QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    font.setPixelSize(round((size or TYPOGRAPHY.body) * scale))
    return _smooth(font)


def mono_font(size: int | None = None, scale: float = 1.0) -> QFont:
    """Monospace font for extracted text (default: body_large)."""
    fam = _pick_family(mono_font_families())
    font = QFont(fam) if fam else QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    font.setStyleHint(QFont.StyleHint.Monospace)
    font.setPixelSize(round((size or TYPOGRAPHY.body_large) * scale))
    return _smooth(font)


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
    setc(R.WindowText, p.text_1, p.text_6)
    setc(R.Base, p.bg, p.bg)  # inputs are recessed to the page ground
    setc(R.AlternateBase, p.surface_2)
    setc(R.ToolTipBase, p.surface_1)
    setc(R.ToolTipText, p.text_2)
    setc(R.PlaceholderText, p.text_6)
    setc(R.Text, p.text_1, p.text_6)
    setc(R.Button, p.surface_2, p.surface_2)
    setc(R.ButtonText, p.text_1, p.text_6)
    setc(R.BrightText, p.error)
    setc(R.Light, p.surface_2)
    setc(R.Midlight, p.border_sub)
    setc(R.Mid, p.border_in)
    setc(R.Dark, p.border_in)
    setc(R.Shadow, p.bg)
    setc(R.Highlight, p.selection, p.active)
    setc(R.HighlightedText, p.selection_text, p.text_6)
    setc(R.Link, p.text_1)
    setc(R.LinkVisited, p.text_2)
    if hasattr(R, "Accent"):
        setc(R.Accent, p.text_1)
    return pal


def apply_theme(app: QApplication, theme: str = "system", scale: float = 1.0) -> str:
    """Apply palette, fonts, stylesheet and default icon colour.

    ``theme`` may be ``"light"``, ``"dark"`` or ``"system"``. Returns the
    concrete theme that was applied. Safe to call again at runtime (e.g. when
    the user toggles the theme or the OS scheme changes); widgets that build
    icons should re-request them afterwards.
    """
    global _current, _scale, _spin_filter, _typesetter
    name = resolve_theme(theme)
    _scale = scale
    if _spin_filter is None:
        _spin_filter = _SpinBoxMargins(app)
        app.installEventFilter(_spin_filter)
    if _typesetter is None:
        _typesetter = _Typesetter(app)
        app.installEventFilter(_typesetter)
    p = get_theme(name).palette
    app.setStyle("Fusion")  # predictable base for QSS on every platform
    app.setPalette(build_palette(name))
    base = ui_font(scale=scale)
    app.setFont(base)
    _icons.set_default_icon_color(p.text_1)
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
