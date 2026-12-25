"""
VU.py — stereo VU meter for RayPlayer.

Design
------
python-vlc's MediaPlayer does not expose decoded PCM through any normal
method (there is no get_audio_level()). The only way to see samples is
libvlc's audio_set_callbacks(), and that call *replaces* VLC's audio
output — you'd have to re-render every sample yourself through a
separate sink (e.g. sounddevice), which is a real risk to playback
quality for a feature that's only supposed to draw some bars.

Instead this module taps the audio a different way: a read-only WASAPI
*loopback* capture of the default speaker, via the `soundcard` package
(pip install soundcard). RayPlayer is already Windows-only (see the
ctypes.windll usage in main.py), so this is a safe assumption. VLC's
own audio path is completely untouched — we are just listening to
what's already hitting the speakers, the same way Windows' own volume
mixer peak meter does.

Trade-off, stated plainly: loopback reflects whatever the OS is
currently outputting, not "this app's stream" specifically. If another
application were also making sound while RayPlayer is paused, a naive
implementation would show that instead of silence. VUMeter avoids this
by explicitly muting on pause/stop rather than relying on there being
no other audio.

Public API (the only class other files should use):

    VUMeter(QWidget)
        .start()   — begin capture (call once playback starts)
        .resume()  — unmute after pause
        .pause()   — mute, keep the capture thread alive
        .stop()    — stop capture entirely, meter drops to zero
        .reset()   — snap bars to zero immediately (e.g. on track change)
"""

from PySide6.QtCore import QThread, Signal, Qt
from PySide6.QtGui import QPainter, QColor, QLinearGradient, QBrush, QPainterPath
from PySide6.QtWidgets import QWidget, QVBoxLayout, QSizePolicy

import numpy as np

import theme


# ---------------------------------------------------------------------------
# Capture thread — owns the loopback device, never touches the Qt GUI thread
# directly. Emits a Qt signal per audio chunk; PySide6 marshals that signal
# across threads automatically (queued connection), so no locks are needed.
# ---------------------------------------------------------------------------

class _LoopbackCaptureThread(QThread):

    levels_ready = Signal(float, float)

    def __init__(self, samplerate=44100, blocksize=1024, parent=None):
        super().__init__(parent)
        self._samplerate = samplerate
        self._blocksize = blocksize
        self._running = False
        self._muted = True

    def set_muted(self, muted: bool):
        self._muted = muted

    def stop(self):
        self._running = False

    def run(self):
        self._running = True

        # Imported here rather than at module level: `soundcard`
        # initializes COM on whichever thread first imports it. If
        # that happened at module load time, it would run on the main
        # thread — before QApplication gets a chance to initialize COM
        # itself — and the two would fight over the thread's apartment
        # mode (RPC_E_CHANGED_MODE). Importing inside run() confines
        # soundcard's COM state to this background thread only.
        try:
            import soundcard
        except Exception:
            # `soundcard` isn't installed (pip install soundcard).
            self.levels_ready.emit(0.0, 0.0)
            return

        try:
            speaker = soundcard.default_speaker()
            mic = soundcard.get_microphone(
                id=str(speaker.name),
                include_loopback=True,
            )
        except Exception:
            # No usable loopback device (e.g. no default output device).
            # Fail quietly — the meter simply stays at zero rather than
            # crashing playback over a cosmetic feature.
            self.levels_ready.emit(0.0, 0.0)
            return

        try:
            with mic.recorder(
                samplerate=self._samplerate,
                channels=2,
                blocksize=self._blocksize,
            ) as recorder:

                while self._running:
                    data = recorder.record(numframes=self._blocksize)

                    if self._muted or data is None or len(data) == 0:
                        self.levels_ready.emit(0.0, 0.0)
                        continue

                    left = float(np.abs(data[:, 0]).max())

                    if data.shape[1] > 1:
                        right = float(np.abs(data[:, 1]).max())
                    else:
                        right = left

                    self.levels_ready.emit(
                        min(left, 1.0),
                        min(right, 1.0),
                    )

        except Exception:
            # Device was unplugged, default output changed, etc. Don't
            # take the app down over a meter.
            self.levels_ready.emit(0.0, 0.0)


