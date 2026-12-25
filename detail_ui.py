"""Detail tray for RayPlayer: YouTube descriptions, link rows and faded text."""

import glob
import html
import json
import os
import re
import socket
import threading
import time
import unicodedata

from PySide6.QtCore import (
    QObject,
    QRect,
    QSize,
    QUrl,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QBrush,
    QColor,
    QDesktopServices,
    QFontMetrics,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPalette,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStyle,
    QStyleOptionViewItem,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)
from urllib.parse import (
    parse_qs,
    parse_qsl,
    urlencode,
    urlparse,
    urlsplit,
    urlunsplit,
)

import theme

# ===========================================================================
# Faded single-line text
# ===========================================================================

FADE_WIDTH = 56


def draw_faded_text(painter, rect, text, color, align=Qt.AlignLeft):
    metrics = QFontMetrics(painter.font())
    pen_color = QColor(color)

    painter.save()

    if metrics.horizontalAdvance(text) <= rect.width():
        painter.setPen(pen_color)
    else:
        align = Qt.AlignLeft
        text = metrics.elidedText(text, Qt.ElideRight, rect.width())
        end = rect.left() + metrics.horizontalAdvance(text)

        faded = QColor(pen_color)
        faded.setAlpha(40)

        gradient = QLinearGradient(max(rect.left(), end - FADE_WIDTH), 0, end, 0)
        gradient.setColorAt(0.0, pen_color)
        gradient.setColorAt(1.0, faded)
        painter.setPen(QPen(QBrush(gradient), 1))

    painter.drawText(rect, align | Qt.AlignVCenter | Qt.TextSingleLine, text)
    painter.restore()


class FadeLabel(QLabel):
    """A QLabel that never forces its parent to grow wider."""

    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)

    def setText(self, text):
        super().setText(text)
        self.setToolTip(text)

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setFont(self.font())
        draw_faded_text(
            painter, self.contentsRect(), self.text(),
            self.palette().color(QPalette.WindowText),
            self.alignment() & Qt.AlignHorizontal_Mask,
        )


class FadeDelegate(QStyledItemDelegate):
    """The same effect for QListWidget rows."""

    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)

        # Disabled rows are the queue's section headers: bold accent
        # text, with no hover or selection background.
        if not index.flags() & Qt.ItemIsEnabled:
            font = opt.font
            font.setPixelSize(theme.FONT_SECTION)
            font.setBold(True)

            painter.save()
            painter.setFont(font)
            draw_faded_text(
                painter, opt.rect.adjusted(8, 8, -8, 0), opt.text,
                theme.ACCENT,
            )
            painter.restore()
            return

        widget = opt.widget
        style = widget.style() if widget else QApplication.style()
        text = opt.text
        rect = QRect(style.subElementRect(QStyle.SE_ItemViewItemText, opt, widget))

        # Let the stylesheet draw selection / hover, then add the text.
        opt.text = ""
        style.drawControl(QStyle.CE_ItemViewItem, opt, painter, widget)

        group = (
            QPalette.Normal if opt.state & QStyle.State_Enabled
            else QPalette.Disabled
        )

        painter.save()
        painter.setFont(opt.font)
        draw_faded_text(
            painter, rect.adjusted(2, 0, -2, 0), text,
            opt.palette.color(group, QPalette.Text),
        )
        painter.restore()


def fade_list(list_widget):
    list_widget.setItemDelegate(FadeDelegate(list_widget))
    list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)


# ===========================================================================
# Finding, cleaning and fetching descriptions
# ===========================================================================

CACHE_FILE = os.path.join(
    os.path.dirname(os.path.abspath(__file__)),
    "descriptions_cache.json",
)

MIN_REQUEST_INTERVAL = 5          # seconds between YouTube requests
UNAVAILABLE_TTL = 24 * 60 * 60    # "no description" / "video gone"
FAILURE_COOLDOWN = 60             # offline / error, kept in memory only

_VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


# ---------------------------------------------------------------------------
# Finding the track's URL
# ---------------------------------------------------------------------------

