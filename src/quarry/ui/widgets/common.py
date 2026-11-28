"""Small shared building blocks that apply the theme's dynamic properties."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QSize, Qt, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLayout,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from quarry.core.pipeline_types import JobStatus
from quarry.ui import motion
from quarry.ui.app_state import bind_icon, color
from quarry.ui.theme import restyle
from quarry.ui.theme.tokens import ELEVATION

KeyLike = QKeySequence | QKeySequence.StandardKey | str | None


def shortcut_text(seq: KeyLike) -> str:
    if seq is None:
        return ""
    if isinstance(seq, QKeySequence.StandardKey):
        keys = QKeySequence.keyBindings(seq)
        return keys[0].toString(QKeySequence.SequenceFormat.NativeText) if keys else ""
    return QKeySequence(seq).toString(QKeySequence.SequenceFormat.NativeText)


def tip(text: str, seq: KeyLike = None) -> str:
    s = shortcut_text(seq)
    return f"{text} ({s})" if s else text


def button(
    text: str = "",
    icon_name: str | None = None,
    *,
    variant: str | None = None,
    size: str | None = None,
    tooltip: str | None = None,
    shortcut: KeyLike = None,
    accessible: str | None = None,
    on_click: Callable[[], object] | None = None,
    icon_role: str | None = None,
    checkable: bool = False,
    parent: QWidget | None = None,
) -> QPushButton:
    """A themed QPushButton. Icon-only when ``text`` is empty (tooltip required)."""
    b = QPushButton(text, parent)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if variant:
        b.setProperty("variant", variant)
    if size:
        # "size" collides with QWidget.size; the extra stylesheet keys off btnSize.
        b.setProperty("btnSize", size)
    if not text:
        b.setProperty("iconOnly", "true")
    if icon_name:
        role = icon_role or ("accent_text" if variant == "primary" else
                             "danger_text" if variant == "danger" else "text")
        bind_icon(b, icon_name, role, 16)
        b.setIconSize(QSize(16, 16))
    name = accessible or text or tooltip or ""
    b.setAccessibleName(name.replace("&", ""))
    t = tooltip or (None if text else accessible)
    if t or shortcut:
        b.setToolTip(tip(t or text, shortcut))
    b.setCheckable(checkable)
    if on_click is not None:
        b.clicked.connect(lambda *_: on_click())
    return b


def tool_button(icon_name: str, tooltip: str, *, shortcut: KeyLike = None,
                on_click: Callable[[], object] | None = None, checkable: bool = False,
                size: int = 18, parent: QWidget | None = None) -> QToolButton:
    b = QToolButton(parent)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    bind_icon(b, icon_name, "text", size, active_role="accent" if checkable else None)
    b.setIconSize(QSize(size, size))
    b.setToolTip(tip(tooltip, shortcut))
    b.setAccessibleName(tooltip)
    b.setCheckable(checkable)
    if on_click is not None:
        b.clicked.connect(lambda *_: on_click())
    return b


def label(text: str = "", style: str | None = None, tone: str | None = None,
          *, wrap: bool = False, selectable: bool = False,
          parent: QWidget | None = None) -> QLabel:
    lb = QLabel(text, parent)
    if style:
        lb.setProperty("textStyle", style)
    if tone:
        lb.setProperty("tone", tone)
    lb.setWordWrap(wrap)
    if selectable:
        lb.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    return lb


def badge(text: str, tone: str | None = None, parent: QWidget | None = None) -> QLabel:
    lb = QLabel(text, parent)
    lb.setProperty("role", "badge")
    if tone:
        lb.setProperty("tone", tone)
    lb.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return lb


def kbd(text: str, parent: QWidget | None = None) -> QLabel:
    lb = QLabel(text, parent)
    lb.setProperty("role", "kbd")
    return lb


STATUS_TONE: dict[str, tuple[str, str | None]] = {
    JobStatus.QUEUED.value: ("Queued", None),
    JobStatus.RUNNING.value: ("Running", "info"),
    JobStatus.DONE.value: ("Done", "success"),
    JobStatus.FAILED.value: ("Failed", "danger"),
    JobStatus.CANCELLED.value: ("Cancelled", "warning"),
    "paused": ("Paused", "warning"),
    "held": ("On hold", "warning"),
}


class StatusChip(QLabel):
    def __init__(self, status: str = "queued", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setProperty("role", "badge")
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        self.set_status(status)

    def set_status(self, status: str) -> None:
        text, tone = STATUS_TONE.get(status, (status.capitalize(), None))
        self.setText(text)
        self.setAccessibleName(f"Status: {text}")
        restyle(self, tone=tone or "")


def frame(role: str, parent: QWidget | None = None, **props: object) -> QFrame:
    f = QFrame(parent)
    f.setProperty("role", role)
    for k, v in props.items():
        f.setProperty(k, "true" if v is True else "false" if v is False else v)
    return f


def styled_widget(role: str, parent: QWidget | None = None) -> QWidget:
    w = QWidget(parent)
    w.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
    w.setProperty("role", role)
    return w


def divider(parent: QWidget | None = None) -> QFrame:
    f = QFrame(parent)
    f.setProperty("role", "divider")
    f.setFrameShape(QFrame.Shape.NoFrame)
    return f


def vbox(parent: QWidget | None = None, margins: tuple[int, int, int, int] = (0, 0, 0, 0),
         spacing: int = 0) -> QVBoxLayout:
    lay = QVBoxLayout(parent) if parent is not None else QVBoxLayout()
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return lay


def hbox(parent: QWidget | None = None, margins: tuple[int, int, int, int] = (0, 0, 0, 0),
         spacing: int = 0) -> QHBoxLayout:
    lay = QHBoxLayout(parent) if parent is not None else QHBoxLayout()
    lay.setContentsMargins(*margins)
    lay.setSpacing(spacing)
    return lay


class Card(QFrame):
    """``role=card`` with 16 px padding and 12 px row gaps."""

    def __init__(self, title: str | None = None, parent: QWidget | None = None,
                 padding: int = 16, spacing: int = 12) -> None:
        super().__init__(parent)
        self.setProperty("role", "card")
        self.body = vbox(self, (padding, padding, padding, padding), spacing)
        self.title_label: QLabel | None = None
        if title:
            self.title_label = label(title, "title")
            self.body.addWidget(self.title_label)

    def add(self, w: QWidget | QLayout, stretch: int = 0) -> None:
        if isinstance(w, QLayout):
            self.body.addLayout(w, stretch)
        else:
            self.body.addWidget(w, stretch)


def apply_shadow(widget: QWidget, level: int = 1) -> None:
    sh = getattr(ELEVATION, f"level{level}")
    eff = QGraphicsDropShadowEffect(widget)
    c = QColor(color("shadow"))
    c.setAlphaF(min(1.0, c.alphaF() * sh.alpha))
    eff.setColor(c)
    eff.setBlurRadius(sh.blur)
    eff.setOffset(0, sh.offset_y)
    widget.setGraphicsEffect(eff)


class SmoothProgress(QProgressBar):
    """Thin progress bar whose value glides to its target (brand ``base`` motion)."""

    SCALE = 1000

    def __init__(self, parent: QWidget | None = None, *, large: bool = False) -> None:
        super().__init__(parent)
        self.setRange(0, self.SCALE)
        self.setValue(0)
        self.setTextVisible(large)
        if large:
            self.setProperty("barSize", "lg")  # "size" collides with QWidget.size
        self._anim: QVariantAnimation | None = None
        self._target = 0.0

    def fraction(self) -> float:
        return self._target

    def set_fraction(self, f: float, animate: bool = True) -> None:
        f = max(0.0, min(1.0, float(f)))
        if abs(f - self._target) < 1e-6 and (self._anim is None):
            return
        self._target = f
        self.setAccessibleDescription(f"{round(f * 100)}%")
        if self._anim is not None:
            self._anim.stop()
            self._anim = None
        start = self.value() / self.SCALE
        if not animate or f < start:
            self.setValue(round(f * self.SCALE))
            return
        self._anim = motion.animate_value(
            self, start, f, lambda v: self.setValue(round(float(v) * self.SCALE)), "base",
            "OutCubic")
        if self._anim is not None:
            self._anim.finished.connect(self._clear)

    def _clear(self) -> None:
        self._anim = None

    def set_tone(self, tone: str | None) -> None:
        restyle(self, tone=tone or "")


class IconTile(QWidget):
    """A square tinted tile holding a glyph (empty states, format cards)."""

    def __init__(self, icon_name: str, size: int = 48, glyph: int = 24,
                 tone: str = "accent", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._name, self._glyph, self._tone = icon_name, glyph, tone
        self.setFixedSize(size, size)

    def set_icon(self, name: str) -> None:
        self._name = name
        self.update()

    def paintEvent(self, _e: object) -> None:  # noqa: N802
        from quarry.ui.app_state import themed_icon

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        bg = QColor(color(f"{self._tone}_subtle" if self._tone != "neutral" else "surface_alt"))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        r = self.rect().adjusted(0, 0, -1, -1)
        p.drawRoundedRect(r, 8, 8)
        # chisel cut: one chamfered corner in the border tone
        p.setPen(QPen(QColor(color("border")), 1))
        role = "text_muted" if self._tone == "neutral" else self._tone
        ic = themed_icon(self._name, role, self._glyph)
        g = self._glyph
        ic.paint(p, (self.width() - g) // 2, (self.height() - g) // 2, g, g)
        p.end()


class EmptyState(QWidget):
    """Centered glyph, heading, helpful copy and optional actions."""

    def __init__(self, icon_name: str, title: str, body: str = "",
                 parent: QWidget | None = None, tone: str = "neutral") -> None:
        super().__init__(parent)
        lay = vbox(self, (24, 32, 24, 32), 10)
        lay.addStretch(1)
        self.tile = IconTile(icon_name, 56, 24, tone)
        lay.addWidget(self.tile, 0, Qt.AlignmentFlag.AlignHCenter)
        lay.addSpacing(6)
        self.title = label(title, "title")
        self.title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title.setWordWrap(True)
        lay.addWidget(self.title)
        self.body = label(body, "muted", wrap=True)
        self.body.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.body.setVisible(bool(body))
        body_row = hbox()
        body_row.addStretch(1)
        body_row.addWidget(self.body, 6)
        body_row.addStretch(1)
        lay.addLayout(body_row)
        self.actions = hbox(spacing=8)
        self.actions.addStretch(1)
        self.actions.addStretch(1)
        lay.addSpacing(6)
        lay.addLayout(self.actions)
        lay.addStretch(2)

    def add_action(self, btn: QPushButton) -> None:
        self.actions.insertWidget(self.actions.count() - 1, btn)

    def set_text(self, title: str, body: str = "") -> None:
        self.title.setText(title)
        self.body.setText(body)
        self.body.setVisible(bool(body))


class Skeleton(QWidget):
    """Placeholder bars shown while something loads (no shimmer: motion explains change)."""

    def __init__(self, rows: int = 3, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._rows = rows
        self.setMinimumHeight(rows * 22)

    def paintEvent(self, _e: object) -> None:  # noqa: N802
        p = QPainter(self)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(color("hover")))
        for i in range(self._rows):
            w = self.width() * (0.9 - 0.18 * (i % 3))
            p.drawRoundedRect(0, i * 22 + 4, int(w), 12, 4, 4)
        p.end()


class ClickableFrame(QFrame):
    clicked = Signal()
    doubleClicked = Signal()  # noqa: N815

    def mouseReleaseEvent(self, e: object) -> None:  # noqa: N802
        if getattr(e, "button", lambda: None)() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(e)  # type: ignore[arg-type]

    def mouseDoubleClickEvent(self, e: object) -> None:  # noqa: N802
        self.doubleClicked.emit()
        super().mouseDoubleClickEvent(e)  # type: ignore[arg-type]

    def keyPressEvent(self, e: object) -> None:  # noqa: N802
        if getattr(e, "key", lambda: None)() in (Qt.Key.Key_Return, Qt.Key.Key_Enter,
                                                  Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(e)  # type: ignore[arg-type]


def human_size(n: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def human_duration(seconds: float) -> str:
    seconds = max(0.0, seconds)
    if seconds < 1:
        return f"{seconds:.1f} s"
    if seconds < 60:
        return f"{seconds:.0f} s"
    m, s = divmod(int(seconds), 60)
    if m < 60:
        return f"{m} min {s:02d} s"
    h, m = divmod(m, 60)
    return f"{h} h {m:02d} min"