# ---------------------------------------------------------------------------
# Drawing widget — pure painting, no audio knowledge. Fast attack (jumps
# straight to a louder sample), slower linear decay (classic VU ballistics).
# ---------------------------------------------------------------------------

class _VUBarWidget(QWidget):

    DECAY_PER_TICK = 0.045   # ~500ms to fall from full to empty at ~23ms/tick
    ROW_RADIUS = 3           # modest rounding on the bar ends, not a pill
    ROW_GAP = 4

    # Persona 3-inspired blue: deep navy into a brighter electric blue.
    # This gradient is scoped to the VU fill only — nothing else in the
    # UI uses it.
    FILL_GRADIENT_STOPS = (
        (0.0, "#0B1E3F"),
        (0.55, "#1E5FA8"),
        (1.0, "#4FC3F7"),
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self._left = 0.0
        self._right = 0.0
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setFixedHeight(44)
        self.setAttribute(Qt.WA_OpaquePaintEvent, False)

    def apply_levels(self, left: float, right: float):
        self._left = left if left > self._left else max(
            0.0, self._left - self.DECAY_PER_TICK
        )
        self._right = right if right > self._right else max(
            0.0, self._right - self.DECAY_PER_TICK
        )
        self.update()

    def reset(self):
        self._left = 0.0
        self._right = 0.0
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setPen(Qt.NoPen)

        row_height = (self.height() - self.ROW_GAP) / 2

        self._paint_row(painter, self._left, 0, row_height)
        self._paint_row(painter, self._right, row_height + self.ROW_GAP, row_height)

        painter.end()

    def _paint_row(self, painter, level, y, height):
        track_width = self.width()
        if track_width <= 0:
            return

        # Rounded track, clipped so the fill's square edge never pokes
        # out past the rounded ends.
        painter.save()
        clip_path = QPainterPath()
        clip_path.addRoundedRect(
            0.0, y, track_width, height, self.ROW_RADIUS, self.ROW_RADIUS
        )
        painter.setClipPath(clip_path)

        painter.setBrush(QColor(theme.SURFACE_ALT))
        painter.drawRect(0, int(y), int(track_width), int(height))

        fill_width = track_width * level
        if fill_width > 0:
            gradient = QLinearGradient(0.0, 0.0, track_width, 0.0)
            for stop, color in self.FILL_GRADIENT_STOPS:
                gradient.setColorAt(stop, QColor(color))

            painter.setBrush(QBrush(gradient))
            painter.drawRect(0, int(y), int(fill_width), int(height))

        painter.restore()


# ---------------------------------------------------------------------------
# Public widget — the only class ui.py / main.py should touch.
# ---------------------------------------------------------------------------

class VUMeter(QWidget):

    def __init__(self, parent=None):
        super().__init__(parent)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        self._bars = _VUBarWidget()
        layout.addWidget(self._bars)

        self._thread = None

    def start(self):
        """Begin loopback capture. Safe to call repeatedly (e.g. once
        per track) — a running thread is reused rather than restarted."""
        if self._thread is None:
            self._thread = _LoopbackCaptureThread()
            self._thread.levels_ready.connect(self._bars.apply_levels)
            self._thread.start()
        self.resume()

    def resume(self):
        if self._thread is not None:
            self._thread.set_muted(False)

    def pause(self):
        """Mute the meter without tearing down the capture thread, so
        resuming playback doesn't pay the cost of reopening the device."""
        if self._thread is not None:
            self._thread.set_muted(True)

    def stop(self):
        """Stop capture entirely and drop the bars to zero. Call on
        playback stop / end of queue / application shutdown."""
        if self._thread is not None:
            self._thread.stop()
            self._thread.wait(500)
            self._thread.deleteLater()
            self._thread = None
        self._bars.reset()

    def reset(self):
        """Snap the bars to zero immediately, without waiting for decay
        — used on track change so the old track's tail doesn't linger."""
        self._bars.reset()