def extract_video_id(url):
    if not isinstance(url, str):
        return None

    url = url.strip()

    if "://" not in url:
        url = "https://" + url

    try:
        parts = urlparse(url)
        host = (parts.hostname or "").lower()
    except ValueError:
        return None

    candidate = ""

    if host == "youtu.be":
        candidate = parts.path.strip("/").split("/")[0]

    elif host == "youtube.com" or host.endswith(".youtube.com"):
        segments = parts.path.strip("/").split("/")

        if segments[0] == "watch":
            candidate = parse_qs(parts.query).get("v", [""])[0]
        elif segments[0] in ("shorts", "embed", "live") and len(segments) > 1:
            candidate = segments[1]

    return candidate if _VIDEO_ID.match(candidate) else None


def _normalize(name):
    """Compare names loosely: downloaders swap characters such as | / : ?"""
    name = unicodedata.normalize("NFKC", str(name)).casefold()
    name = re.sub(r"\[[a-z0-9_-]{11}\]\s*$", "", name)
    return "".join(c for c in name if c.isalnum())


def _stem(value):
    base = re.split(r"[\\/]", value)[-1]
    return re.sub(
        r"\.(mp3|wav|ogg|m4a|webm|opus|mp4|flac)$", "", base, flags=re.I
    )


def _url_in_entry(entry):
    for key in ("webpage_url", "youtube_url", "original_url", "url", "link"):
        if extract_video_id(entry.get(key)):
            return entry[key]

    for value in entry.values():
        if extract_video_id(value):
            return value

    for key in ("video_id", "videoId", "youtube_id", "id"):
        value = entry.get(key)
        if isinstance(value, str) and _VIDEO_ID.match(value):
            return "https://www.youtube.com/watch?v=" + value

    return None


def _search(node, names):
    """Find the dict (or "filename": url pair) that describes this track."""

    if isinstance(node, dict):

        for key, value in node.items():
            if _normalize(_stem(key)) in names:
                if extract_video_id(value):
                    return value
                if isinstance(value, dict) and _url_in_entry(value):
                    return _url_in_entry(value)

        for key in ("filename", "_filename", "filepath", "file", "path",
                    "title", "name"):
            value = node.get(key)
            if isinstance(value, str) and _normalize(_stem(value)) in names:
                url = _url_in_entry(node)
                if url:
                    return url

        children = node.values()

    elif isinstance(node, list):
        children = node

    else:
        return None

    for child in children:
        url = _search(child, names)
        if url:
            return url

    return None


def find_track_url(song):
    folder = os.path.dirname(song)
    stem = os.path.splitext(os.path.basename(song))[0]

    names = {
        _normalize(stem),
        # "01 - Title" also matches a stored "Title"
        _normalize(re.sub(r"^\d{1,3}\s*[-._)]\s*", "", stem)),
    }
    names.discard("")

    for path in sorted(glob.glob(os.path.join(glob.escape(folder), "*.json"))):

        try:
            with open(path, encoding="utf-8-sig") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue

        # Per-track sidecar: "Song.json" or "Song.info.json"
        sidecar = re.sub(r"(\.info)?\.json$", "", os.path.basename(path))

        if isinstance(data, dict) and _normalize(sidecar) in names:
            url = _url_in_entry(data)
            if url:
                return url

        url = _search(data, names)

        if url:
            return url

    return None


# ---------------------------------------------------------------------------
# Cleaning
# ---------------------------------------------------------------------------

_JUNK_DOMAINS = (
    r"instagram\.com|twitter\.com|x\.com|facebook\.com|fb\.me|tiktok\.com|"
    r"discord\.(?:gg|com)|twitch\.tv|snapchat\.com|threads\.net|t\.me|"
    r"reddit\.com|patreon\.com|ko-fi\.com|buymeacoffee\.com|paypal\.(?:me|com)|"
    r"bit\.ly|linktr\.ee|lnk\.to|ffm\.to|smarturl\.it|amzn\.to|teespring\.com|"
    r"youtube\.com/(?:@|channel/|c/|user/|subscription_center)[^\s]*"
)

