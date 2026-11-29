"""Small shared building blocks that apply the theme's dynamic properties.

They mirror the ybz design system components used by Life Toolbox and FlipClock:
``button`` (primary / secondary / ghost / danger), ``Segmented`` (LTB TabSwitcher,
FlipClock option toggles), ``OnOff``, ``CopyButton`` (LTB CopyButton: "Copied" for
1.5 s), ``Card`` (``s.card``), ``ResultRow`` (``s.row`` / ``rowLabel`` / ``rowValue``),
``field`` (uppercase label above an input) and plain-text ``EmptyState``.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QSize, Qt, QTimer, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeyEvent, QKeySequence, QPainter
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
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

KeyLike = QKeySequence | QKeySequence.StandardKey | str | None

#: Icon tints (docs/brand.md §8): inactive nav icons text_5, secondary/ghost icons
#: text_4, active icons text_1, primary-button icons btn_text.
ICON_IDLE = "text_5"
ICON_MUTED = "text_muted"
ICON_ACTIVE = "text"


def shortcut_text(seq: KeyLike) -> str:
    """Platform-native shortcut text: "⌘K" on macOS, "Ctrl+K" on Windows and Linux."""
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
    """A themed QPushButton. Icon-only when ``text`` is empty (tooltip required).

    Buttons take focus from the keyboard only (``Qt.TabFocus``), so the focus ring
    shows for keyboard use and never lingers after a click.
    """
    b = QPushButton(text, parent)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    if variant:
        b.setProperty("variant", variant)
    if size:
        restyle(b, btnSize=size)  # theme hook; not "size" (QWidget has a built-in size property)
    if not text:
        b.setProperty("iconOnly", "true")
    if icon_name:
        role = icon_role or ("accent_text" if variant == "primary" else
                             "danger" if variant == "danger" else ICON_MUTED)
        bind_icon(b, icon_name, role, 16, active_role=None if variant == "primary"
                  else ICON_ACTIVE)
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
                size: int = 16, parent: QWidget | None = None) -> QToolButton:
    """Icon-only ghost button (FlipClock toolbar toggle). Icon text_4, text_1 when on."""
    b = QToolButton(parent)
    b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setIconSize(QSize(size, size))
    b.setToolTip(tip(tooltip, shortcut))
    b.setAccessibleName(tooltip)
    b.setCheckable(checkable)
    b.setProperty("icon_name", icon_name)

    def tint(on: bool = False) -> None:
        bind_icon(b, str(b.property("icon_name")), ICON_ACTIVE if on else ICON_MUTED, size,
                  active_role=ICON_ACTIVE)

    tint(False)
    if checkable:
        b.toggled.connect(tint)
    if on_click is not None:
        b.clicked.connect(lambda *_: on_click())
    return b


def set_tool_icon(b: QToolButton, icon_name: str) -> None:
    """Swap a ``tool_button``'s glyph, keeping its tint rules."""
    b.setProperty("icon_name", icon_name)
    bind_icon(b, icon_name, ICON_ACTIVE if b.isChecked() else ICON_MUTED,
              b.iconSize().width(), active_role=ICON_ACTIVE)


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
    lb.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
    return lb


