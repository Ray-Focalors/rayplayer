
from PySide6.QtCore import Qt, QSize, QEvent, QPoint, QRect, QTimer, Signal
from PySide6.QtWidgets import (
    QWidget,
    QLabel,
    QListWidget,
    QPushButton,
    QSlider,
    QHBoxLayout,
    QVBoxLayout,
    QStackedWidget,
    QSplitter,
    QBoxLayout,
)
from PySide6.QtGui import QIcon, QColor, QPainter, QPainterPath, QPen, QPixmap

from player_controls import ClickableSlider
from settings_ui import SettingsTab
from waveform import WaveformVisualizer
from VU import VUMeter
from detail_ui import DetailPanel, FadeLabel, fade_list
import theme


class EdgeGrip(QWidget):
    """Invisible drag area centred on the left or right border of a box.

    `column` says which side tray a drag resizes: "left" or "right".
    """

    WIDTH = 10

    def __init__(self, window, box, edge, column):
        super().__init__(window)
        self.main = window
        self.box = box
        self.edge = edge
        self.column = column
        self._press_x = None
        self._start_width = 0

        self.setCursor(Qt.SizeHorCursor)

        # Follow the box when it, or anything around it, moves.
        widget = box
        while widget is not window:
            widget.installEventFilter(self)
            widget = widget.parentWidget()

        self.raise_()

    def eventFilter(self, watched, event):
        if event.type() in (
            QEvent.Move, QEvent.Resize, QEvent.Show, QEvent.Hide
        ):
            QTimer.singleShot(0, self.place)
        return False

    def place(self):
        usable = self.box.isVisible() and (
            self.column == "left" or self.main.queue_visible
        )
        self.setVisible(usable)

        if not usable:
            return

        x = self.box.width() if self.edge == "right" else 0
        top = self.box.mapTo(self.main, QPoint(x, 0))

        self.setGeometry(
            top.x() - self.WIDTH // 2, top.y(),
            self.WIDTH, self.box.height()
        )

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return

        sizes = self.main.splitter.sizes()
        self._press_x = event.globalPosition().x()
        self._start_width = sizes[0 if self.column == "left" else 2]
        self.update()

    def mouseMoveEvent(self, event):
        if self._press_x is None:
            return

        moved = int(event.globalPosition().x() - self._press_x)

        if self.column == "right":
            moved = -moved

        sizes = self.main.splitter.sizes()
        smallest = 160 if self.column == "left" else 200
        other = sizes[2 if self.column == "left" else 0]

        # Leave the player its minimum width.
        largest = (
            self.main.splitter.width() - other
            - self.main.pages.minimumSizeHint().width()
            - 2 * self.main.splitter.handleWidth()
        )
        width = max(smallest, min(self._start_width + moved, largest))

        if self.column == "left":
            self.main.sidebar_width = width
        else:
            self.main.tray_width = width

        self.main.apply_tray_widths()

    def mouseReleaseEvent(self, event):
        self._press_x = None
        self.update()

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()

    def paintEvent(self, event):
        # Highlight the line itself while it can be dragged.
        if self.underMouse() or self._press_x is not None:
            painter = QPainter(self)
            painter.fillRect(
                self.WIDTH // 2 - 1, 0, 2, self.height(),
                QColor(theme.ACCENT)
            )


COVER_MAX = 240          # height beside the title
COVER_FOCUS_MAX = 520    # height when Tracks is hidden
COVER_MIN = 110
TRACKS_MIN = 60