_JUNK_URL = re.compile(
    r"(?:https?://)?(?<![\w.-])(?:[\w-]+\.)*(?:" + _JUNK_DOMAINS + r")"
    r"(?![\w.-])(?:[/?#]\S*)?",
    re.I,
)

_HASHTAG = re.compile(r"(?<![\w&/])[#＃](?=\w*[^\W\d_])\w+")

# Words that carry no information once their link is gone
_FILLER = re.compile(
    r"\b(?:follow|subscribe|like|share|join|support|check|out|find|connect|"
    r"with|me|us|my|our|on|to|the|for|more|and|here|at|a|an|channel|server|"
    r"instagram|insta|ig|twitter|x|facebook|fb|tiktok|discord|twitch|"
    r"snapchat|threads|telegram|reddit|patreon|ko-?fi|paypal|merch|store|"
    r"shop|youtube|yt|social|socials|media|links?)\b",
    re.I,
)


def _is_filler(text):
    return not any(c.isalnum() for c in _FILLER.sub("", text))


def clean_description(raw):
    lines = []

    for line in (raw or "").replace("\r\n", "\n").split("\n"):
        stripped = _HASHTAG.sub("", line)
        stripped, links = _JUNK_URL.subn("", stripped)
        changed = stripped != line
        stripped = re.sub(r"[ \t]{2,}", " ", stripped).strip()

        if changed:
            stripped = stripped.rstrip(" :-|>→👉▶").strip()

            # Drop "Instagram:" leftovers, keep "Art by Mika"
            if _is_filler(stripped):
                continue

        # "Follow me:" style headings
        elif stripped.endswith(":") and _is_filler(stripped):
            continue

        lines.append(stripped)

    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


# ---------------------------------------------------------------------------
# Retrieval
# ---------------------------------------------------------------------------

def _online():
    try:
        socket.create_connection(("www.youtube.com", 443), timeout=5).close()
        return True
    except OSError:
        return False


def _fetch(video_id):
    """Return (status, description). Runs on a background thread."""
    try:
        import yt_dlp

        options = {
            "quiet": True,
            "no_warnings": True,
            "skip_download": True,
            "noplaylist": True,
            "socket_timeout": 15,
        }

        with yt_dlp.YoutubeDL(options) as ydl:
            info = ydl.extract_info(
                "https://www.youtube.com/watch?v=" + video_id,
                download=False,
                process=False,      # metadata only, no format selection
            )

        text = clean_description(info.get("description"))
        return ("available" if text else "empty"), text

    except Exception as e:
        print("DESCRIPTION ERROR:", e)
        message = str(e).lower()

        # Rate limit / bot check: temporary, even if worded "unavailable"
        if any(s in message for s in ("not a bot", "try again later", "429")):
            return "error", ""

        if any(s in message for s in (
            "video unavailable", "private video", "has been removed",
            "account associated", "not available", "confirm your age",
            "members-only",
        )):
            return "unavailable", ""

        return ("error" if _online() else "offline"), ""


