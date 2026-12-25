# ===== Standard Library =====
import os
import random
import re
import sys
import tempfile
import time
from io import BytesIO
from tkinter import dialog
import uuid

# ===== Qt =====
from PySide6.QtGui import QShortcut, QKeySequence
from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtGui import QPixmap, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
    QInputDialog,
    QMenu,
    QFrame,
    QLineEdit,
    QStyle,
    QAbstractItemView,
    QListView,
    QTreeView,
)

# ===== Third-Party =====
import vlc
from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3
from mutagen.mp3 import MP3
from PIL import Image
from pypresence import Presence
from pypresence.types import ActivityType
import ctypes

# ===== Local Modules =====
from ui import setup_ui, connect_signals, tracks_icon
from scanner import scan_folder
from metadata import MetadataManager
from rpc import DiscordRPC
import theme
from effects import NowPlayingWipe, crossfade, smooth_scroll
from player_controls import setup_progressbar
from queue_manager import QueueManager
from shuffle_manager import ShuffleManager

from rightclick import (
    rename_playlist,
    delete_playlist,
)

from waveform import WaveformAnalyzer

from storage import (
    load_playlists,
    load_state,
    load_settings,
    save_settings as store_settings,
    get_waveform_cache_dir,
    save_playlists,
    save_state,
)

class RenamePlaylistOverlay(QWidget):
    def __init__(self, parent, current_name, on_save, on_cancel):
        super().__init__(parent)

        self.on_save = on_save
        self.on_cancel = on_cancel

        # Cover the entire parent window
        self.setGeometry(parent.rect())
        self.setStyleSheet("""
            QWidget#overlay {
                background-color: rgba(0, 0, 0, 170);
            }
        """)
        self.setObjectName("overlay")

        # Main card
        card = QFrame(self)
        card.setFixedSize(400, 190)
        card.setStyleSheet("""
            QFrame {
                background-color: #181818;
                border-radius: 12px;
            }

            QLabel {
                color: white;
            }

            QLineEdit {
                background-color: #242424;
                color: white;
                border: 1px solid #444;
                border-radius: 6px;
                padding: 8px;
            }

            QPushButton {
                border: none;
                border-radius: 6px;
                padding: 8px 16px;
            }
        """)

        # Center the card
        card.move(
            (self.width() - card.width()) // 2,
            (self.height() - card.height()) // 2
        )

        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        title = QLabel("Rename Playlist")
        title.setStyleSheet("""
            font-size: 18px;
            font-weight: bold;
        """)

        self.input = QLineEdit()
        self.input.setText(current_name)
        self.input.selectAll()

        buttons = QHBoxLayout()
        buttons.addStretch()

        cancel_button = QPushButton("Cancel")
        save_button = QPushButton("Save")

        cancel_button.clicked.connect(self.on_cancel)
        save_button.clicked.connect(self.save)

        buttons.addWidget(cancel_button)
        buttons.addWidget(save_button)

        layout.addWidget(title)
        layout.addWidget(self.input)
        layout.addStretch()
        layout.addLayout(buttons)

        self.input.returnPressed.connect(self.save)

        self.show()
        self.raise_()
        self.input.setFocus()

    def save(self):
        new_name = self.input.text().strip()

        if not new_name:
            return

        self.on_save(new_name)