#: Queue state chips: neutral ``role=badge``; status is grey level or border weight,
#: never hue. Failed is the one chip with a red border (docs/brand.md §10).
STATUS_TONE: dict[str, tuple[str, str | None]] = {
    JobStatus.QUEUED.value: ("Queued", "muted"),
    JobStatus.RUNNING.value: ("Running", "accent"),
    JobStatus.DONE.value: ("Done", "success"),
    JobStatus.FAILED.value: ("Failed", "danger"),
    JobStatus.CANCELLED.value: ("Cancelled", "muted"),
    "paused": ("Paused", "info"),
    "held": ("On hold", "info"),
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
    """LTB ``s.divider``: a 1 px ``border_sub`` hairline."""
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
    """LTB ``s.card``: ``surface_2``, hairline edge, radius 16, 24 px padding.

    ``title`` is an uppercase micro-label (``textStyle=label``), like LTB's field
    labels and FlipClock's section labels.
    """

    def __init__(self, title: str | None = None, parent: QWidget | None = None,
                 padding: int = 24, spacing: int = 16) -> None:
        super().__init__(parent)
        self.setProperty("role", "card")
        self.body = vbox(self, (padding, padding, padding, padding), spacing)
        self.title_label: QLabel | None = None
        if title:
            self.head = hbox(spacing=8)
            self.title_label = label(title, "label")
            self.head.addWidget(self.title_label)
            self.head.addStretch(1)
            self.body.addLayout(self.head)

    def add(self, w: QWidget | QLayout, stretch: int = 0) -> None:
        if isinstance(w, QLayout):
            self.body.addLayout(w, stretch)
        else:
            self.body.addWidget(w, stretch)


def field(text: str, control: QWidget | QLayout, *, hint: QWidget | None = None) -> QVBoxLayout:
    """LTB ``Field``: an uppercase label 12 px above its input."""
    lay = vbox(spacing=12)
    lb = label(text, "label")
    lay.addWidget(lb)
    if isinstance(control, QLayout):
        lay.addLayout(control)
    else:
        lay.addWidget(control)
        lb.setBuddy(control)
    if hint is not None:
        lay.addSpacing(-4)
        lay.addWidget(hint)
    return lay


class ResultRow(QWidget):
    """LTB ``ResultRow``: label on the left in text_4, value on the right in text_2."""

    def __init__(self, label_text: str, value: str | QWidget = "",
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = hbox(self, spacing=16)
        self.label = label(label_text, "body")
        self.label.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)
        lay.addWidget(self.label, 0, Qt.AlignmentFlag.AlignTop)
        if isinstance(value, QWidget):
            self.value = value
            lay.addStretch(1)
            lay.addWidget(self.value, 0, Qt.AlignmentFlag.AlignVCenter)
        else:
            self.value = label(value, "value", wrap=True, selectable=True)
            self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
            self.value.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            lay.addWidget(self.value, 1)

    def set_value(self, text: str) -> None:
        if isinstance(self.value, QLabel):
            self.value.setText(text)


class ResultCard(Card):
    """LTB ``Result``: a card of label/value rows with 16 px gaps and hairlines."""

    def __init__(self, title: str | None = None, parent: QWidget | None = None) -> None:
        super().__init__(title, parent)
        self.rows: dict[str, ResultRow] = {}

    def add_row(self, key: str, text: str, value: str | QWidget = "") -> ResultRow:
        r = ResultRow(text, value)
        self.rows[key] = r
        self.add(r)
        return r

    def add_divider(self) -> None:
        self.add(divider())


class EmptyState(QWidget):
    """Plain text, left-aligned: a title, one line of help and optional actions.

    No illustrations (the ``icon_name`` argument is accepted for compatibility).
    """

    def __init__(self, icon_name: str = "", title: str = "", body: str = "",
                 parent: QWidget | None = None, tone: str = "neutral") -> None:
        super().__init__(parent)
        del icon_name, tone
        lay = vbox(self, (0, 8, 0, 8), 8)
        self.title = label(title, "title", wrap=True)
        lay.addWidget(self.title)
        self.body = label(body, "body", wrap=True)
        self.body.setMaximumWidth(460)
        self.body.setVisible(bool(body))
        lay.addWidget(self.body)
        self.actions = hbox(spacing=8)
        self.actions.addStretch(1)
        lay.addSpacing(8)
        lay.addLayout(self.actions)
        lay.addStretch(1)

    def add_action(self, btn: QPushButton) -> None:
        self.actions.insertWidget(self.actions.count() - 1, btn)

    def set_text(self, title: str, body: str = "") -> None:
        self.title.setText(title)
        self.body.setText(body)
        self.body.setVisible(bool(body))


class Segmented(QFrame):
    """LTB ``TabSwitcher`` / FlipClock option toggle.

    A ``surface_1`` track (``border_sub``, radius 10, 3 px inset) holding checkable
    buttons; the selected one gets the ``active`` fill and ``text_1`` label. Left /
    Right arrows move the selection, like a tab list.
    """

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], *, expand: bool = False,
                 accessible: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Segmented")
        self.setAccessibleName(accessible)
        self.setSizePolicy(QSizePolicy.Policy.Expanding if expand else QSizePolicy.Policy.Maximum,
                           QSizePolicy.Policy.Fixed)
        lay = hbox(self, (3, 3, 3, 3), 0)
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        self.buttons: dict[str, QPushButton] = {}
        for key, text in options:
            b = QPushButton(text)
            b.setObjectName("SegmentButton")
            b.setCheckable(True)
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setAccessibleName(f"{accessible}: {text}" if accessible else text)
            if expand:
                b.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            b.clicked.connect(lambda _=False, k=key: self._clicked(k))
            b.installEventFilter(self)
            self.group.addButton(b)
            lay.addWidget(b, 1 if expand else 0)
            self.buttons[key] = b
        self._value = options[0][0] if options else ""
        if options:
            self.buttons[self._value].setChecked(True)

    def value(self) -> str:
        return self._value

    def set_value(self, key: str, emit: bool = False) -> None:
        b = self.buttons.get(key)
        if b is None:
            return
        b.setChecked(True)
        changed = key != self._value
        self._value = key
        if emit and changed:
            self.changed.emit(key)

    def _clicked(self, key: str) -> None:
        self.set_value(key, emit=True)

    def eventFilter(self, obj: object, e: object) -> bool:  # noqa: N802
        if isinstance(e, QKeyEvent) and e.type() == QEvent.Type.KeyPress and e.key() in (
                Qt.Key.Key_Left, Qt.Key.Key_Right):
            keys = list(self.buttons)
            i = keys.index(self._value) + (1 if e.key() == Qt.Key.Key_Right else -1)
            if 0 <= i < len(keys):
                self.set_value(keys[i], emit=True)
                self.buttons[keys[i]].setFocus(Qt.FocusReason.TabFocusReason)
            return True
        return False