class DescriptionService(QObject):

    # video_id, status, description, from_cache, refresh_failed
    result = Signal(str, str, str, bool, bool)
    _done = Signal(str, str, str)

    def __init__(self, parent=None, cache_file=CACHE_FILE):
        super().__init__(parent)
        self._cache_file = cache_file
        self._cache = self._load()
        self._failures = {}          # video_id -> (status, time)
        self._active = None          # video_id being fetched
        self._pending = None         # only the newest waiting request
        self._wanted = None
        self._last_request = 0.0
        self._done.connect(self._on_done, Qt.QueuedConnection)

    def request(self, video_id, force=False):
        """Returns True if the answer will arrive later."""
        self._wanted = video_id
        self._pending = None

        if not force:
            entry = self._cache.get(video_id)

            if entry and (
                entry["status"] == "available"
                or time.time() - entry["retrieved_at"] < UNAVAILABLE_TTL
            ):
                self.result.emit(
                    video_id, entry["status"], entry["description"],
                    True, False
                )
                return False

            status, when = self._failures.get(video_id, (None, 0))

            if status and time.time() - when < FAILURE_COOLDOWN:
                self.result.emit(video_id, status, "", False, False)
                return False

        if self._active is None:
            self._start(video_id)
        elif self._active != video_id:
            self._pending = (video_id, force)

        return True

    def _start(self, video_id):
        self._active = video_id
        delay = max(
            0.0,
            self._last_request + MIN_REQUEST_INTERVAL - time.monotonic()
        )

        # Daemon thread: a slow request never delays closing the app.
        threading.Thread(
            target=self._run, args=(video_id, delay), daemon=True
        ).start()

    def _run(self, video_id, delay):
        time.sleep(delay)
        status, text = _fetch(video_id)

        try:
            self._done.emit(video_id, status, text)
        except RuntimeError:
            pass  # app is shutting down

    def _on_done(self, video_id, status, text):
        self._active = None
        self._last_request = time.monotonic()

        old = self._cache.get(video_id)
        have_old = bool(old and old["status"] == "available")
        failed = status in ("offline", "error")

        if failed:
            self._failures[video_id] = (status, time.time())
        else:
            self._failures.pop(video_id, None)

        # A saved description is never replaced by a failure.
        keep_old = have_old and (failed or status == "unavailable")

        if not failed and not keep_old:
            self._cache[video_id] = {
                "description": text,
                "retrieved_at": int(time.time()),
                "status": status,
            }
            self._save()

        if video_id == self._wanted:
            if keep_old:
                self.result.emit(
                    video_id, "available", old["description"], True, True
                )
            else:
                self.result.emit(video_id, status, text, False, False)

        if self._pending:
            next_id, force = self._pending
            self.request(next_id, force)

    def _load(self):
        try:
            with open(self._cache_file, encoding="utf-8") as f:
                data = json.load(f)

            return {
                key: value for key, value in data.items()
                if isinstance(value, dict)
                and {"description", "retrieved_at", "status"} <= value.keys()
            }
        except (OSError, ValueError, AttributeError):
            return {}

    def _save(self):
        tmp = self._cache_file + ".tmp"

        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._cache, f, ensure_ascii=False, indent=2)

            os.replace(tmp, self._cache_file)
        except OSError as e:
            print("DESCRIPTION CACHE SAVE FAILED:", e)


# ===========================================================================
# Link rows and description layout
# ===========================================================================

URL = re.compile(r"(?:https?://|\bwww\.)[^\s<>\"]+", re.I)

# 1:23, 01:23 or 1:02:03 (also with the full-width colon)
TIMESTAMP = re.compile(
    r"(?<![\d:：])(?:(\d{1,2})[:：])?(\d{1,2})[:：]([0-5]\d)(?![\d:：])"
)

PLATFORMS = (
    ("spotify.com", "Spotify"), ("music.apple.com", "Apple Music"),
    ("music.amazon", "Amazon Music"), ("amazon.", "Amazon"),
    ("bandcamp.com", "Bandcamp"), ("soundcloud.com", "SoundCloud"),
    ("youtube.com", "YouTube"), ("youtu.be", "YouTube"),
)


