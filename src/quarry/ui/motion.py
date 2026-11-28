"""Motion helpers bound to the brand MOTION tokens, with reduced-motion support."""

from __future__ import annotations

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QObject,
    QPoint,
    QPropertyAnimation,
    QVariantAnimation,
)
from PySide6.QtWidgets import QGraphicsOpacityEffect, QWidget

from quarry.ui.theme import MOTION

_reduced = False


def set_reduced_motion(on: bool) -> None:
    global _reduced
    _reduced = bool(on)


def reduced_motion() -> bool:
    return _reduced


def duration(token: str) -> int:
    """Duration in ms for a MOTION token ("instant", "fast", "base", "slow"), 0 if reduced."""
    return 0 if _reduced else int(getattr(MOTION, token))


def easing(name: str) -> QEasingCurve:
    return QEasingCurve(getattr(QEasingCurve.Type, name))


def fade_in(widget: QWidget, token: str = "base", slide: int = 0) -> None:
    """Fade (and optionally slide up by ``slide`` px) a widget into view."""
    ms = duration(token)
    widget.show()
    if ms <= 0:
        widget.setGraphicsEffect(None)
        return
    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(0.0)
    widget.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", widget)
    anim.setDuration(ms)
    anim.setStartValue(0.0)
    anim.setEndValue(1.0)
    anim.setEasingCurve(easing(MOTION.ease_out))
    anim.finished.connect(lambda: _clear_effect(widget, eff))
    anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
    if slide:
        end = widget.pos()
        pos = QPropertyAnimation(widget, b"pos", widget)
        pos.setDuration(ms)
        pos.setStartValue(end + QPoint(0, slide))
        pos.setEndValue(end)
        pos.setEasingCurve(easing(MOTION.ease_out))
        pos.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)


def fade_out(widget: QWidget, token: str = "base", on_done: object = None) -> None:
    """Fade out (20% faster than entering), then hide and call ``on_done``."""
    ms = int(duration(token) * 0.8)

    def done() -> None:
        widget.hide()
        widget.setGraphicsEffect(None)
        if callable(on_done):
            on_done()

    if ms <= 0:
        done()
        return
    eff = QGraphicsOpacityEffect(widget)
    eff.setOpacity(1.0)
    widget.setGraphicsEffect(eff)
    anim = QPropertyAnimation(eff, b"opacity", widget)
    anim.setDuration(ms)
    anim.setStartValue(1.0)
    anim.setEndValue(0.0)
    anim.setEasingCurve(easing(MOTION.ease_in))
    anim.finished.connect(done)
    anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)


def _clear_effect(widget: QWidget, eff: QGraphicsOpacityEffect) -> None:
    try:
        if widget.graphicsEffect() is eff:
            widget.setGraphicsEffect(None)
    except RuntimeError:
        pass


def animate_value(owner: QObject, start: float, end: float, setter: object,
                  token: str = "base", curve: str | None = None) -> QVariantAnimation | None:
    """Drive ``setter(value)`` from start to end; immediate when motion is reduced."""
    ms = duration(token)
    if ms <= 0 or start == end:
        setter(end)  # type: ignore[operator]
        return None
    anim = QVariantAnimation(owner)
    anim.setDuration(ms)
    anim.setStartValue(float(start))
    anim.setEndValue(float(end))
    anim.setEasingCurve(easing(curve or MOTION.ease_in_out))
    anim.valueChanged.connect(setter)
    anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim
