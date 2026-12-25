import os
import re

SUPPORTED_FORMATS = (".mp3", ".wav", ".ogg")


def scan_folder(folder):
    songs = []

    files = sorted(
        os.listdir(folder),
        key=lambda x: [
            int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", x)
        ]
    )

    for file in files:

        if file.lower().endswith(SUPPORTED_FORMATS):
            
            name = os.path.splitext(file)[0]

            songs.append(
                (
                    name,
                    os.path.join(folder, file)
                )
            )

    return songs