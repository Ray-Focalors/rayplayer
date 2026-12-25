from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

# ---- Palettes ----
# Every key here becomes a module-level name (theme.BG, theme.TEXT, ...)
# when set_theme() is called, so other modules can keep using
# `theme.SURFACE` etc. and always see the active palette.

PALETTES = {
    "Dark": {
        "BG": "#0A0A0A",            # app background
        "SURFACE": "#141414",       # panels, lists, group boxes
        "SURFACE_ALT": "#1C1C1C",   # buttons, inputs (slightly raised off BG)
        "SLIDER_TRACK": "#1C1C1C",
        "BORDER": "#262626",
        "TEXT": "#F2F2F2",
        "TEXT_MUTED": "#9A9A9A",
        "ACCENT": "#E53935",        # primary red — used sparingly, only for
                                    # the single most important action
        "ACCENT_HOVER": "#FF4B45",
        "ACCENT_PRESSED": "#B92B27",
        "HOVER": "#201212",
        "PRESSED": "#150C0C",
    },
    "Light": {
        "BG": "#F2F2F2",
        "SURFACE": "#FFFFFF",
        "SURFACE_ALT": "#E6E6E6",
        "SLIDER_TRACK": "#CFCFCF",
        "BORDER": "#CFCFCF",
        "TEXT": "#1A1A1A",
        "TEXT_MUTED": "#666666",
        "ACCENT": "#E53935",
        "ACCENT_HOVER": "#F0524E",
        "ACCENT_PRESSED": "#B92B27",
        "HOVER": "#F7E6E5",
        "PRESSED": "#EFD3D1",
    },
}

THEME_NAMES = tuple(PALETTES)

# ---- Radius (modest — nothing here is a pill) ----
RADIUS_SM = 4
RADIUS_MD = 6

# ---- Type scale ----
FONT_BASE = 13         # default body text
FONT_LABEL = 12        # metadata / secondary text (artist name, time)
FONT_BODY = 14         # list items, buttons, inputs
FONT_SECTION = 16      # section headers (Playlists, Queue, group box titles)
FONT_NOW_PLAYING = 21  # current song title — the one thing on the
                        # player screen that should read first

# ---- Scrollbars ----
SCROLL_HANDLE = "#3A3437"         # resting
SCROLL_HANDLE_HOVER = "#E85D83"   # pointer on the handle

current_theme = "Dark"
STYLESHEET = ""