class CoverLabel(QLabel):
    """Album art in its own shape: never cropped or stretched."""

    changed = Signal()

    def __init__(self):
        super().__init__()
        self._box = QSize(COVER_MAX, COVER_MAX)
        self._scaled = QPixmap()
        self.set_box(self._box)

    def aspect(self):
        art = self.pixmap()
        return 1.0 if art.isNull() else art.width() / max(art.height(), 1)

    def set_box(self, size):
        """Preferred size; the layout may still shrink it."""
        self._box = QSize(size)
        self.setMinimumSize(
            min(COVER_MIN, size.width()), min(COVER_MIN, size.height())
        )
        self.setMaximumSize(size)
        self.updateGeometry()

    def box(self):
        return self._box

    def sizeHint(self):
        return self._box

    def setPixmap(self, pixmap):
        super().setPixmap(pixmap)
        self._scaled = QPixmap()
        self.changed.emit()

    def clear(self):
        super().clear()
        self._scaled = QPixmap()
        self.changed.emit()

    def paintEvent(self, event):
        art = self.pixmap()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)

        # Largest rectangle of the art's shape that fits, centred.
        fit = QSize(int(self.aspect() * 1000), 1000).scaled(
            self.size(), Qt.KeepAspectRatio
        )
        area = QRect(
            (self.width() - fit.width()) // 2,
            (self.height() - fit.height()) // 2,
            fit.width(), fit.height()
        )
        clip = QPainterPath()
        clip.addRoundedRect(area, theme.RADIUS_MD, theme.RADIUS_MD)
        painter.setClipPath(clip)

        if art.isNull():
            painter.fillRect(area, QColor(theme.SURFACE))
            painter.setPen(QColor(theme.TEXT))
            painter.drawText(area, Qt.AlignCenter, self.text())
            return

        ratio = self.devicePixelRatioF()
        target = area.size() * ratio

        if self._scaled.size() != target:
            self._scaled = art.scaled(
                target, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
            )

        painter.drawPixmap(area, self._scaled)


def layout_now_playing(window, focus):
    """Beside the title normally; a centred column when Tracks is hidden."""

    header = window.header_layout
    direction = QBoxLayout.TopToBottom if focus else QBoxLayout.LeftToRight

    if header.direction() == direction:
        return

    header.setDirection(direction)
    header.setSpacing(12 if focus else 24)
    header.setAlignment(
        window.cover_label,
        Qt.AlignHCenter if focus else Qt.AlignVCenter
    )

    for label in (
        window.now_playing_label,
        window.title_label,
        window.artist_label,
    ):
        label.setAlignment(Qt.AlignHCenter if focus else Qt.AlignLeft)

    # Item 0 is the spacer that pushes everything to the middle.
    window.player_page.layout().setStretch(0, 1 if focus else 0)


def layout_tracks(window):
    """Apply the Tracks height and give the cover art the space left."""

    cover = window.cover_label
    tracks = window.playlist
    page = window.player_page
    layout = page.layout()
    focus = not window.tracks_visible

    layout_now_playing(window, focus)

    custom = window.tracks_height if not focus else None
    tracks.setMaximumHeight(
        max(custom, TRACKS_MIN) if custom else 16777215
    )
    layout.activate()

    # Height taken by everything except the cover.
    rest = layout.minimumSize().height() - cover.minimumHeight()
    margins = layout.contentsMargins()
    width = page.width() - margins.left() - margins.right()

    if focus:
        height = max(COVER_MIN, min(page.height() - rest - 24, COVER_FOCUS_MAX))
    else:
        height = COVER_MAX
        width = int(width * 0.55)     # leave room for the title

        if custom:
            free = page.height() - (rest - TRACKS_MIN) - custom
            height = max(COVER_MIN, min(free, COVER_MAX))

    # A wide cover that hits the width limit gets shorter, not cropped.
    height = min(height, int(width / cover.aspect()))
    box = QSize(int(height * cover.aspect()), height)

    if box != cover.box():
        cover.set_box(box)


