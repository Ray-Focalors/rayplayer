import glob
import hashlib
import os

import numpy as np

from PySide6.QtCore import QThread, QTimer, Signal, Qt
from PySide6.QtGui import QPainter, QColor, QPen, QPainterPath
from PySide6.QtWidgets import QWidget, QSizePolicy

import theme

ANALYSIS_VERSION = 1      # bump when the stored format/analysis changes
WAVE_RATE = 8000          # stored samples per second (mono, float16)
CHUNK_FRAMES = 65536


def _analyze(path):
    """Decode in chunks and keep a compact 8 kHz mono waveform."""
    import soundfile as sf

    parts = []

    with sf.SoundFile(path) as f:
        ratio = f.samplerate / WAVE_RATE
        src_pos = 0
        next_j = 0

        for block in f.blocks(
            blocksize=CHUNK_FRAMES,
            dtype="float32",
            always_2d=True
        ):
            n = len(block)
            mono = block.mean(axis=1)

            last_j = int(np.ceil((src_pos + n) / ratio))
            j = np.arange(next_j, last_j)

            idx = (j * ratio).astype(np.int64) - src_pos
            idx = np.clip(idx, 0, n - 1)

            parts.append(mono[idx].astype(np.float16))

            next_j = last_j
            src_pos += n

    if not parts:
        return np.zeros(1, dtype=np.float16)

    return np.concatenate(parts)


def load_or_build_waveform(song, cache_dir):
    st = os.stat(song)

    stem = hashlib.sha1(
        os.path.abspath(song).encode("utf-8")
    ).hexdigest()[:16]

    final = os.path.join(
        cache_dir,
        f"{stem}_{st.st_size}_{st.st_mtime_ns}_v{ANALYSIS_VERSION}.npy"
    )

    # Valid cache: same path, size, mtime and analysis version.
    if os.path.exists(final):
        try:
            return np.load(final, mmap_mode="r")
        except Exception:
            pass  # corrupt -> rebuild

    data = _analyze(song)

    # Write to a temp file, then atomically commit.
    tmp = final + ".tmp"

    with open(tmp, "wb") as f:
        np.save(f, data)

    os.replace(tmp, final)

    # Remove outdated caches of the same track.
    for old in glob.glob(os.path.join(cache_dir, stem + "_*.npy")):
        if old != final:
            try:
                os.remove(old)
            except OSError:
                pass

    return data


class WaveformAnalyzer(QThread):
    ready = Signal(str, object)

    def __init__(self, song, cache_dir, parent=None):
        super().__init__(parent)
        self.song = song
        self.cache_dir = cache_dir

    def run(self):
        try:
            data = load_or_build_waveform(self.song, self.cache_dir)
        except Exception:
            data = np.zeros(1, dtype=np.float16)

        self.ready.emit(self.song, data)


class WaveformVisualizer(QWidget):

    BUFFER_SIZE = 2048
    COLOR = "#E85D83"

    def __init__(self, parent=None):
        super().__init__(parent)

        self._samples = np.zeros(
            self.BUFFER_SIZE,
            dtype=np.float32
        )

        self._data = None
        self._position = lambda: -1

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

        self.setSizePolicy(
            QSizePolicy.Expanding,
            QSizePolicy.Fixed
        )

        self.setFixedHeight(76)

    def set_data(self, data, position_fn):
        """data: precomputed waveform; position_fn: returns VLC time in ms."""
        self._data = data
        self._position = position_fn
        self.reset()

    def start(self):
        if self._data is not None:
            self._timer.start()

    def resume(self):
        if self._data is not None:
            self._timer.start()

    def pause(self):
        self._timer.stop()
        self.reset()

    def stop(self):
        self._timer.stop()
        self._data = None
        self.reset()

    def reset(self):
        self._samples.fill(0)
        self.update()

    def _tick(self):
        data = self._data
        pos_ms = self._position()

        if data is None or pos_ms < 0:
            return

        end = int(pos_ms * WAVE_RATE / 1000)
        start = end - self.BUFFER_SIZE

        lo = max(start, 0)
        hi = min(end, len(data))

        window = np.zeros(self.BUFFER_SIZE, dtype=np.float32)

        if hi > lo:
            seg = np.asarray(data[lo:hi], dtype=np.float32)
            offset = lo - start
            window[offset:offset + len(seg)] = seg

        self._samples[:] = window
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)

        painter.setRenderHint(
            QPainter.RenderHint.Antialiasing,
            True
        )

        width = self.width()
        height = self.height()

        center_y = height / 2

        # Subtle center reference line.
        line_color = QColor(theme.TEXT)
        line_color.setAlpha(30)

        painter.setPen(
            QPen(line_color, 1)
        )

        painter.drawLine(
            0,
            int(center_y),
            width,
            int(center_y)
        )

        if width <= 0:
            return

        # Map the buffered audio samples across the widget.
        indices = np.linspace(
            0,
            self.BUFFER_SIZE - 1,
            width,
            dtype=int
        )

        visible = self._samples[indices]

        # Keep the waveform within the widget boundaries.
        amplitude = height * 0.5
        values = np.clip(visible * 4, -1.0, 1.0)

        path = QPainterPath()

        path.moveTo(
            0,
            center_y - float(values[0]) * amplitude
        )

        for x in range(1, width):
            y = center_y - float(values[x]) * amplitude
            path.lineTo(x, y)

        # Soft glow underneath the main line.
        glow_pen = QPen(
            QColor(232, 93, 131, 55),
            5
        )
        glow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        glow_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        painter.setPen(glow_pen)
        painter.drawPath(path)

        # Main waveform.
        main_pen = QPen(
            QColor(self.COLOR),
            1.8
        )
        main_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        main_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

        painter.setPen(main_pen)
        painter.drawPath(path)

        painter.end()
