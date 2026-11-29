"""Non-blocking toasts with an optional action, stacked bottom-centre.

Flat (``surface_1``, ``border_sub``, radius 10, no shadow) and instant: no fade in
or out, like everything in the ybz design system.
"""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, QTimer
from PySide6.QtWidgets import QFrame, QLabel, QWidget

from quarry.ui.app_state import bind_icon
from quarry.ui.widgets.common import ICON_MUTED, button, hbox

_TONE_ICON = {"success": "check", "danger": "error", "warning": "warning", "info": "info",
              None: "info"}
#: Icon tint per tone: red only for errors (beside legible text_2 copy).
_TONE_ROLE = {"danger": "error", "warning": "text", "success": "text_2"}


class Toast(QFrame):
    def __init__(self, host: ToastHost, text: str, tone: str | None,
                 action: tuple[str, Callable[[], object]] | None, timeout_ms: int) -> None:
        super().__init__(host.parent_widget)
        self.setObjectName("QuarryToast")
        self.host = host
        self.setAccessibleName(text)
        lay = hbox(self, (14, 6, 6, 6), 10)
        ic = QLabel()
        role = _TONE_ROLE.get(tone or "", ICON_MUTED)
        bind_icon(ic, _TONE_ICON.get(tone, "info"), role, 16,
                  setter=lambda i: ic.setPixmap(i.pixmap(16, 16)))
        lay.addWidget(ic)
        self.text = QLabel(text)
        self.text.setWordWrap(True)
        self.text.setMaximumWidth(420)
        self.text.setMinimumWidth(min(420, self.text.fontMetrics().horizontalAdvance(text) + 4))
        lay.addWidget(self.text, 1)
        if action is not None:
            label, fn = action
            act = button(label, variant="ghost", size="sm")
            act.clicked.connect(lambda: (fn(), self.dismiss()))
            act.setProperty("tone", "accent")
            lay.addWidget(act)
            self.action_button = act
        close = button("", "close", variant="ghost", size="sm", tooltip="Dismiss",
                       on_click=self.dismiss)
        lay.addWidget(close)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.dismiss)
        if timeout_ms > 0:
            self.timer.start(timeout_ms)
        self._closing = False

    def enterEvent(self, e: object) -> None:  # noqa: N802
        self.timer.stop()  # don't vanish under the pointer
        super().enterEvent(e)  # type: ignore[arg-type]

    def leaveEvent(self, e: object) -> None:  # noqa: N802
        if not self._closing:
            self.timer.start(2500)
        super().leaveEvent(e)  # type: ignore[arg-type]

    def dismiss(self) -> None:
        if self._closing:
            return
        self._closing = True
        self.hide()
        self.host.remove(self)


class ToastHost(QObject):
    """Positions toasts over ``parent_widget`` and keeps them there on resize."""

    def __init__(self, parent_widget: QWidget) -> None:
        super().__init__(parent_widget)
        self.parent_widget = parent_widget
        self.toasts: list[Toast] = []
        parent_widget.installEventFilter(self)

    def show(self, text: str, tone: str | None = None,
             action: tuple[str, Callable[[], object]] | None = None,
             timeout_ms: int = 5000) -> Toast:
        t = Toast(self, text, tone, action, timeout_ms if action is None else max(timeout_ms,
                                                                                    8000))
        t.adjustSize()
        self.toasts.append(t)
        while len(self.toasts) > 4:
            self.toasts[0].dismiss()
            self.toasts.pop(0)
        self._layout()
        t.raise_()
        t.show()
        return t

    def remove(self, t: Toast) -> None:
        if t in self.toasts:
            self.toasts.remove(t)
        t.deleteLater()
        self._layout()

    def _layout(self) -> None:
        w = self.parent_widget
        y = w.height() - 20
        for t in reversed(self.toasts):
            t.adjustSize()
            y -= t.height()
            t.move((w.width() - t.width()) // 2, y)
            y -= 8

    def eventFilter(self, obj: QObject, e: QEvent) -> bool:  # noqa: N802
        if obj is self.parent_widget and e.type() == QEvent.Type.Resize:
            self._layout()
        return False
