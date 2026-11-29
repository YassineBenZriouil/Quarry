"""Motion helpers bound to the MOTION tokens, with reduced-motion support.

The ybz design system has no entrance animations: content appears. What moves is
small and fast (all ≤ 200 ms here): colour changes, the progress fill, the sidebar
width, and the error shake (250 ms, ±5 px, two oscillations, linear) on invalid
input. Reduced motion (the in-app setting *or* the OS setting) makes all of them
instant, and the shake does nothing.
"""

from __future__ import annotations

import contextlib
import subprocess
import sys
from functools import lru_cache

from PySide6.QtCore import (
    QAbstractAnimation,
    QEasingCurve,
    QObject,
    QPoint,
    QVariantAnimation,
)
from PySide6.QtWidgets import QWidget

from quarry.ui.theme import MOTION

_app_setting = False


@lru_cache(maxsize=1)
def os_prefers_reduced_motion() -> bool:
    """The OS "reduce motion" / "show animations" setting, where it can be read.

    Qt doesn't expose it, so it is read per platform: macOS Accessibility ▸ Display
    ▸ Reduce motion, Windows "Show animations in Windows" (SPI_GETCLIENTAREAANIMATION)
    and GNOME's ``enable-animations``. Any failure means "no preference".
    """
    try:
        if sys.platform == "darwin":
            out = subprocess.run(
                ["defaults", "read", "com.apple.universalaccess", "reduceMotion"],
                capture_output=True, text=True, timeout=1.5, check=False)
            return out.stdout.strip() == "1"
        if sys.platform.startswith("win"):
            import ctypes

            enabled = ctypes.c_int(1)
            spi_get_client_area_animation = 0x1042
            ok = ctypes.windll.user32.SystemParametersInfoW(  # type: ignore[attr-defined]
                spi_get_client_area_animation, 0, ctypes.byref(enabled), 0)
            return bool(ok) and not enabled.value
        out = subprocess.run(
            ["gsettings", "get", "org.gnome.desktop.interface", "enable-animations"],
            capture_output=True, text=True, timeout=1.5, check=False)
        return out.stdout.strip() == "false"
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return False


def set_reduced_motion(on: bool) -> None:
    """The in-app "Reduce motion" setting. The OS setting is always honoured too."""
    global _app_setting
    _app_setting = bool(on)


def reduced_motion() -> bool:
    return _app_setting or os_prefers_reduced_motion()


def duration(token: str) -> int:
    """Duration in ms for a MOTION token ("instant", "fast", "base", "slow"), 0 if reduced."""
    return 0 if reduced_motion() else int(getattr(MOTION, token))


def easing(name: str) -> QEasingCurve:
    return QEasingCurve(getattr(QEasingCurve.Type, name))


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


def shake(widget: QWidget) -> QVariantAnimation | None:
    """LTB's error shake: 250 ms, ±5 px horizontally, two oscillations, linear.

    Used when an input becomes invalid. Does nothing with reduced motion or while a
    shake is already running on ``widget``.
    """
    if reduced_motion() or not widget.isVisible():
        return None
    running = widget.property("_quarry_shaking")
    if running:
        return None
    origin = QPoint(widget.pos())
    d = MOTION.shake_distance
    anim = QVariantAnimation(widget)
    anim.setDuration(MOTION.shake)
    anim.setStartValue(0.0)
    for t, v in ((0.125, -d), (0.375, d), (0.625, -d), (0.875, d)):
        anim.setKeyValueAt(t, float(v))
    anim.setEndValue(0.0)
    anim.setEasingCurve(easing(MOTION.ease_linear))
    anim.valueChanged.connect(lambda v: widget.move(origin.x() + round(float(v)), origin.y()))

    def done() -> None:
        with contextlib.suppress(RuntimeError):
            widget.move(origin)
            widget.setProperty("_quarry_shaking", False)

    anim.finished.connect(done)
    widget.setProperty("_quarry_shaking", True)
    anim.start(QAbstractAnimation.DeletionPolicy.DeleteWhenStopped)
    return anim