def _clean_url(url):
    """Full address to open, minus tracking parameters."""
    url = url.rstrip(".,;:!?)]}」』）】")

    if not url.lower().startswith("http"):
        url = "https://" + url

    try:
        parts = urlsplit(url)
    except ValueError:
        return url

    query = [
        (k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
        if k != "si" and not k.startswith("utm_")
    ]
    return urlunsplit(parts._replace(query=urlencode(query)))


def _short(url):
    """What is shown: no https://, no www., no trailing slash."""
    return re.sub(r"^https?://(www\.)?", "", url, flags=re.I).rstrip("/")


def _platform(url):
    host = _short(url).split("/")[0].lower()

    for needle, name in PLATFORMS:
        if needle in host:
            return name

    return "Website"


def _label_for(label, url):
    label = label.strip(" :-–—|▶►→👉")

    if not label:
        return _platform(url)

    if label.lower() in ("web", "website", "hp", "site"):
        return "Website"

    # "spotify" / "bandcamp" -> proper spelling
    if label.lower().replace(" ", "") == _platform(url).lower().replace(" ", ""):
        return _platform(url)

    return label[0].upper() + label[1:]


def parse(text):
    """Return ("link", label, url), ("text", line) and ("gap",) blocks."""
    blocks = []

    for line in text.split("\n"):
        line = line.strip()
        match = URL.search(line)

        if not line:
            blocks.append(("gap",))
            continue

        before = line[:match.start()].strip() if match else ""

        # "Label: link" or a bare link gets its own row.
        if (
            match and match.end() == len(line)
            and (not before or (before[-1] in ":：-|▶►→👉" and len(before) <= 40))
        ):
            url = _clean_url(match.group())
            label = _label_for(before.rstrip("："), url)

            # "Label:" alone on the previous line belongs to this link
            if not before and blocks and blocks[-1][0] == "text":
                previous = blocks[-1][1]
                if previous.endswith((":", "：")) and len(previous) <= 40:
                    blocks.pop()
                    label = _label_for(previous.rstrip("："), url)

            blocks.append(("link", label, url))
        else:
            blocks.append(("text", line))

    return blocks


def _open(url):
    if url.lower().startswith(("http://", "https://")):
        QDesktopServices.openUrl(QUrl(url))


class LinkLabel(FadeLabel):

    def __init__(self, url):
        super().__init__(_short(url))
        self.url = url
        self.setToolTip(_short(url))
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet("color: #64B5F6; background: transparent;")

        copy = QAction("Copy link", self)
        copy.triggered.connect(
            lambda: QGuiApplication.clipboard().setText(self.url)
        )
        self.addAction(copy)
        self.setContextMenuPolicy(Qt.ActionsContextMenu)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            _open(self.url)

    def enterEvent(self, event):
        font = self.font()
        font.setUnderline(True)
        self.setFont(font)

    def leaveEvent(self, event):
        font = self.font()
        font.setUnderline(False)
        self.setFont(font)


def _plain_html(value):
    """Escape ordinary text and turn timestamps into seek: links."""

    pieces, last = [], 0

    for match in TIMESTAMP.finditer(value):
        hours, minutes, seconds = (int(g or 0) for g in match.groups())
        total = hours * 3600 + minutes * 60 + seconds

        pieces.append(html.escape(value[last:match.start()]))
        pieces.append(
            f'<a href="seek:{total}" style="color:#64B5F6;">'
            f"{match.group()}</a>"
        )
        last = match.end()

    pieces.append(html.escape(value[last:]))
    return "".join(pieces)


class FadeTextLabel(QLabel):
    """One line of rich text that fades out at the right edge. Unlike
    FadeLabel it keeps its links clickable."""

    def minimumSizeHint(self):
        return QSize(0, super().minimumSizeHint().height())

    def paintEvent(self, event):
        super().paintEvent(event)

        if self.sizeHint().width() <= self.width():
            return

        start = max(0, self.width() - FADE_WIDTH)
        clear = QColor(theme.SURFACE)
        clear.setAlpha(0)

        gradient = QLinearGradient(start, 0, self.width(), 0)
        gradient.setColorAt(0.0, clear)
        gradient.setColorAt(1.0, QColor(theme.SURFACE))

        painter = QPainter(self)
        painter.fillRect(
            start, 0, self.width() - start, self.height(), QBrush(gradient)
        )


def _text_label(line, on_link, wrap=False):
    pieces, last = [], 0

    for match in URL.finditer(line):
        url = _clean_url(match.group())
        shown = _short(url)

        if len(shown) > 32:
            shown = shown[:31] + "…"

        pieces.append(_plain_html(line[last:match.start()]))
        pieces.append(
            f'<a href="{html.escape(url)}" style="color:#64B5F6;">'
            f"{html.escape(shown)}</a>"
        )
        last = match.start() + len(match.group().rstrip(".,;:!?)]}」』）】"))

    pieces.append(_plain_html(line[last:]))

    text = "".join(pieces)

    if wrap:
        label = QLabel(text)
        label.setWordWrap(True)
    else:
        label = FadeTextLabel(text)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        label.setToolTip(line)     # hover to read the whole line

    label.setTextFormat(Qt.RichText)
    label.setTextInteractionFlags(Qt.TextBrowserInteraction)
    label.linkActivated.connect(on_link)
    label.setStyleSheet("background: transparent;")
    return label


class DescriptionView(QScrollArea):

    seek_requested = Signal(int)     # seconds

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = ""
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)

    def _on_link(self, link):
        if link.startswith("seek:"):
            self.seek_requested.emit(int(link[5:]))
        else:
            _open(link)

    def toPlainText(self):
        return self._text

    def setPlainText(self, text, wrap=False):
        self._text = text

        body = QWidget()
        body.setObjectName("descriptionBody")
        body.setStyleSheet(
            "QWidget#descriptionBody {"
            f" background: {theme.SURFACE};"
            f" border-radius: {theme.RADIUS_MD}px; }}"
        )

        layout = QVBoxLayout(body)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(4)

        for block in parse(text):
            if block[0] == "gap":
                layout.addSpacing(10)

            elif block[0] == "text":
                layout.addWidget(_text_label(block[1], self._on_link, wrap))

            else:
                _, name, url = block

                title = FadeLabel(name)
                title.setProperty("role", "metadata")
                title.setStyleSheet("background: transparent; padding-top: 4px;")

                layout.addWidget(title)
                layout.addWidget(LinkLabel(url))

        layout.addStretch()
        self.setWidget(body)    # Qt deletes the previous one


