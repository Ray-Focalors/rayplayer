"""Smooth wheel scrolling, panel crossfades and the song-change wipe."""

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QObject,
    QPropertyAnimation,
    Qt,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QWidget,
)

SCROLL_MS = 180      # length of one scroll glide
NOTCH_PX = 90        # distance per mouse-wheel notch
FADE_MS = 160        # panel show / hide

WIPE_MS = 220        # each half of a song change: cover, then reveal
WIPE_COLOR = "#E85D83"
WIPE_EDGE_COLOR = "#0A0809"
WIPE_EDGE_PX = 6


class SmoothScroller(QObject):
    """Turns mouse-wheel steps into short glides. Touchpads that report
    pixel distances, and Ctrl/Shift/Alt scrolling, keep Qt's behaviour."""

    def __init__(self, area):
        super().__init__(area)
        self.bar = area.verticalScrollBar()
        self.target = 0

        self.anim = QPropertyAnimation(self.bar, b"value", self)
        self.anim.setDuration(SCROLL_MS)
        self.anim.setEasingCurve(QEasingCurve.OutCubic)

        # Dragging the bar or a rebuilt list must not be fought.
        self.bar.sliderPressed.connect(self.anim.stop)
        self.bar.rangeChanged.connect(lambda *_: self.anim.stop())

        area.viewport().installEventFilter(self)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.MouseButtonPress:
            self.anim.stop()
            return False

        if (
            event.type() != QEvent.Wheel
            or not event.pixelDelta().isNull()
            or event.modifiers() != Qt.NoModifier
        ):
            return False

        delta = event.angleDelta().y()

        if not delta:
            return False

        running = self.anim.state() == QPropertyAnimation.Running
        current = self.bar.value()
        start = self.target if running else current

        # Changing direction starts from where the view is now.
        if running and (self.target - current) * delta > 0:
            start = current

        lines = QApplication.wheelScrollLines() / 3
        target = round(start - delta / 120 * NOTCH_PX * lines)
        target = max(self.bar.minimum(), min(target, self.bar.maximum()))

        if target == current and not running:
            return False             # at the end: behave as before

        self.target = target
        self.anim.stop()
        self.anim.setStartValue(current)
        self.anim.setEndValue(target)
        self.anim.start()
        event.accept()
        return True


def smooth_scroll(*areas):
    for area in areas:
        if isinstance(area, QAbstractItemView):
            # Lists scroll row by row by default, which cannot glide.
            area.setVerticalScrollMode(QAbstractItemView.ScrollPerPixel)

        SmoothScroller(area)


class _Fade(QWidget):
    """A picture of the old layout that fades away over the new one."""

    def __init__(self, window):
        super().__init__(window)
        self.picture = window.grab()
        self.opacity = 1.0

        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setGeometry(window.rect())

        self.anim = QVariantAnimation(self)
        self.anim.setStartValue(1.0)
        self.anim.setEndValue(0.0)
        self.anim.setDuration(FADE_MS)
        self.anim.setEasingCurve(QEasingCurve.OutQuad)
        self.anim.valueChanged.connect(self._step)
        self.anim.finished.connect(self._finish)

    def _step(self, value):
        self.opacity = value
        self.update()

    def _finish(self):
        self.hide()
        self.setParent(None)
        self.deleteLater()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setOpacity(self.opacity)
        painter.drawPixmap(0, 0, self.picture)


def crossfade(window, change):
    """Run `change()` (which shows or hides something) with a fade."""

    # A second click during a fade starts over from the real layout.
    for old in window.findChildren(_Fade, options=Qt.FindDirectChildrenOnly):
        old._finish()

    if not window.isVisible():
        change()
        return

    fade = _Fade(window)
    change()
    fade.raise_()
    fade.show()
    fade.anim.start()



class _ObjectWipe(QWidget):
    """Independent wipe overlay for one Now Playing object."""

    def __init__(self, target):
        super().__init__(target)
        self._position = 0.0

        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WA_NoSystemBackground)

        self.hide()

    def fit(self):
        self.setGeometry(self.parentWidget().rect())

    def set_position(self, position):
        self._position = position
        self.fit()
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        x = round(self._position * self.width())
        width = self.width()
        height = self.height()

        painter.fillRect(
            x, 0, width, height, QColor(WIPE_COLOR)
        )

        for edge in (x, x + width - WIPE_EDGE_PX):
            painter.fillRect(
                edge, 0, WIPE_EDGE_PX, height,
                QColor(WIPE_EDGE_COLOR)
            )


class NowPlayingWipe:
    """Synchronised, independent wipes for Now Playing objects."""

    def __init__(self, page, widgets):
        self.page = page
        self.overlays = [_ObjectWipe(widget) for widget in widgets]

        self.direction = 1
        self._pending = None
        self._position = 0.0

        self.anim = QVariantAnimation()
        self.anim.valueChanged.connect(self._move)
        self.anim.finished.connect(self._finished)

    def switch(self, show_song, direction, animate=True):
        if not self.page.isVisible():
            self._stop()
            show_song()
            return

        # Replace the pending song if another switch happens
        # while the objects are still being covered.
        if self._pending is not None:
            self._pending = show_song
            self.direction = direction
            return

        if not animate:
            show_song()
            return

        self._pending = show_song
        self.direction = direction

        start = self._position if any(
            overlay.isVisible() for overlay in self.overlays
        ) else float(direction)

        self._fit()
        self._run(start, 0.0, QEasingCurve.InCubic)

        for overlay in self.overlays:
            overlay.set_position(start)
            overlay.show()
            overlay.raise_()

    def _fit(self):
        for overlay in self.overlays:
            overlay.fit()

    def _move(self, value):
        self._position = value

        for overlay in self.overlays:
            overlay.set_position(value)

    def _run(self, start, end, curve):
        self.anim.stop()
        self.anim.setStartValue(float(start))
        self.anim.setEndValue(float(end))
        self.anim.setDuration(
            max(80, round(WIPE_MS * abs(end - start)))
        )
        self.anim.setEasingCurve(curve)
        self.anim.start()

    def _finished(self):
        if self._pending is None:
            for overlay in self.overlays:
                overlay.hide()
            return

        show_song, self._pending = self._pending, None

        self._position = 0.0
        show_song()
        self._fit()

        self._run(
            0.0, -self.direction, QEasingCurve.OutCubic
        )

    def _stop(self):
        self._pending = None
        self.anim.stop()

        for overlay in self.overlays:
            overlay.hide()

        self._position = 0.0
