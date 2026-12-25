# player_controls.py

from PySide6.QtWidgets import QSlider
from PySide6.QtCore import Qt, QTimer


class ClickableSlider(QSlider):

    def mousePressEvent(self, event):

        if event.button() == Qt.LeftButton:

            value = self.minimum() + (
                (
                    self.maximum()
                    - self.minimum()
                )
                * event.position().x()
            ) / self.width()

            self.setValue(int(value))

            self.sliderMoved.emit(
                int(value)
            )

        super().mousePressEvent(event)

def preview_position(player_window, value):

    player_window.pending_seek = value

    if not player_window.user_dragging:
        perform_seek(player_window)
    else:
        player_window.seek_timer.start(50)

def perform_seek(player_window):

    if player_window.song_length <= 0:
        return

    seek_time = int(
        (player_window.pending_seek / 100)
        * player_window.song_length
    )

    player_window.player.set_time(
        seek_time * 1000
    )

def setup_progressbar(player_window):

    player_window.user_dragging = False
    player_window.pending_seek = 0

    player_window.seek_timer = QTimer()
    player_window.seek_timer.setSingleShot(True)

    player_window.seek_timer.timeout.connect(
        lambda: perform_seek(player_window)
    )

    player_window.progress.sliderMoved.connect(
        lambda value: preview_position(
            player_window,
            value
        )
    )

    player_window.progress.sliderPressed.connect(
        lambda: pause_progress_updates(
            player_window
        )
    )

    player_window.progress.sliderReleased.connect(
        lambda: resume_progress_updates(
            player_window
        )
    )

    player_window.progress.valueChanged.connect(
        lambda value: setattr(player_window, "pending_seek", value)
    )

def pause_progress_updates(player_window):

    player_window.user_dragging = True


def resume_progress_updates(player_window):

    player_window.user_dragging = False

    if player_window.seek_timer.isActive():
        player_window.seek_timer.stop()
        perform_seek(player_window) 