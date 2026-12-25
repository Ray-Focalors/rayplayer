import os

from PySide6.QtWidgets import (
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QCheckBox,
    QPushButton,
    QComboBox,
    QGroupBox,
)

from PySide6.QtCore import Qt, QPoint
from storage import DEFAULT_SETTINGS
import theme

APP_DIR = os.path.dirname(os.path.abspath(__file__))


def _find_info_icon():
    for folder in ("icons", os.path.join("assets", "icons")):
        path = os.path.join(APP_DIR, folder, "question.svg")

        if os.path.isfile(path):
            return path

    return None

VISUALIZER_OPTIONS = (
    ("Waveform", "waveform"),
    ("VU Meter", "vu"),
    ("Off", "off"),
)


class InfoIcon(QLabel):

    def __init__(self, text):
        super().__init__()

        self.info_text = text
        self._popup = None

        self.setFixedSize(18, 18)
        self.setAlignment(Qt.AlignCenter)
        self.setCursor(Qt.WhatsThisCursor)

        path = _find_info_icon()

        if path:
            # Tinted, so a black SVG stays visible on the dark theme.
            self.setPixmap(theme.icon(path, "#9A9A9A").pixmap(16, 16))
            self.setStyleSheet("background: transparent; border: none;")
        else:
            # No file: draw a round "i" so the button never disappears.
            print("info.svg not found in", APP_DIR)
            self.setText("i")
            self.setStyleSheet(
                "QLabel {"
                " color: #9A9A9A;"
                " background: transparent;"
                " border: 1px solid #9A9A9A;"
                " border-radius: 9px;"
                " font-size: 11px;"
                " font-weight: bold;"
                " padding: 0px;"
                "}"
            )

    def enterEvent(self, event):

        super().enterEvent(event)

        parent = self.window()

        if self._popup is None:
            popup = QLabel(self.info_text, parent)
            popup.setAttribute(Qt.WA_TransparentForMouseEvents)
            popup.setStyleSheet(
                "QLabel {"
                " color: #F2F2F2;"
                " background-color: #1C1C1C;"
                " border: 1px solid #E53935;"
                " border-radius: 4px;"
                " padding: 5px 10px;"
                " font-size: 13px;"
                "}"
            )
            popup.adjustSize()
            self._popup = popup

        pos = self.mapTo(
            parent,
            QPoint(self.width() + 8, (self.height() - self._popup.height()) // 2)
        )

        self._popup.move(pos)
        self._popup.raise_()
        self._popup.show()

    def leaveEvent(self, event):

        super().leaveEvent(event)

        if self._popup is not None:
            self._popup.hide()

    def hideEvent(self, event):

        super().hideEvent(event)

        if self._popup is not None:
            self._popup.hide()


def _row_with_info(checkbox, info_text):
    row = QHBoxLayout()
    row.setSpacing(8)
    row.addWidget(checkbox)
    row.addWidget(InfoIcon(info_text))
    row.addStretch()
    return row


NOT_ADDED_YET = "we didnt add this yet"


class SettingsTab(QWidget):

    def __init__(self):
        super().__init__()
        self.setup_ui()

    def setup_ui(self):

        layout = QVBoxLayout()
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(18)

        # -----------------
        # Playback
        # -----------------

        playback_box = QGroupBox("Playback")
        playback_layout = QVBoxLayout()
        playback_layout.setSpacing(4)

        self.remember_song = QCheckBox("Remember last song")
        self.skip_silence = QCheckBox("Skip silence")

        playback_layout.addWidget(self.remember_song)
        playback_layout.addLayout(
            _row_with_info(self.skip_silence, NOT_ADDED_YET)
        )

        playback_box.setLayout(playback_layout)

        # -----------------
        # Discord RPC
        # -----------------

        rpc_box = QGroupBox("Discord Rich Presence")
        rpc_layout = QVBoxLayout()
        rpc_layout.setSpacing(4)

        self.rpc_enabled = QCheckBox("Enable Discord RPC")
        self.show_cover = QCheckBox("Show album cover")

        rpc_layout.addWidget(self.rpc_enabled)
        rpc_layout.addLayout(
            _row_with_info(self.show_cover, NOT_ADDED_YET)
        )

        rpc_box.setLayout(rpc_layout)

        # -----------------
        # Visualizer
        # -----------------

        visualizer_box = QGroupBox("Visualizer")
        visualizer_layout = QHBoxLayout()
        visualizer_layout.setSpacing(10)

        visualizer_label = QLabel("Style")
        visualizer_label.setProperty("role", "metadata")

        self.visualizer_select = QComboBox()

        for label, value in VISUALIZER_OPTIONS:
            self.visualizer_select.addItem(label, value)

        visualizer_layout.addWidget(visualizer_label)
        visualizer_layout.addWidget(self.visualizer_select)
        visualizer_layout.addStretch()

        visualizer_box.setLayout(visualizer_layout)

        # Cover option only makes sense while RPC is on.
        self.rpc_enabled.toggled.connect(self.show_cover.setEnabled)

        # -----------------
        # Buttons
        # -----------------
        # Save is the action that actually commits a change — it's the
        # only one of the three that gets primary styling. Reset and
        # Back are reversible / low-stakes, so they stay secondary.

        button_layout = QHBoxLayout()
        button_layout.setSpacing(8)
        button_layout.addStretch()

        self.back_button = QPushButton("Back")
        self.reset_button = QPushButton("Reset")

        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("primary")

        button_layout.addWidget(self.back_button)
        button_layout.addWidget(self.reset_button)
        button_layout.addWidget(self.save_button)

        # Add everything

        layout.addWidget(playback_box)
        layout.addWidget(rpc_box)
        layout.addWidget(visualizer_box)
        layout.addStretch()
        layout.addLayout(button_layout)

        self.setLayout(layout)

        self.set_settings(DEFAULT_SETTINGS)

    # -----------------
    # Settings <-> widgets
    # -----------------

    def get_settings(self):
        return {
            "remember_song": self.remember_song.isChecked(),
            "skip_silence": self.skip_silence.isChecked(),
            "rpc_enabled": self.rpc_enabled.isChecked(),
            "show_cover": self.show_cover.isChecked(),
            "visualizer": self.visualizer_select.currentData(),
        }

    def set_settings(self, settings):
        self.remember_song.setChecked(settings["remember_song"])
        self.skip_silence.setChecked(settings["skip_silence"])
        self.rpc_enabled.setChecked(settings["rpc_enabled"])
        self.show_cover.setChecked(settings["show_cover"])
        self.show_cover.setEnabled(settings["rpc_enabled"])

        viz_index = self.visualizer_select.findData(settings["visualizer"])
        if viz_index >= 0:
            self.visualizer_select.setCurrentIndex(viz_index)

    def reset_to_defaults(self):
        """Put defaults in the controls; nothing is applied until Save."""
        self.set_settings(DEFAULT_SETTINGS)