class TracksGrip(QWidget):
    """Drag area centred on the top border of the Tracks list."""

    HEIGHT = 10

    def __init__(self, window):
        super().__init__(window)
        self.main = window
        self._press_y = None
        self._start_height = 0

        self.setCursor(Qt.SizeVerCursor)

        widget = window.playlist
        while widget is not window:
            widget.installEventFilter(self)
            widget = widget.parentWidget()

        self.raise_()

    def eventFilter(self, watched, event):
        if event.type() in (
            QEvent.Move, QEvent.Resize, QEvent.Show, QEvent.Hide,
            QEvent.LayoutRequest,
        ):
            QTimer.singleShot(0, self.place)
        return False

    def place(self):
        layout_tracks(self.main)

        tracks = self.main.playlist
        self.setVisible(tracks.isVisible())

        if tracks.isVisible():
            top = tracks.mapTo(self.main, QPoint(0, 0))
            self.setGeometry(
                top.x(), top.y() - self.HEIGHT // 2,
                tracks.width(), self.HEIGHT
            )

    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            return

        self._press_y = event.globalPosition().y()
        self._start_height = self.main.playlist.height()
        self.update()

    def mouseMoveEvent(self, event):
        if self._press_y is None:
            return

        moved = int(self._press_y - event.globalPosition().y())

        cover = self.main.cover_label
        tracks = self.main.playlist

        # Tallest possible: current height plus what the cover can give up
        # and any empty space above the Tracks title.
        layout = self.main.player_page.layout()
        rest = (
            layout.minimumSize().height()
            - cover.minimumHeight() - TRACKS_MIN
        )
        largest = max(
            tracks.height(),
            self.main.player_page.height() - rest - COVER_MIN
        )

        self.main.tracks_height = max(
            TRACKS_MIN, min(self._start_height + moved, largest)
        )
        self.place()

    def mouseReleaseEvent(self, event):
        if self._press_y is not None:
            self._press_y = None
            self.main.save_current_state()
        self.update()

    def enterEvent(self, event):
        self.update()

    def leaveEvent(self, event):
        self.update()

    def paintEvent(self, event):
        if self.underMouse() or self._press_y is not None:
            painter = QPainter(self)
            painter.fillRect(
                0, self.HEIGHT // 2 - 1, self.width(), 2,
                QColor(theme.ACCENT)
            )


def apply_theme(window):
    window.setStyleSheet(theme.STYLESHEET)


def _icon_button(icon_path, tooltip=None):
    btn = QPushButton()
    btn.setIcon(QIcon(icon_path))
    btn.setProperty("role", "icon")
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


def _tray_button(icon, tooltip):
    btn = QPushButton()
    btn.setIcon(icon)
    btn.setIconSize(QSize(22, 22))
    btn.setFixedSize(30, 30)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setFlat(True)
    btn.setToolTip(tooltip)
    # Icon only: no background, border or padding.
    btn.setStyleSheet(
        "QPushButton, QPushButton:hover, QPushButton:pressed {"
        " background: transparent; border: none; padding: 0px; }"
    )
    return btn


