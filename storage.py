import json
import os

PLAYLIST_FILE = "playlists.json"
STATE_FILE = "state.json"
SETTINGS_FILE = "settings.json"

def save_playlists(playlists):

    with open(PLAYLIST_FILE, "w") as f:

        json.dump(playlists, f, indent=4)

def load_playlists():

    if not os.path.exists(PLAYLIST_FILE):
        return []

    with open(PLAYLIST_FILE, "r") as f:

        return json.load(f)

def save_state(state):

    with open(STATE_FILE, "w") as f:

        json.dump(state, f, indent=4)

def load_state():

    if not os.path.exists(STATE_FILE):
        return {}

    with open(STATE_FILE, "r") as f:

        return json.load(f)

DEFAULT_SETTINGS = {
    "remember_song": True,
    "skip_silence": False,
    "rpc_enabled": True,
    "show_cover": False,
    "visualizer": "waveform",   # "waveform" | "vu" | "off"
}

VISUALIZER_MODES = ("waveform", "vu", "off")


def load_settings():
    """Always returns a complete settings dict (defaults fill any gaps)."""

    settings = DEFAULT_SETTINGS.copy()

    if not os.path.exists(SETTINGS_FILE):
        return settings

    try:
        with open(SETTINGS_FILE, "r") as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return settings

    if isinstance(saved, dict):
        for key in DEFAULT_SETTINGS:
            if key in saved:
                settings[key] = saved[key]

    if settings["visualizer"] not in VISUALIZER_MODES:
        settings["visualizer"] = DEFAULT_SETTINGS["visualizer"]

    return settings


def save_settings(settings):

    with open(SETTINGS_FILE, "w") as f:

        json.dump(settings, f, indent=4)


def get_waveform_cache_dir(music_dir):
    base = os.path.join(
        os.path.dirname(os.path.abspath(music_dir)),
        "Cached",
        "Waveform"
    )

    os.makedirs(base, exist_ok=True)

    return base
