"""Motion: short, eased transitions so the window changes smoothly instead of
snapping (0.45.0).

Every animation here is owned by the widget it moves, registered so the window
can stop them all before widgets are destroyed (an animation driving a deleted
widget is a use-after-free), and safe to start while another is running.
Durations stay short (~200-280 ms) - motion should explain a change, never
make the person wait for it.
"""

from __future__ import annotations

import weakref

import shiboken6
from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QTimer, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QGraphicsDropShadowEffect,
    QGraphicsOpacityEffect,
    QLabel,
    QWidget,
)

EASE = QEasingCurve.OutCubic
EASE_IN_OUT = QEasingCurve.InOutCubic

_RUNNING: "weakref.WeakSet[QPropertyAnimation]" = weakref.WeakSet()


def stop_all() -> None:
    for animation in list(_RUNNING):
        try:
            if shiboken6.isValid(animation):
                animation.stop()
        except (RuntimeError, ReferenceError):
            pass


def _start(animation: QPropertyAnimation) -> QPropertyAnimation:
    _RUNNING.add(animation)
    animation.start(QPropertyAnimation.DeleteWhenStopped)
    return animation


def crossfade(widget: QWidget, duration: int = 240) -> None:
    """Call BEFORE changing what `widget` shows: a snapshot of the current look is
    laid over it and faded out, so the new content appears through it.

    Snapshot-based on purpose: it needs no cooperation from the child widgets
    (page renders, lists, the whole window on a theme switch) and never leaves a
    graphics effect behind on them."""
    if not shiboken6.isValid(widget) or not widget.isVisible() or widget.width() < 4 or widget.height() < 4:
        return
    previous = getattr(widget, "_crossfade_overlay", None)
    if previous is not None and shiboken6.isValid(previous):
        previous.deleteLater()
    overlay = QLabel(widget)
    overlay.setPixmap(widget.grab())
    overlay.setGeometry(widget.rect())
    overlay.setAttribute(Qt.WA_TransparentForMouseEvents)
    overlay.show()
    overlay.raise_()
    widget._crossfade_overlay = overlay
    effect = QGraphicsOpacityEffect(overlay)
    effect.setOpacity(1.0)
    overlay.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"opacity", overlay)
    animation.setDuration(duration)
    animation.setStartValue(1.0)
    animation.setEndValue(0.0)
    animation.setEasingCurve(EASE_IN_OUT)
    animation.finished.connect(lambda: overlay.deleteLater() if shiboken6.isValid(overlay) else None)
    _start(animation)


def reveal(widget: QWidget, show: bool, height: int, duration: int = 230) -> None:
    """Expand a panel open (or fold it shut) instead of popping it in."""
    if not shiboken6.isValid(widget):
        return
    running = getattr(widget, "_reveal", None)
    if running is not None and shiboken6.isValid(running):
        running.stop()
    start = widget.height() if widget.isVisible() else 0
    if show:
        widget.setMaximumHeight(max(start, 0))
        widget.setVisible(True)
    animation = QPropertyAnimation(widget, b"maximumHeight", widget)
    animation.setDuration(duration)
    animation.setStartValue(start)
    animation.setEndValue(height if show else 0)
    animation.setEasingCurve(EASE)

    def done() -> None:
        if not shiboken6.isValid(widget):
            return
        widget.setMaximumHeight(height)
        if not show:
            widget.setVisible(False)
        widget._reveal = None

    animation.finished.connect(done)
    widget._reveal = animation
    _start(animation)


def glow(widget: QWidget, colour: str, duration: int = 520) -> None:
    """A soft halo that swells and fades - acknowledges a decision on a card.
    Skipped when the widget already carries another effect (a fade in progress)."""
    if not shiboken6.isValid(widget) or widget.graphicsEffect() is not None:
        return
    effect = QGraphicsDropShadowEffect(widget)
    effect.setOffset(0, 0)
    effect.setColor(QColor(colour))
    effect.setBlurRadius(0)
    widget.setGraphicsEffect(effect)
    animation = QPropertyAnimation(effect, b"blurRadius", widget)
    animation.setDuration(duration)
    animation.setKeyValueAt(0.0, 0.0)
    animation.setKeyValueAt(0.35, 26.0)
    animation.setKeyValueAt(1.0, 0.0)
    animation.setEasingCurve(EASE_IN_OUT)

    def done() -> None:
        if shiboken6.isValid(widget) and widget.graphicsEffect() is effect:
            widget.setGraphicsEffect(None)

    animation.finished.connect(done)
    _start(animation)


def later(callback, ms: int = 0) -> None:
    QTimer.singleShot(ms, callback)
