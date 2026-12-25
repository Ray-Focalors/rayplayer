# RayPlayer

> **README STATUS: DRAFT**
>
> This README is a work in progress and is not the final version. Its contents, feature descriptions, structure, and documentation may change as RayPlayer continues to develop.

A lightweight desktop music player built with Python and PySide6, designed for straightforward local music playback, library management, and Discord Rich Presence.

No ads. No account required. Just your music.

## Features

- **Local Music Playback** — Play music stored on your device using VLC.
- **Music Library** — Import music folders and browse your local collection.
- **Local Cover Art** — Display album artwork using locally available metadata and image files.
- **Discord Rich Presence** — Show your currently playing music on Discord without requiring a login or OAuth authentication.
- **Audio Visualizer** — An oscilloscope-style visualizer that reacts to audio playback.
- **Add to Queue** — Add songs to the playback queue without replacing the current track.

## Playlist Import

RayPlayer is designed to support two playlist-import methods:

- **Import from Local Folder** — Add an existing music folder to your library.
- **Import from YouTube** — Download a playlist into a selected folder through the integrated PlaylistSync workflow.

Imported folders are automatically added to the music library.

*YouTube playlist importing is under integration and may not be available in every build.*

## Built With

| Technology | Purpose |
|---|---|
| Python | Core application |
| PySide6 | User interface |
| VLC | Audio playback |
| Mutagen | Audio metadata |
| NumPy | Audio processing |
| Pillow | Image and cover-art handling |
| pypresence | Discord Rich Presence |

## Requirements

- Windows
- Python 3.12.3
- VLC Media Player
- Required Python packages listed in `requirements.txt`

## Installation

1. Clone or download this repository.
2. Install the required Python packages:

   ```bash
   pip install -r requirements.txt
   ```

3. Make sure VLC Media Player is installed.
4. Start the application:

   ```bash
   python main.py
   ```

## Project Structure

```text
RayPlayer/
├── main.py
├── effects.py
├── requirements.txt
└── ...
```

The project structure may change as development continues.

## Development

RayPlayer is an actively developed personal project. Features, interface elements, and internal implementations may change between versions.

## License

See the `LICENSE` file for licensing information.
