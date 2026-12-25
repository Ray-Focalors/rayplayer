from fileinput import filename
import os
from io import BytesIO

from mutagen.easyid3 import EasyID3
from mutagen.id3 import ID3
from mutagen.mp3 import MP3

from PIL import Image
from PySide6.QtGui import QPixmap
from pathlib import Path


class MetadataManager:

    @staticmethod
    def get_metadata(song):

        filename = os.path.basename(song)
    
        title = os.path.splitext(filename)[0]
        artist = "Unknown Artist"
        length = 0

        try:
            audio = EasyID3(song)

            if "title" in audio:
                title = audio["title"][0]

            if "artist" in audio:
                artist = audio["artist"][0]

        except Exception:
            pass

        try:
            audio_info = MP3(song)
            length = int(audio_info.info.length)

        except Exception:
            pass
        
        return title, artist, length

    @staticmethod
    def get_cover(song):
        try:
            tags = ID3(song)

            for tag in tags.values():

                if tag.FrameID == "APIC":

                    image = Image.open(BytesIO(tag.data))

                    # Never cropped; only very large art is scaled down.
                    image.thumbnail((1280, 1280), Image.Resampling.LANCZOS)

                    buffer = BytesIO()
                    image.convert("RGBA").save(buffer, "PNG")

                    pixmap = QPixmap()

                    if pixmap.loadFromData(buffer.getvalue()):
                        return pixmap

        except Exception:
            pass

        return None