def _build_stylesheet():
    # Names below resolve against the module globals at call time, so
    # they always reflect the palette last applied by set_theme().
    return f"""
    QWidget {{
        background-color: {BG};
        color: {TEXT};
        font-size: {FONT_BASE}px;
    }}

    QLabel[role="section-title"] {{
        font-size: {FONT_SECTION}px;
        font-weight: 600;
        padding: 2px 0 6px 0;
    }}

    QLabel[role="metadata"] {{
        color: {TEXT_MUTED};
        font-size: {FONT_LABEL}px;
    }}

    QLabel[role="now-playing-title"] {{
        font-size: {FONT_NOW_PLAYING}px;
        font-weight: 600;
    }}

    QListWidget {{
        background-color: {SURFACE};
        border: 1px solid {BORDER};
        border-radius: {RADIUS_SM}px;
        padding: 4px;
        font-size: {FONT_BODY}px;
    }}

    QListWidget::item {{
        padding: 6px 8px;
        border-radius: {RADIUS_SM}px;
    }}

    QListWidget::item:selected {{
        background-color: {SURFACE_ALT};
        color: {TEXT};
    }}

    QListWidget::item:hover {{
        background-color: {HOVER};
    }}

    /* Default button — secondary by default. Nothing gets to look
       important just by existing. */
    QPushButton {{
        background-color: {SURFACE_ALT};
        border: 1px solid {BORDER};
        border-radius: {RADIUS_SM}px;
        padding: 8px 14px;
        font-size: {FONT_BODY}px;
    }}

    QPushButton:hover {{
        background-color: {HOVER};
    }}

    QPushButton:pressed {{
        background-color: {PRESSED};
    }}

    QPushButton:focus {{
        border: 1px solid {ACCENT};
    }}

    QPushButton:disabled {{
        color: {TEXT_MUTED};
        background-color: {SURFACE};
    }}

    /* Opt-in primary action — used for exactly one button per screen */
    QPushButton#primary {{
        background-color: {ACCENT};
        border: none;
        color: #FFFFFF;
        font-weight: 600;
    }}

    QPushButton#primary:hover {{
        background-color: {ACCENT_HOVER};
    }}

    QPushButton#primary:pressed {{
        background-color: {ACCENT_PRESSED};
    }}

    /* Flat icon-only transport buttons — no card, no border, until
       you actually touch them. Reads as a control, not a component. */
    QPushButton[role="icon"] {{
        background-color: transparent;
        border: none;
        border-radius: {RADIUS_SM}px;
        padding: 8px;
    }}

    QPushButton[role="icon"]:hover {{
        background-color: {SURFACE_ALT};
    }}

    QPushButton[role="icon"]:checked {{
        background-color: {SURFACE_ALT};
        border: 1px solid {ACCENT};
    }}

    /* The one button that should visually win on the player screen */
    QPushButton#playButton {{
        background-color: {ACCENT};
        border: none;
        border-radius: {RADIUS_MD}px;
        padding: 10px 18px;
    }}

    QPushButton#playButton:hover {{
        background-color: {ACCENT_HOVER};
    }}

    QGroupBox {{
        border: 1px solid {BORDER};
        border-radius: {RADIUS_SM}px;
        margin-top: 16px;
        padding: 14px 12px 12px 12px;
        font-size: {FONT_SECTION}px;
        font-weight: 600;
    }}

    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 8px;
        padding: 0 4px;
        color: {TEXT_MUTED};
        font-size: {FONT_LABEL}px;
        font-weight: 600;
    }}

    QCheckBox {{
        font-size: {FONT_BODY}px;
        padding: 5px 0;
        spacing: 8px;
    }}

    QComboBox {{
        background-color: {SURFACE_ALT};
        border: 1px solid {BORDER};
        border-radius: {RADIUS_SM}px;
        padding: 6px 10px;
        min-width: 100px;
    }}

    QComboBox:hover {{
        border: 1px solid {ACCENT};
    }}

    QComboBox QAbstractItemView {{
        background-color: {SURFACE};
        color: {TEXT};
        border: 1px solid {BORDER};
        selection-background-color: {SURFACE_ALT};
        selection-color: {TEXT};
    }}

    QSlider::groove:horizontal {{
        height: 4px;
        background: {SLIDER_TRACK};
        border-radius: 2px;
    }}

    QSlider::sub-page:horizontal {{
        background: {ACCENT};
        border-radius: 2px;
    }}

    QSlider::add-page:horizontal {{
        background: {SLIDER_TRACK};
        border-radius: 2px;
    }}

    QSlider::handle:horizontal {{
        background: {TEXT};
        width: 10px;
        height: 10px;
        margin: -4px 0;
        border-radius: 5px;
    }}

    QSlider::handle:horizontal:hover {{
        background: {ACCENT};
    }}

    /* Thin rounded scrollbars, no arrows, see-through track */
    QScrollBar:vertical {{
        background: transparent;
        border: none;
        width: 8px;
        margin: 0;
    }}

    QScrollBar:horizontal {{
        background: transparent;
        border: none;
        height: 8px;
        margin: 0;
    }}

    QScrollBar::handle {{
        background: {SCROLL_HANDLE};
        border-radius: 4px;
    }}

    QScrollBar::handle:vertical {{
        min-height: 32px;
    }}

    QScrollBar::handle:horizontal {{
        min-width: 32px;
    }}

    QScrollBar::handle:hover,
    QScrollBar::handle:pressed {{
        background: {SCROLL_HANDLE_HOVER};
    }}

    QScrollBar::add-line, QScrollBar::sub-line {{
        width: 0;
        height: 0;
        border: none;
        background: none;
    }}

    QScrollBar::add-page, QScrollBar::sub-page {{
        background: transparent;
    }}
"""


def set_theme(name):
    """Make `name` ("Dark" or "Light") the active palette. Callers must
    re-apply STYLESHEET to their widgets afterwards."""
    global current_theme, STYLESHEET

    if name not in PALETTES:
        name = "Dark"

    current_theme = name
    globals().update(PALETTES[name])
    STYLESHEET = _build_stylesheet()


def icon(path, color=None):
    """Load a monochrome icon and tint it (default: the current text
    colour) so it stays visible on both light and dark backgrounds."""
    base = QIcon(path)

    if base.isNull():
        return base

    pixmap = base.pixmap(128, 128)

    if pixmap.isNull():
        return base

    painter = QPainter(pixmap)
    painter.setCompositionMode(
        QPainter.CompositionMode.CompositionMode_SourceIn
    )
    painter.fillRect(pixmap.rect(), QColor(color or TEXT))
    painter.end()

    return QIcon(pixmap)


set_theme("Dark")
