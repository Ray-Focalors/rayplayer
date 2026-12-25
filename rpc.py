# player/rpc.py

import os

from mutagen.easyid3 import EasyID3
from pypresence import Presence
from pypresence.types import ActivityType


class DiscordRPC:
    CLIENT_ID = "1516716734868881558"

    def __init__(self, enabled=True):
        # `enabled` is True only while a live connection to Discord exists.
        self.enabled = False
        self.rpc = None

        if enabled:
            self.connect()

    def connect(self):
        if self.enabled:
            return True

        try:
            self.rpc = Presence(self.CLIENT_ID)
            self.rpc.connect()
            self.enabled = True
            print("RPC CONNECTED")
        except Exception as e:
            self.rpc = None
            self.enabled = False
            print("RPC FAILED:", e)

        return self.enabled

    def disconnect(self):
        """Clear the status from Discord and close the connection."""
        if self.rpc is not None:
            try:
                self.rpc.clear()
            except Exception:
                pass

            try:
                self.rpc.close()
            except Exception:
                pass

        self.rpc = None
        self.enabled = False

    def update(self, song, start_time, song_length):
        if not self.enabled:
            return

        filename = os.path.basename(song)

        try:
            audio = EasyID3(song)
            title = audio.get("title", [filename])[0]
            artist = audio.get("artist", ["Unknown Artist"])[0]
        except Exception:
            title = filename
            artist = "Unknown Artist"

        try:
            self.rpc.update(
                activity_type=ActivityType.LISTENING,
                details=title,
                state=artist,
                large_image="music",
                start=int(start_time),
                end=int(start_time + song_length)
            )
        except Exception as e:
            print("RPC ERROR:", e)