class OnOff(Segmented):
    """FlipClock "On | Off" row control with a QCheckBox-like API."""

    toggled = Signal(bool)

    def __init__(self, accessible: str = "", parent: QWidget | None = None,
                 on_text: str = "On", off_text: str = "Off") -> None:
        super().__init__([("on", on_text), ("off", off_text)], accessible=accessible,
                         parent=parent)
        self.set_value("off")
        self.changed.connect(lambda k: self.toggled.emit(k == "on"))

    def isChecked(self) -> bool:  # noqa: N802
        return self.value() == "on"

    def setChecked(self, on: bool) -> None:  # noqa: N802
        self.set_value("on" if on else "off", emit=True)


class CopyButton(QPushButton):
    """LTB ``CopyButton``: copies ``provider()``; the label reads "Copied" for 1.5 s."""

    DONE_MS = 1500

    def __init__(self, provider: Callable[[], str], text: str = "Copy", *,
                 accessible: str | None = None, tooltip: str | None = None,
                 shortcut: KeyLike = None, size: str | None = "sm",
                 on_copied: Callable[[str], object] | None = None,
                 parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.provider = provider
        self.idle_text = text
        self.on_copied = on_copied
        self.setObjectName("CopyButton")
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        if size:
            restyle(self, btnSize=size)
        self.setAccessibleName(accessible or text)
        if tooltip or shortcut:
            self.setToolTip(tip(tooltip or text, shortcut))
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(self.DONE_MS)
        self._timer.timeout.connect(self._reset)
        self.clicked.connect(lambda *_: self.copy())

    def copy(self) -> bool:
        text = self.provider() or ""
        if not text:
            return False
        QGuiApplication.clipboard().setText(text)
        self.setText("Copied")
        restyle(self, done=True)
        self._timer.start()
        if self.on_copied is not None:
            self.on_copied(text)
        return True

    def _reset(self) -> None:
        self.setText(self.idle_text)
        restyle(self, done=False)


class SmoothProgress(QProgressBar):
    """LTB ProgressBar (6 px, ``text_1`` fill on a ``surface_1`` track).

    The value glides to its target in 200 ms (``base``), or jumps when motion is
    reduced.
    """

    SCALE = 1000

    def __init__(self, parent: QWidget | None = None, *, large: bool = False) -> None:
        super().__init__(parent)
        self.setRange(0, self.SCALE)
        self.setValue(0)
        self.setTextVisible(large)
        if large:
            restyle(self, barSize="lg")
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


def keyboard_focus_only(root: QWidget) -> None:
    """Give every button under ``root`` ``Qt.TabFocus`` (focus ring for keyboard use only)."""
    for b in root.findChildren(QAbstractButton):
        if b.focusPolicy() != Qt.FocusPolicy.NoFocus:
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)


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