# =========================
# PLAYER
# =========================
class RayPlayer(QWidget):

    def __init__(self):
        super().__init__()

        self.setWindowTitle("RayPlayer")
        self.setWindowIcon(QIcon("icons/icon.ico"))
        self.resize(1400, 900)
        self.player = vlc.MediaPlayer()

        # Persisted user settings (settings.json); always a full dict.
        self.settings = load_settings()
        self._analyzers = set()

        # Must happen before setup_ui() so widgets are built with the
        # saved palette.
        theme.set_theme("Dark")

        self.rpc = DiscordRPC(
            enabled=self.settings["rpc_enabled"]
        )

        self.setStyleSheet("""
            QWidget {
                background-color: #0A0809;
                color: #F6E9ED;
                font-size: 14px;
            }

            QListWidget {
                background-color: #140D10;
                border: none;
                padding: 10px;
                border-radius: 10px;
            }

            QPushButton {
                background-color: #211216;
                color: #F6E9ED;
                border: none;
                padding: 10px;
                border-radius: 10px;
            }

            QPushButton:hover {
                background-color: #351820;
            }

            QSlider::groove:horizontal {
                height: 6px;
                background: #321A22;
                border-radius: 3px;
            }

            QSlider::sub-page:horizontal {
                background: #E85D83;
                border-radius: 3px;
            }

            QSlider::add-page:horizontal {
                background: #321A22;
                border-radius: 3px;
            }

            QSlider::handle:horizontal {
                background: #F6E9ED;
                width: 14px;
                margin: -4px 0;
                border-radius: 7px;
            }
        """)

        self.shuffle_manager = ShuffleManager()
        self.queue_manager = QueueManager()
        self.songs = []
        self.current_index = -1
        self.current_song = None
        self.playback_source = []
        self.song_length = 0
        self.start_time = 0
        self.paused = False

        self.shuffle_enabled = False
        self.queue_visible = True      # is the right tray open?
        self.tray_view = "queue"       # "queue" or "detail"
        self.tray_width = 245          # both can be dragged
        self.sidebar_width = 205
        self.tracks_height = None      # None = fill the free space
        self.tracks_visible = True

        # "Remember last song": file + position (ms) to resume from.
        self.resume_song = None
        self.resume_position = 0
        self._restoring = False
        self._save_tick = 0
        self._last_queue_click = 0.0

        # 0 = off
        # 1 = loop current song
        # 2 = loop playlist
        self.loop_mode = 0
        self.saved_playlists = []

        # UI and signal connections
        setup_ui(self)
        self.now_playing_wipe = NowPlayingWipe(
            self.player_page,
            [
                self.cover_label,
                self.title_label,
                self.artist_label,
            ],
        )
        self._shown_song = None      # song in the NOW PLAYING view
        setup_progressbar(self)
        connect_signals(self)
        self.detail_panel.seek_requested.connect(self.seek_to)
        self.queue_list.itemClicked.connect(self.on_queue_item_clicked)
        smooth_scroll(
            self.sidebar,
            self.playlist,
            self.queue_list,
            self.detail_panel.text,
        )
        # Keyboard shortcuts (active only while RayPlayer is focused)
        self.setup_shortcuts()

        # Show saved settings in the settings page and apply the
        # saved visualizer choice.
        self.settings_page.set_settings(self.settings)
        self.apply_visualizer_mode()

        # =========================
        # TIMER
        # =========================

        self.timer = QTimer()

        self.timer.timeout.connect(
            self.update_progress
        )

        self.timer.start(1000)

        # =========================
        # LOAD SAVED PLAYLISTS
        # =========================

        saved = load_playlists()

        for playlist in saved:

            if "id" not in playlist:
                playlist["id"] = str(uuid.uuid4())

            self.saved_playlists.append(
                playlist
            )

            item = QListWidgetItem(
                playlist["name"]
            )

            item.setData(
                Qt.UserRole,
                playlist["id"]
            )

            self.sidebar.addItem(item)

        save_playlists(
            self.saved_playlists
        )

        # =========================
        # LOAD SAVED STATE
        # =========================

        state = load_state()

        self.resume_song = state.get("last_song")
        self.resume_position = state.get("last_position", 0)

        if state:

            self.volume_slider.setValue(
                state.get("volume", 70)
            )

            self.shuffle_enabled = state.get(
                "shuffle",
                False
            )

            self.loop_mode = state.get(
                "loop_mode",
                0
            )

        # Restore right tray view and visibility
        self.tray_view = state.get("tray_view", "queue")
        self.tray_width = state.get("tray_width", 245)
        self.sidebar_width = state.get("sidebar_width", 205)
        self.tracks_height = state.get("tracks_height")
        self.set_tracks_visible(state.get("tracks_visible", True))
        self.set_queue_visible(
            state.get("queue_visible", True)
        )

        # Restore shuffle UI
        if self.shuffle_enabled:
            self.shuffle_btn.setStyleSheet("""
                background-color: #E85D83;
                border-radius: 10px;
            """)
        else:
            self.shuffle_btn.setStyleSheet("")

        # Restore loop UI
        if self.loop_mode == 1:
            self.loop_btn.setIcon(theme.icon("icons/loop_one.svg"))
            self.loop_btn.setStyleSheet("""
                background-color: #E85D83;
                border-radius: 10px;
            """)

        elif self.loop_mode == 2:
            self.loop_btn.setIcon(theme.icon("icons/loop_all.svg"))
            self.loop_btn.setStyleSheet("""
                background-color: #E85D83;
                border-radius: 10px;
            """)

        else:
            self.loop_btn.setIcon(theme.icon("icons/loop_all.svg"))
            self.loop_btn.setStyleSheet("")

        # Restore last playlist and song (runs for every loop mode)
        saved_playlist = state.get(
            "playlist"
        )

        saved_index = state.get(
            "song_index",
            -1
        )

        if saved_playlist:

            for i in range(
                self.sidebar.count()
            ):

                item = self.sidebar.item(i)

                if item.data(
                    Qt.UserRole
                ) == saved_playlist:

                    self.sidebar.setCurrentItem(item)

                    self.load_playlist_songs(item)

                    if (
                        saved_index >= 0 and
                        saved_index < len(self.songs)
                    ):

                        self.playlist.setCurrentRow(
                            saved_index
                        )

                        self.current_index = saved_index

                    break

        # Remember last song: load it paused at the saved position.
        self.restore_last_song()

    def setup_shortcuts(self):
        shortcuts = [
            ("Space", self._play_pause_shortcut),
            ("Alt+Right", self.next_song),
            ("Alt+Left", self.prev_song),
            (
                "Alt+Up",
                lambda: self.volume_slider.setValue(
                    min(100, self.volume_slider.value() + 5)
                ),
            ),
            (
                "Alt+Down",
                lambda: self.volume_slider.setValue(
                    max(0, self.volume_slider.value() - 5)
                ),
            ),
            ("Alt+S", self.toggle_shuffle),
            ("Alt+R", self.toggle_loop),
        ]

        self.shortcuts = []

        for key, callback in shortcuts:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.WindowShortcut)
            shortcut.activated.connect(callback)
            self.shortcuts.append(shortcut)

    def _play_pause_shortcut(self):
        focused_widget = QApplication.focusWidget()

        # Do not hijack Space while the user is typing a playlist name.
        if isinstance(focused_widget, QLineEdit):
            return

        self.play_pause()

    # =========================
    # BRING TO FRONT
    # =========================

    def bring_to_front(self):
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32

        hwnd = int(self.winId())

        foreground_hwnd = user32.GetForegroundWindow()

        if not foreground_hwnd:
            return

        foreground_thread = user32.GetWindowThreadProcessId(
            foreground_hwnd,
            None
        )

        current_thread = kernel32.GetCurrentThreadId()

        if foreground_thread != current_thread:

            attached = user32.AttachThreadInput(
                current_thread,
                foreground_thread,
                True
            )

            try:
                user32.BringWindowToTop(hwnd)
                user32.SetForegroundWindow(hwnd)
                user32.SetFocus(hwnd)

            finally:
                if attached:
                    user32.AttachThreadInput(
                        current_thread,
                        foreground_thread,
                        False
                    )

        else:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
            user32.SetFocus(hwnd)

    def update_queue_display(self):

        self.queue_list.clear()

        user_queue = self.queue_manager.get_user_queue()
        auto_queue = self.queue_manager.get_queue()

        def add_header(text):
            header = QListWidgetItem(text)
            header.setFlags(Qt.NoItemFlags)
            header.setSizeHint(QSize(0, 42))
            self.queue_list.addItem(header)

        def add_song_item(song, kind, index):
            name = os.path.splitext(
                os.path.basename(song)
            )[0]
            item = QListWidgetItem(name)
            item.setData(Qt.UserRole, (kind, index))
            self.queue_list.addItem(item)

        if user_queue:
            add_header("NEXT IN QUEUE")
            for i, song in enumerate(user_queue):
                add_song_item(song, "user", i)

        if auto_queue:
            add_header(
                "NEXT FROM PLAYLIST" if user_queue else "NEXT UP"
            )
            for i, song in enumerate(auto_queue):
                add_song_item(song, "auto", i)

    # =========================
    # QUEUE HELPERS
    # =========================

    def on_queue_item_clicked(self, item):

        data = item.data(Qt.UserRole)

        # A double-click arrives as two clicks. The list has moved up by
        # the second one, so it would skip again: ignore it.
        now = time.monotonic()
        gap = now - self._last_queue_click
        self._last_queue_click = now

        if gap * 1000 < QApplication.doubleClickInterval():
            return

        if data:    # headers have no data
            # Wait for the click to finish before rebuilding the list.
            QTimer.singleShot(0, lambda: self.skip_to_queued(*data))

    def skip_to_queued(self, kind, index):
        """Play a queued song now. Songs you added all stay queued except
        the clicked one. Clicking a playlist song skips the playlist songs
        above it."""

        if kind == "user":
            songs = self.queue_manager.get_user_queue()
            remove = self.queue_manager.remove_user_song
        else:
            songs = self.queue_manager.get_queue()
            remove = self.queue_manager.remove_song

        if not 0 <= index < len(songs):
            return

        song = songs[index]

        if kind == "user":
            remove(index)
        else:
            for _ in range(index + 1):
                remove(0)

        if self.current_song:
            self.queue_manager.add_history(self.current_song)

        self.play_song(song)

    def build_auto_queue(self, current, wrap=False):
        """
        Songs that follow `current` in playback order, as file paths.
        Shuffle -> random order without `current`.
        Normal  -> playlist order after `current`
                   (or the whole playlist when wrap=True).
        """

        source = self.playback_source

        if not source:
            return []

        try:
            current_index = source.index(current)
        except ValueError:
            current_index = -1

        if self.shuffle_enabled:

            self.shuffle_manager.generate_queue(
                len(source),
                current_index
            )

            return [
                source[i]
                for i in self.shuffle_manager.preview_queue()
            ]

        if wrap:
            return source.copy()

        return source[current_index + 1:]

    def add_to_queue(self, song):
        self.queue_manager.add_to_queue(song)
        self.update_queue_display()

    def play_next_in_queue(self, song):
        self.queue_manager.play_next(song)
        self.update_queue_display()

    def set_queue_visible(self, visible):
        """Open or close the right tray (queue or detail view)."""

        self.queue_visible = bool(visible)
        detail = self.tray_view == "detail"

        self.tray_stack.setCurrentWidget(
            self.detail_panel if detail else self.queue_list
        )
        self.queue_title.setText("DETAIL" if detail else "UP NEXT")

        # The panel stays on screen so both buttons remain reachable
        # and never move: they sit at the window's top-right corner.
        self.queue_title.setVisible(self.queue_visible)
        self.tray_stack.setVisible(self.queue_visible)

        layout = self.queue_widget.layout()
        margins = layout.contentsMargins()
        spacing = self.style().pixelMetric(
            QStyle.PM_LayoutHorizontalSpacing
        )

        if self.queue_visible:
            self.queue_widget.setMinimumWidth(200)
            self.queue_widget.setMaximumWidth(16777215)
        else:
            self.queue_widget.setFixedWidth(
                self.detail_toggle_btn.width()
                + self.queue_toggle_btn.width()
                + max(spacing, 6)
                + margins.left()
                + margins.right()
            )

        self.apply_tray_widths()

        for grip in self.edge_grips:
            QTimer.singleShot(0, grip.place)

        if self.queue_visible and detail:
            self.detail_panel.load()

    def apply_tray_widths(self):
        right = (
            self.tray_width if self.queue_visible
            else self.queue_widget.maximumWidth()
        )
        total = self.splitter.width() if self.isVisible() else self.width()
        center = total - self.sidebar_width - right - 2 * 14

        self.splitter.setSizes(
            [self.sidebar_width, max(center, 100), right]
        )

    def set_tracks_visible(self, visible):
        self.tracks_visible = bool(visible)
        self.playlist.setVisible(self.tracks_visible)
        self.tracks_toggle_btn.setIcon(tracks_icon(self.tracks_visible))
        self.tracks_toggle_btn.setToolTip(
            "Hide tracks" if self.tracks_visible else "Show tracks"
        )
        self.tracks_grip.place()

    def toggle_tracks(self):
        crossfade(
            self,
            lambda: self.set_tracks_visible(not self.tracks_visible),
        )
        self.save_current_state()

    def toggle_queue(self):
        self.toggle_tray("queue")

    def toggle_detail(self):
        self.toggle_tray("detail")

    def toggle_tray(self, view):
        # Clicking the open view closes the tray; otherwise switch to it.
        close = self.queue_visible and self.tray_view == view
        self.tray_view = view
        crossfade(self, lambda: self.set_queue_visible(not close))
        self.save_current_state()

    def show_detail_for(self, song):
        self.detail_panel.set_song(song)

        if self.queue_visible and self.tray_view == "detail":
            self.detail_panel.load()

    def track_context_menu(self, position):

        item = self.playlist.itemAt(position)

        if not item:
            return

        row = self.playlist.row(item)

        if row < 0 or row >= len(self.songs):
            return

        song = self.songs[row]

        menu = QMenu(self)

        play_next_action = menu.addAction("Play Next")
        add_action = menu.addAction("Add to Queue")

        action = menu.exec(
            self.playlist.mapToGlobal(position)
        )

        if action == play_next_action:
            self.play_next_in_queue(song)

        elif action == add_action:
            self.add_to_queue(song)

    def queue_context_menu(self, position):

        item = self.queue_list.itemAt(position)

        menu = QMenu(self)

        remove_action = None

        if item and item.data(Qt.UserRole):
            remove_action = menu.addAction(
                "Remove from Queue"
            )

        clear_action = None

        if self.queue_manager.get_user_queue():
            clear_action = menu.addAction(
                "Clear Added Songs"
            )

        if menu.isEmpty():
            return

        action = menu.exec(
            self.queue_list.mapToGlobal(position)
        )

        if action is None:
            return

        if action == remove_action:

            kind, index = item.data(Qt.UserRole)

            if kind == "user":
                self.queue_manager.remove_user_song(index)
            else:
                self.queue_manager.remove_song(index)

        elif action == clear_action:
            self.queue_manager.clear_user_queue()

        self.update_queue_display()

    # =========================
    # LOAD SONGS
    # =========================

    def load_folder(self):

        folder = QFileDialog.getExistingDirectory(
            self,
            "Select Music Folder"
        )

        if not folder:
            return

        self.playlist.clear()
        self.songs.clear()

        for name, path in scan_folder(folder):
            self.songs.append(path)
            self.playlist.addItem(name)

    # =========================
    # IMPORT PLAYLIST
    # =========================


    def pick_folders(self):
        """Native Windows Explorer multi-folder picker using IFileOpenDialog."""

        if sys.platform != "win32":
            return []

        ole32 = ctypes.WinDLL("ole32")

        HRESULT = ctypes.c_long
        DWORD = ctypes.c_ulong
        HWND = ctypes.c_void_p

        # Windows COM identifiers
        GUID = ctypes.c_byte * 16

        CLSID_FileOpenDialog = GUID.from_buffer_copy(
            uuid.UUID(
                "DC1C5A9C-E88A-4DDE-A5A1-60F82A20AEF7"
            ).bytes_le
        )

        IID_IFileOpenDialog = GUID.from_buffer_copy(
            uuid.UUID(
                "D57C7288-D4AD-4768-BE02-9D969532D960"
            ).bytes_le
        )

        # Dialog options
        FOS_PICKFOLDERS = 0x00000020
        FOS_ALLOWMULTISELECT = 0x00000200
        FOS_FORCEFILESYSTEM = 0x00000040
        FOS_PATHMUSTEXIST = 0x00000800
        FOS_NOCHANGEDIR = 0x00000008

        SIGDN_FILESYSPATH = 0x80058000

        CLSCTX_INPROC_SERVER = 1
        ERROR_CANCELLED = 0x800704C7
        RPC_E_CHANGED_MODE = 0x80010106

        dialog = ctypes.c_void_p()
        initialized = False
        shell_array = ctypes.c_void_p()

        def check_hresult(hr, operation):
            if hr < 0:
                raise OSError(
                    f"{operation} failed: 0x{hr & 0xFFFFFFFF:08X}"
                )

        def get_method(interface, index, *argtypes):
            vtable = ctypes.cast(
                interface,
                ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))
            ).contents

            return ctypes.WINFUNCTYPE(
                HRESULT,
                ctypes.c_void_p,
                *argtypes
            )(vtable[index])

        def release(interface):
            if interface and interface.value:
                get_method(interface, 2)(interface)

        try:
            # Initialize COM.
            ole32.CoInitialize.argtypes = [ctypes.c_void_p]
            ole32.CoInitialize.restype = HRESULT

            hr = ole32.CoInitialize(None)

            if hr >= 0:
                initialized = True
            elif (hr & 0xFFFFFFFF) != RPC_E_CHANGED_MODE:
                check_hresult(hr, "CoInitialize")

            # Create Windows File Open Dialog.
            ole32.CoCreateInstance.argtypes = [
                ctypes.POINTER(GUID),
                ctypes.c_void_p,
                DWORD,
                ctypes.POINTER(GUID),
                ctypes.POINTER(ctypes.c_void_p),
            ]
            ole32.CoCreateInstance.restype = HRESULT

            hr = ole32.CoCreateInstance(
                ctypes.byref(CLSID_FileOpenDialog),
                None,
                CLSCTX_INPROC_SERVER,
                ctypes.byref(IID_IFileOpenDialog),
                ctypes.byref(dialog),
            )

            check_hresult(hr, "CoCreateInstance")

            # Get current dialog options.
            get_options = get_method(
                dialog, 10, ctypes.POINTER(DWORD)
            )

            options = DWORD()

            check_hresult(
                get_options(dialog, ctypes.byref(options)),
                "GetOptions"
            )

            # Enable native folder selection + multiple selection.
            set_options = get_method(dialog, 9, DWORD)

            flags = (
                FOS_PICKFOLDERS
                | FOS_ALLOWMULTISELECT
                | FOS_FORCEFILESYSTEM
                | FOS_PATHMUSTEXIST
                | FOS_NOCHANGEDIR
            )

            check_hresult(
                set_options(dialog, options.value | flags),
                "SetOptions"
            )

            # Set dialog title.
            set_title = get_method(
                dialog, 17, ctypes.c_wchar_p
            )

            check_hresult(
                set_title(dialog, "Select Playlist Folders"),
                "SetTitle"
            )

            # Show native Windows dialog.
            show = get_method(dialog, 3, HWND)

            hr = show(
                dialog,
                HWND(int(self.winId()))
            )

            # User cancelled.
            if (hr & 0xFFFFFFFF) == ERROR_CANCELLED:
                return []

            check_hresult(hr, "Show")

            # Retrieve all selected folders.
            get_results = get_method(
                dialog, 27, ctypes.POINTER(ctypes.c_void_p)
            )

            check_hresult(
                get_results(dialog, ctypes.byref(shell_array)),
                "GetResults"
            )

            # IShellItemArray::GetCount (vtable index 7).
            get_count = get_method(
                shell_array, 7, ctypes.POINTER(DWORD)
            )

            count = DWORD()

            check_hresult(
                get_count(shell_array, ctypes.byref(count)),
                "GetCount"
            )

            # IShellItemArray::GetItemAt (vtable index 8).
            get_item = get_method(
                shell_array, 8, DWORD,
                ctypes.POINTER(ctypes.c_void_p)
            )

            folders = []

            for i in range(count.value):
                item = ctypes.c_void_p()
                path_ptr = ctypes.c_void_p()

                try:
                    check_hresult(
                        get_item(
                            shell_array,
                            i,
                            ctypes.byref(item)
                        ),
                        "GetItemAt"
                    )

                    # IShellItem::GetDisplayName (vtable index 5).
                    get_display_name = get_method(
                        item, 5, DWORD,
                        ctypes.POINTER(ctypes.c_void_p)
                    )

                    check_hresult(
                        get_display_name(
                            item,
                            SIGDN_FILESYSPATH,
                            ctypes.byref(path_ptr)
                        ),
                        "GetDisplayName"
                    )

                    path = ctypes.wstring_at(path_ptr)

                    if os.path.isdir(path):
                        folders.append(path)

                finally:
                    if path_ptr.value:
                        ole32.CoTaskMemFree(path_ptr)

                    release(item)

            return folders

        finally:
            release(shell_array)
            release(dialog)

            if initialized:
                ole32.CoUninitialize()


    def import_playlist(self):

        def key(path):
            return os.path.normcase(os.path.abspath(path))

        known = {key(p["folder"]) for p in self.saved_playlists}
        first_new = None

        for folder in self.pick_folders():

            # prevent duplicates
            if key(folder) in known:
                continue

            known.add(key(folder))

            playlist_data = {
                "id": str(uuid.uuid4()),
                "name": os.path.basename(folder) or folder,
                "folder": folder
            }

            self.saved_playlists.append(playlist_data)

            item = QListWidgetItem(playlist_data["name"])
            item.setData(Qt.UserRole, playlist_data["id"])
            self.sidebar.addItem(item)

            first_new = first_new or item

        if first_new is None:
            return

        save_playlists(self.saved_playlists)

        # Open the first of the newly added playlists.
        self.sidebar.setCurrentItem(first_new)
        self.load_playlist_songs(first_new)

    # =========================
    # OPEN SETTINGS
    # =========================

    def open_settings(self):
        # Always start from what is actually saved.
        self.settings_page.set_settings(self.settings)
        self.pages.setCurrentIndex(1)

    def open_player(self):
        # Leaving without pressing Save discards unsaved changes.
        self.settings_page.set_settings(self.settings)
        self.pages.setCurrentIndex(0)

    # =========================
    # SETTINGS
    # =========================

    def save_settings(self):

        old = self.settings
        new = self.settings_page.get_settings()

        self.settings = new

        try:
            store_settings(new)
        except OSError as e:
            print("SETTINGS SAVE FAILED:", e)

        if new["visualizer"] != old["visualizer"]:
            self.apply_visualizer_mode()

        if new["rpc_enabled"] != old["rpc_enabled"]:
            self.apply_rpc_setting()

        # Brief confirmation on the button.
        button = self.settings_page.save_button
        button.setText("Saved")
        QTimer.singleShot(
            1200,
            lambda: button.setText("Save")
        )

    def refresh_icons(self):
        """Re-tint the transport icons for the active theme."""

        self.shuffle_btn.setIcon(theme.icon("icons/shuffle.svg"))
        self.prev_btn.setIcon(theme.icon("icons/previous.svg"))
        self.next_btn.setIcon(theme.icon("icons/next.svg"))

        loop_icon = (
            "icons/loop_one.svg"
            if self.loop_mode == 1
            else "icons/loop_all.svg"
        )

        self.loop_btn.setIcon(theme.icon(loop_icon))

        self.queue_toggle_btn.setIcon(theme.icon("icons/queue.svg"))
        self.detail_toggle_btn.setIcon(theme.icon("icons/detail.svg"))
        self.tracks_toggle_btn.setIcon(tracks_icon(self.tracks_visible))

    def apply_rpc_setting(self):

        if self.settings["rpc_enabled"]:

            if self.rpc.connect() and self.current_song:

                elapsed = max(self.player.get_time(), 0) / 1000

                self.rpc.update(
                    self.current_song,
                    time.time() - elapsed,
                    self.song_length
                )

        else:
            self.rpc.disconnect()

    # =========================
    # VISUALIZER
    # =========================

    def apply_visualizer_mode(self):

        mode = self.settings["visualizer"]

        self.waveform.setVisible(mode == "waveform")
        self.vu_meter.setVisible(mode == "vu")

        # Shut down both, then bring up only the chosen one.
        self.viz_stop()

        if mode == "off" or self.current_song is None:
            return

        if mode == "waveform":
            self.start_waveform_analysis(self.current_song)

        elif mode == "vu":
            self.vu_meter.start()

            if self.paused:
                self.vu_meter.pause()

    def viz_track_started(self):

        mode = self.settings["visualizer"]

        if mode == "waveform":
            self.waveform.stop()
            self.start_waveform_analysis(self.current_song)

        elif mode == "vu":
            self.vu_meter.reset()
            self.vu_meter.start()

    def viz_pause(self):

        mode = self.settings["visualizer"]

        if mode == "waveform":
            self.waveform.pause()

        elif mode == "vu":
            self.vu_meter.pause()

    def viz_resume(self):

        mode = self.settings["visualizer"]

        if mode == "waveform":
            self.waveform.resume()

        elif mode == "vu":
            self.vu_meter.resume()

    def viz_stop(self):

        self.waveform.stop()
        self.vu_meter.stop()

    def start_waveform_analysis(self, song):

        if not song:
            return

        try:
            cache_dir = get_waveform_cache_dir(
                os.path.dirname(song)
            )
        except OSError:
            return

        analyzer = WaveformAnalyzer(song, cache_dir, self)
        analyzer.ready.connect(self.on_waveform_ready)
        analyzer.finished.connect(
            lambda a=analyzer: self._analyzers.discard(a)
        )

        # Keep a reference so the thread isn't garbage-collected mid-run.
        self._analyzers.add(analyzer)
        analyzer.start()

    def on_waveform_ready(self, song, data):

        # Ignore stale results (track changed or visualizer switched).
        if (
            self.settings["visualizer"] != "waveform"
            or song != self.current_song
        ):
            return

        self.waveform.set_data(data, self.player.get_time)

        if not self.paused:
            self.waveform.start()

    # =========================
    # LOAD PLAYLIST SONGS
    # =========================

    def load_playlist_songs(self, item):

        playlist_id = item.data(Qt.UserRole)

        folder = None

        for playlist in self.saved_playlists:

            if playlist["id"] == playlist_id:

                folder = playlist["folder"]
                break

        if not folder:
            return

        self.playlist.clear()
        self.songs.clear()

        for name, path in scan_folder(folder):
            self.songs.append(path)
            self.playlist.addItem(name)

    # =========================
    # SAVE CURRENT STATE
    # =========================

    def save_current_state(self, update_position=True):

        remember = self.settings.get("remember_song", True)

        # Capture the current song and timemark.
        if (
            remember
            and update_position
            and self.current_song
            and not self._restoring
            and self.player.get_state() in (
                vlc.State.Playing,
                vlc.State.Paused,
            )
        ):
            self.resume_song = self.current_song
            self.resume_position = max(self.player.get_time(), 0)

        current_playlist = None

        current_item = self.sidebar.currentItem()

        if current_item:
            current_playlist = current_item.data(
                Qt.UserRole
            )

        state = {
            "playlist": current_playlist,
            "song_index": self.current_index,
            "volume": self.volume_slider.value(),
            "shuffle": self.shuffle_enabled,
            "loop_mode": self.loop_mode,
            "queue_visible": self.queue_visible,
            "tray_view": self.tray_view,
            "tray_width": self.tray_width,
            "sidebar_width": self.sidebar_width,
            "tracks_height": self.tracks_height,
            "tracks_visible": self.tracks_visible
        }

        if remember and self.resume_song:
            state["last_song"] = self.resume_song
            state["last_position"] = int(self.resume_position)

        save_state(state)

    # =========================
    # PLAY SONG
    # =========================

    def play_song(self, song, start_ms=0, start_paused=False, direction=1):

        if not song:
            return

        self.current_song = song

        self.resume_song = song
        self.resume_position = int(start_ms)

        self.save_current_state(update_position=False)

        media = vlc.Media(song)

        if start_ms > 0:
            media.add_option(
                f":start-time={start_ms / 1000:.3f}"
            )

        self.player.set_media(media)

        if start_paused:
            # Silent start: pause as soon as VLC is actually playing.
            self._restoring = True
            self.player.audio_set_mute(True)

        self.player.play()

        # New track — reset whichever visualizer is active (if any).
        self.viz_track_started()

        self.start_time = time.time()

        self.paused = bool(start_paused)

        self.play_btn.setIcon(
            QIcon("icons/play.svg" if start_paused else "icons/pause.svg")
        )

        title, artist, self.song_length = MetadataManager.get_metadata(song)

        pixmap = MetadataManager.get_cover(song)

        def show_now_playing():
            self.title_label.setText(title)
            self.artist_label.setText(artist)

            if pixmap:
                self.cover_label.setPixmap(pixmap)
            else:
                self.cover_label.clear()
                self.cover_label.setText("No Cover")

            # Resize the cover now, so it is right before it is revealed.
            self.tracks_grip.place()
            self.player_page.layout().activate()

        # No wipe when restoring at startup or replaying the same song.
        animate = not start_paused and song != self._shown_song
        self._shown_song = song
        self.now_playing_wipe.switch(show_now_playing, direction, animate)

        self.rpc.update(
            song,
            self.start_time,
            self.song_length
        )

        self.update_queue_display()
        self.show_detail_for(song)

        if start_paused:
            self.viz_pause()
            self._pause_when_ready()

    # =========================
    # REMEMBER LAST SONG
    # =========================

    def restore_last_song(self):

        if not self.settings.get("remember_song", True):
            return

        song = self.resume_song

        if not song or not os.path.exists(song):
            return

        position = max(int(self.resume_position or 0), 0)

        # Show it as the selected track when it is in the loaded playlist.
        if song in self.songs:

            index = self.songs.index(song)

            self.playlist.setCurrentRow(index)
            self.current_index = index

        self.playback_source = self.songs.copy()

        self.queue_manager.set_queue(
            self.build_auto_queue(song)
        )

        self.play_song(
            song,
            start_ms=position,
            start_paused=True
        )

        # Paused players don't tick, so draw the position once here.
        if self.song_length > 0:

            seconds = position // 1000

            self.progress.setValue(
                int((seconds / self.song_length) * 100)
            )

            self.time_label.setText(
                f"{seconds // 60}:{seconds % 60:02d} / "
                f"{self.song_length // 60}:{self.song_length % 60:02d}"
            )

    def _pause_when_ready(self, tries=0):

        # The user pressed play in the meantime: leave playback alone.
        if not self.paused:
            self.player.audio_set_mute(False)
            self._restoring = False
            return

        if (
            self.player.get_state() == vlc.State.Playing
            or tries >= 30
        ):
            self.player.set_pause(1)
            self.player.audio_set_mute(False)
            self._restoring = False
            return

        QTimer.singleShot(
            100,
            lambda: self._pause_when_ready(tries + 1)
        )

    # =========================
    # SEEK (timestamps in the Detail view)
    # =========================

    def seek_to(self, seconds):

        # Ignore times that are past the end of this track.
        if not self.current_song or not 0 <= seconds < self.song_length:
            return

        self.player.set_time(seconds * 1000)

        # The timer skips paused players, so update the display here.
        self.progress.setValue(int((seconds / self.song_length) * 100))
        self.time_label.setText(
            f"{seconds // 60}:{seconds % 60:02d} / "
            f"{self.song_length // 60}:{self.song_length % 60:02d}"
        )

        self.resume_song = self.current_song
        self.resume_position = seconds * 1000
        self.save_current_state(update_position=False)

    # =========================
    # PLAY SELECTED
    # =========================

    def play_selected(self):

        index = self.playlist.currentRow()

        if index < 0 or index >= len(self.songs):
            return

        song = self.songs[index]

        self.playback_source = self.songs.copy()

        self.queue_manager.set_queue(
            self.build_auto_queue(song)
        )

        self.play_song(song)

    # =========================
    # PLAY / PAUSE
    # =========================

    def play_pause(self):

        if self.current_song is None:

            if self.songs:

                self.playback_source = self.songs.copy()

                self.queue_manager.set_queue(
                    self.build_auto_queue(self.songs[0])
                )

                self.play_song(
                    self.songs[0]
                )

            return

        if self.paused:

            self.player.pause()

            self.paused = False

            self.viz_resume()

            self.play_btn.setIcon(
                QIcon("icons/pause.svg")
            )

        else:

            self.player.pause()

            self.paused = True

            self.viz_pause()

            self.play_btn.setIcon(
                QIcon("icons/play.svg")
            )

        self.save_current_state()

    # =========================
    # NEXT SONG
    # =========================

    def next_song(self):

        # =========================
        # LOOP CURRENT SONG
        # =========================

        if self.loop_mode == 1:

            if self.current_song:
                self.play_song(self.current_song)

            return

        # =========================
        # SAVE CURRENT TO HISTORY
        # =========================

        if self.current_song:
            self.queue_manager.add_history(
                self.current_song
            )

        # =========================
        # GET NEXT SONG
        # =========================

        next_song = self.queue_manager.pop_next()

        # Playlist ended -> wrap around when looping the playlist
        if next_song is None and self.loop_mode == 2 and self.playback_source:

            self.queue_manager.set_queue(
                self.build_auto_queue(
                    self.current_song,
                    wrap=True
                )
            )

            next_song = self.queue_manager.pop_next()

        if next_song is not None:

            self.play_song(next_song)

            return

        # =========================
        # END OF PLAYBACK
        # =========================

        self.current_song = None
        self.resume_position = 0

        self.player.stop()

        self.viz_stop()
        self.show_detail_for(None)

        self.play_btn.setIcon(QIcon("icons/play.svg"))

    # =========================
    # PREVIOUS SONG
    # =========================

    def prev_song(self):

        previous_song = self.queue_manager.pop_history()

        if not previous_song:
            return

        # The song we are leaving goes back to the top of "up next",
        # like Spotify.
        if self.current_song:
            self.queue_manager.push_front(
                self.current_song
            )

        self.play_song(previous_song, direction=-1)

    # =========================
    # TOGGLE SHUFFLE
    # =========================

    def toggle_shuffle(self):

        self.shuffle_enabled = (
            not self.shuffle_enabled
        )

        # Rebuild the automatic queue (songs added by the user stay).
        if self.current_song and self.playback_source:

            self.queue_manager.set_queue(
                self.build_auto_queue(self.current_song)
            )

        if not self.shuffle_enabled:
            self.shuffle_manager.queue.clear()

        self.update_queue_display()

        if self.shuffle_enabled:
            self.shuffle_btn.setStyleSheet("""
                background-color: #E85D83;
                border-radius: 10px;
            """)
        else:
            self.shuffle_btn.setStyleSheet("")

        self.save_current_state()

    # =========================
    # TOGGLE LOOP
    # =========================

    def toggle_loop(self):

        self.loop_mode += 1

        if self.loop_mode > 2:
            self.loop_mode = 0

        # LOOP OFF
        if self.loop_mode == 0:

            self.loop_btn.setIcon(
                theme.icon("icons/loop_all.svg")
            )

            self.loop_btn.setStyleSheet("")

        # LOOP CURRENT SONG
        elif self.loop_mode == 1:

            self.loop_btn.setIcon(
                theme.icon("icons/loop_one.svg")
            )

            self.loop_btn.setStyleSheet("""
                background-color: #E85D83;
                border-radius: 10px;
            """)

        # LOOP PLAYLIST
        elif self.loop_mode == 2:

            self.loop_btn.setIcon(
                theme.icon("icons/loop_all.svg")
            )

            self.loop_btn.setStyleSheet("""
                background-color: #E85D83;
                border-radius: 10px;
            """)

        self.save_current_state()

    # =========================
    # UPDATE PROGRESS
    # =========================

    def update_progress(self):

        if self.current_song is None:
            return

        if self.paused:
            return

        if self.player.get_state() == vlc.State.Ended:

            self.next_song()

            return

        # Save the timemark every few seconds.
        self._save_tick += 1

        if self._save_tick >= 5:
            self._save_tick = 0
            self.save_current_state()

        current_time = self.player.get_time() // 1000

        if self.song_length > 0:

            progress_percent = int(
                (
                    current_time /
                    self.song_length
                ) * 100
            )

            if not self.user_dragging:

                self.progress.setValue(
                    progress_percent
                )

                current_min = current_time // 60
                current_sec = current_time % 60

                total_min = self.song_length // 60
                total_sec = self.song_length % 60

                self.time_label.setText(
                    f"{current_min}:{current_sec:02d} / "
                    f"{total_min}:{total_sec:02d}"
                )

            else:

                preview_time = int(
                    (self.pending_seek / 100)
                    * self.song_length
                )

                preview_min = preview_time // 60
                preview_sec = preview_time % 60

                total_min = self.song_length // 60
                total_sec = self.song_length % 60

                self.time_label.setText(
                    f"{preview_min}:{preview_sec:02d} / "
                    f"{total_min}:{total_sec:02d}"
                )

    # =========================
    # RENAME PLAYLIST
    # =========================

    def rename_selected_playlist(self):

        item = self.sidebar.currentItem()

        if not item:
            return

        playlist = None

        playlist_id = item.data(Qt.UserRole)
        for saved_playlist in self.saved_playlists:

            if saved_playlist["id"] == playlist_id:
                playlist = saved_playlist
                break

        if not playlist:
            return

        def save_name(new_name):

            if not new_name:
                return

            if rename_playlist(playlist, new_name):
                item.setText(new_name)

                save_playlists(
                    self.saved_playlists
                )

                self.rename_overlay.deleteLater()

        def cancel_rename():
            self.rename_overlay.deleteLater()

        self.rename_overlay = RenamePlaylistOverlay(
            self,
            playlist["name"],
            save_name,
            cancel_rename
        )

        self.rename_overlay.show()
        self.rename_overlay.raise_()

    # =========================
    # DELETE PLAYLIST
    # =========================

    def delete_selected_playlist(self):

        item = self.sidebar.currentItem()

        if not item:
            return

        playlist_id = item.data(Qt.UserRole)

        playlist = None

        for saved_playlist in self.saved_playlists:

            if saved_playlist["id"] == playlist_id:
                playlist = saved_playlist
                break

        if not playlist:
            return

        if delete_playlist(
            self.saved_playlists,
            playlist
        ):

            row = self.sidebar.row(item)

            self.sidebar.takeItem(row)

            save_playlists(
                self.saved_playlists
            )

    # =========================
    # PLAYLIST CONTEXT MENU
    # =========================

    def playlist_context_menu(self, position):

        item = self.sidebar.itemAt(position)

        if not item:
            return

        self.sidebar.setCurrentItem(item)

        menu = QMenu(self)

        rename_action = menu.addAction(
            "Rename Playlist"
        )

        delete_action = menu.addAction(
            "Delete Playlist"
        )

        action = menu.exec(
            self.sidebar.mapToGlobal(position)
        )

        if action == rename_action:

            self.rename_selected_playlist()

        elif action == delete_action:

            self.delete_selected_playlist()

    # =========================
    # CHANGE VOLUME
    # =========================

    def change_volume(self, value):

        self.player.audio_set_volume(value)

        self.save_current_state()

# =========================
# RUN APP
# =========================

app = QApplication(sys.argv)

window = RayPlayer()
window.show()

QTimer.singleShot(100, window.bring_to_front)

# Stop the waveform visualizer's capture thread cleanly on shutdown rather than
# letting Qt tear it down mid-run.
app.aboutToQuit.connect(window.save_current_state)
app.aboutToQuit.connect(window.viz_stop)

sys.exit(app.exec())