# ===========================================================================
# The Detail view
# ===========================================================================

MESSAGES = {
    "empty": "No description available",
    "unavailable": "Description unavailable",
    "offline": "Description unavailable",
    "error": "Couldn't retrieve description",
}


class DetailPanel(QWidget):

    seek_requested = Signal(int)     # seconds

    def __init__(self, parent=None):
        super().__init__(parent)

        self._song = None
        self._video_id = None
        self._loaded_song = None

        self.service = DescriptionService(self)
        self.service.result.connect(self._on_result)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.indicator = QLabel()
        self.indicator.setProperty("role", "metadata")
        self.indicator.setWordWrap(True)

        self.text = DescriptionView()
        self.text.seek_requested.connect(self.seek_requested)

        self.refresh_btn = QPushButton("Refresh")
        self.refresh_btn.clicked.connect(self.refresh)

        footer = QHBoxLayout()
        footer.addWidget(self.indicator, 1)
        footer.addWidget(self.refresh_btn)

        layout.addWidget(self.text, 1)
        layout.addLayout(footer)

        self._show_message("No song playing")

    def set_song(self, song):
        """Remember the current track. Nothing is fetched until load()."""
        if song != self._song:
            self._song = song
            self._loaded_song = None
            self._video_id = None
            self._show_message("" if song else "No song playing")

    def load(self):
        """Call when the Detail view is on screen."""
        if self._song and self._loaded_song != self._song:
            self._request(force=False)

    def refresh(self):
        if self._song:
            self._request(force=True)

    def _request(self, force):
        self._loaded_song = self._song
        url = find_track_url(self._song)
        self._video_id = extract_video_id(url)

        if not self._video_id:
            self._show_message("No YouTube link found for this track")
            self.refresh_btn.setEnabled(True)  # JSON may be added later
            return

        old_text = self.text.toPlainText()

        if self.service.request(self._video_id, force):
            self.indicator.setText("Loading...")
            self.refresh_btn.setEnabled(False)

            if not force or not old_text:
                self.text.setPlainText("")

    def _show_message(self, message):
        self.text.setPlainText(message, wrap=True)
        self.indicator.setText("")
        self.refresh_btn.setEnabled(False)

    def _on_result(self, video_id, status, description, cached, failed):
        if video_id != self._video_id:
            return

        if status == "available":
            self.text.setPlainText(description)
        else:
            self.text.setPlainText(MESSAGES[status], wrap=True)

        if failed:
            self.indicator.setText("Refresh failed, showing saved copy")
        else:
            self.indicator.setText("● From cache" if cached else "")

        self.refresh_btn.setEnabled(True)