def tracks_icon(shown):
    """A rounded bar with a chevron: down = hide, up = show."""
    pixmap = QPixmap(88, 88)          # 4x the 22px icon, stays sharp
    pixmap.fill(Qt.transparent)

    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(
        QPen(QColor(theme.TEXT), 7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    )

    painter.drawRoundedRect(14, 18, 60, 20, 10, 10)

    edge, tip = (52, 70) if shown else (70, 52)
    chevron = QPainterPath()
    chevron.moveTo(26, edge)
    chevron.lineTo(44, tip)
    chevron.lineTo(62, edge)
    painter.drawPath(chevron)
    painter.end()

    return QIcon(pixmap)


def _section_title(text):
    label = QLabel(text)
    label.setProperty("role", "section-title")
    return label


def setup_ui(window):

    apply_theme(window)

    # =========================
    # MAIN LAYOUT
    # =========================

    main_layout = QHBoxLayout()
    main_layout.setContentsMargins(18, 18, 18, 18)
    main_layout.setSpacing(14)

    # Three independent zones
    sidebar_layout = QVBoxLayout()
    sidebar_layout.setSpacing(10)

    player_layout = QVBoxLayout()
    player_layout.setSpacing(12)
    player_layout.setContentsMargins(20, 12, 20, 12)

    queue_layout = QVBoxLayout()
    queue_layout.setSpacing(10)

    # =========================
    # LEFT SIDEBAR
    # =========================

    sidebar_widget = QWidget()
    sidebar_widget.setMinimumWidth(160)
    window.sidebar_widget = sidebar_widget

    window.sidebar = QListWidget()

    window.import_btn = QPushButton("Import Playlist")
    window.settings_btn = QPushButton("Settings")

    sidebar_layout.addWidget(_section_title("PLAYLISTS"))
    sidebar_layout.addWidget(window.sidebar, 1)
    sidebar_layout.addWidget(window.import_btn)

    sidebar_layout.addStretch()

    sidebar_layout.addWidget(window.settings_btn)

    sidebar_widget.setLayout(sidebar_layout)

    # =========================
    # CENTER PLAYER
    # =========================

    window.pages = QStackedWidget()

    # ---- Now Playing Header ----

    header_layout = QHBoxLayout()
    header_layout.setSpacing(24)
    window.header_layout = header_layout

    window.cover_label = CoverLabel()
    window.cover_label.changed.connect(
        lambda: QTimer.singleShot(0, window.tracks_grip.place)
    )

    song_info_layout = QVBoxLayout()
    song_info_layout.setSpacing(8)

    song_info_layout.addStretch()

    now_playing_label = QLabel("NOW PLAYING")
    now_playing_label.setProperty("role", "section-title")
    window.now_playing_label = now_playing_label

    window.title_label = FadeLabel("No song loaded")
    window.title_label.setProperty("role", "now-playing-title")
    window.title_label.setAlignment(Qt.AlignLeft)

    window.artist_label = FadeLabel("Artist")
    window.artist_label.setProperty("role", "metadata")
    window.artist_label.setAlignment(Qt.AlignLeft)

    song_info_layout.addWidget(now_playing_label)
    song_info_layout.addWidget(window.title_label)
    song_info_layout.addWidget(window.artist_label)

    song_info_layout.addStretch()

    header_layout.addWidget(window.cover_label)
    header_layout.addLayout(song_info_layout, 1)

    player_layout.addStretch(0)    # used when Tracks is hidden
    player_layout.addLayout(header_layout)

    player_layout.addSpacing(12)

    # ---- Progress ----

    window.progress = ClickableSlider(Qt.Horizontal)
    window.progress.setObjectName("progressSlider")
    window.progress.setRange(0, 100)

    window.time_label = QLabel("0:00 / 0:00")
    window.time_label.setProperty("role", "metadata")
    window.time_label.setAlignment(Qt.AlignRight)

    player_layout.addWidget(window.progress)
    player_layout.addWidget(window.time_label)

    # ---- Playback Controls ----

    button_layout = QHBoxLayout()
    button_layout.setSpacing(8)
    button_layout.addStretch()

    window.shuffle_btn = _icon_button(
        "icons/shuffle.svg", "Shuffle"
    )

    window.prev_btn = _icon_button(
        "icons/previous.svg", "Previous"
    )

    window.play_btn = QPushButton()
    window.play_btn.setIcon(QIcon("icons/play.svg"))
    window.play_btn.setObjectName("playButton")
    window.play_btn.setToolTip("Play / Pause")

    window.next_btn = _icon_button(
        "icons/next.svg", "Next"
    )

    window.loop_btn = _icon_button(
        "icons/loop_all.svg", "Loop"
    )

    for btn in (
        window.shuffle_btn,
        window.prev_btn,
        window.play_btn,
        window.next_btn,
        window.loop_btn,
    ):
        button_layout.addWidget(btn)

    button_layout.addStretch()

    player_layout.addLayout(button_layout)

    # ---- Waveform Visualizer ----

    window.waveform = WaveformVisualizer()
    window.vu_meter = VUMeter()

    # Only one is visible at a time; main.py shows/hides them
    # according to the Visualizer setting.
    player_layout.addWidget(window.waveform)
    player_layout.addWidget(window.vu_meter)

    # ---- Volume ----

    volume_layout = QHBoxLayout()
    volume_layout.setSpacing(10)

    volume_label = QLabel("VOLUME")
    volume_label.setProperty("role", "metadata")

    window.volume_slider = QSlider(Qt.Horizontal)
    window.volume_slider.setRange(0, 100)
    window.volume_slider.setValue(70)

    window.player.audio_set_volume(70)

    volume_layout.addWidget(volume_label)
    volume_layout.addWidget(window.volume_slider, 1)

    player_layout.addLayout(volume_layout)

    # ---- Track List ----

    # Empty space goes above Tracks, so the list stays at the bottom.
    player_layout.addStretch(1)

    window.tracks_toggle_btn = _tray_button(
        tracks_icon(True), "Hide tracks"
    )

    tracks_header = QHBoxLayout()
    tracks_header.addWidget(_section_title("TRACKS"))
    tracks_header.addStretch()
    tracks_header.addWidget(window.tracks_toggle_btn)
    player_layout.addLayout(tracks_header)

    window.playlist = QListWidget()
    window.playlist.setContextMenuPolicy(Qt.CustomContextMenu)
    window.playlist.setMinimumHeight(TRACKS_MIN)
    player_layout.addWidget(window.playlist, 1000)

    # =========================
    # SETTINGS PAGE
    # =========================

    player_page = QWidget()
    player_page.setLayout(player_layout)
    window.player_page = player_page

    window.settings_page = SettingsTab()

    window.pages.addWidget(player_page)
    window.pages.addWidget(window.settings_page)

    # =========================
    # RIGHT TRAY (QUEUE / DETAIL)
    # =========================

    queue_widget = QWidget()
    window.queue_widget = queue_widget

    window.queue_list = QListWidget()
    window.queue_list.setContextMenuPolicy(Qt.CustomContextMenu)

    window.queue_title = _section_title("UP NEXT")

    window.queue_toggle_btn = _tray_button(
        theme.icon("icons/queue.svg"), "Show / hide queue"
    )

    window.detail_toggle_btn = _tray_button(
        theme.icon("icons/detail.svg"), "Show / hide details"
    )
    if window.detail_toggle_btn.icon().isNull():
        window.detail_toggle_btn.setText("i")  # until the SVG is added

    window.detail_panel = DetailPanel()

    # Queue and Detail share the same space.
    window.tray_stack = QStackedWidget()
    window.tray_stack.addWidget(window.queue_list)
    window.tray_stack.addWidget(window.detail_panel)

    queue_header = QHBoxLayout()
    queue_header.setContentsMargins(0, 0, 0, 0)
    queue_header.addWidget(window.queue_title)
    queue_header.addStretch()
    queue_header.addWidget(window.detail_toggle_btn)
    queue_header.addWidget(window.queue_toggle_btn)

    queue_layout.addLayout(queue_header)
    queue_layout.addWidget(window.tray_stack, 1)
    # Keeps the header pinned to the top while the tray is closed.
    queue_layout.addStretch(0)

    queue_widget.setLayout(queue_layout)

    # =========================
    # FINAL ASSEMBLY
    # =========================

    # Columns are resized by dragging box borders (see EdgeGrip).
    window.splitter = QSplitter(Qt.Horizontal)
    window.splitter.setChildrenCollapsible(False)
    window.splitter.setHandleWidth(14)
    window.splitter.setStyleSheet(
        "QSplitter::handle { background: transparent; }"
    )

    for index, widget in enumerate(
        (sidebar_widget, window.pages, queue_widget)
    ):
        window.splitter.addWidget(widget)
        # Only the player grows when the window is resized.
        window.splitter.setStretchFactor(index, 1 if index == 1 else 0)

    main_layout.addWidget(window.splitter)

    for list_widget in (window.sidebar, window.playlist, window.queue_list):
        fade_list(list_widget)

    window.setLayout(main_layout)

    # The gaps themselves no longer drag.
    window.splitter.handle(1).setEnabled(False)
    window.splitter.handle(2).setEnabled(False)

    window.edge_grips = [
        EdgeGrip(window, window.sidebar, "right", "left"),
        EdgeGrip(window, window.tray_stack, "left", "right"),
    ]
    window.tracks_grip = TracksGrip(window)


def connect_signals(window):

    window.play_btn.clicked.connect(window.play_pause)
    window.next_btn.clicked.connect(window.next_song)
    window.prev_btn.clicked.connect(window.prev_song)
    window.shuffle_btn.clicked.connect(window.toggle_shuffle)
    window.loop_btn.clicked.connect(window.toggle_loop)

    window.playlist.doubleClicked.connect(window.play_selected)
    window.volume_slider.valueChanged.connect(window.change_volume)
    window.import_btn.clicked.connect(window.import_playlist)

    window.queue_toggle_btn.clicked.connect(window.toggle_queue)
    window.detail_toggle_btn.clicked.connect(window.toggle_detail)
    window.tracks_toggle_btn.clicked.connect(window.toggle_tracks)
    window.playlist.customContextMenuRequested.connect(
        window.track_context_menu
    )
    window.queue_list.customContextMenuRequested.connect(
        window.queue_context_menu
    )

    window.settings_btn.clicked.connect(window.open_settings)
    window.settings_page.back_button.clicked.connect(window.open_player)
    window.settings_page.save_button.clicked.connect(window.save_settings)
    window.settings_page.reset_button.clicked.connect(
        window.settings_page.reset_to_defaults
    )

    window.sidebar.itemClicked.connect(window.load_playlist_songs)
    window.sidebar.setContextMenuPolicy(Qt.CustomContextMenu)
    window.sidebar.customContextMenuRequested.connect(
        window.playlist_context_menu
    )
