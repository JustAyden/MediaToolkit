# MediaToolkit

**A powerful, all-in-one media toolkit for Windows.**

Download, convert, and manage audio and video files
through a modern desktop interface.

![Version](https://img.shields.io/github/v/release/JustAyden/MediaToolkit)
![Platform](https://img.shields.io/badge/Platform-Windows-blue)
![Language](https://img.shields.io/badge/Language-Python-yellow)
![Stars](https://img.shields.io/github/stars/JustAyden/MediaToolkit)

---

## Download

Get the latest version from the
[Releases page](https://github.com/JustAyden/MediaToolkit/releases/latest).

No Python installation required for the standalone executable.

## Features

### Media Downloader
- YouTube, SoundCloud and yt-dlp-supported websites
- Video downloads up to the source resolution
- MP3, FLAC, Opus, WAV and M4A audio
- Adjustable audio bitrate
- Download progress, speed and ETA
- Cancel downloads at any time

### Media Converter
- Drag-and-drop file support
- Video and audio conversion
- Resolution and bitrate selection
- Automatic media detection
- Original files remain untouched

### Built-in Utilities
- Bundled FFmpeg and FFprobe
- Automatic temporary file cleanup
- Safe file naming
- Error logging
- No silent file overwrites

## Screenshots

<img width="1920" height="1032" alt="img1" src="https://github.com/user-attachments/assets/a6a36965-ea78-4c3c-83c7-d4949cd684d0" />
<img width="1920" height="1032" alt="img2" src="https://github.com/user-attachments/assets/16abfbb6-04df-4158-bc8c-f4138fc92b9e" />
<img width="1920" height="1032" alt="img3" src="https://github.com/user-attachments/assets/ddea2ba3-14ce-46e5-8000-8c1052c95c59" />


## Installation

1. Download the latest release.
2. Extract the downloaded archive if necessary.
3. Launch MediaToolkit.exe.

## Development

### Requirements
- Windows
- Python 3.10+
- FFmpeg and FFprobe

### Setup

```bash
py -3 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python run.py
```

### Run Tests

```bash
python -m pytest
```

### Build Executable

```bash
build.bat
```

The compiled application will appear in `dist/`.

## Technology Stack

- Python
- PySide6
- yt-dlp
- FFmpeg
- FFprobe
- PyInstaller
- pytest

## Contributing

Contributions, suggestions and bug reports are welcome.

Open an issue or submit a pull request.

## Disclaimer

Only download content you have permission to save.
Respect copyright laws and the terms of service of
the websites you use.

## Credits

Built by [JustAyden](https://github.com/JustAyden).
Co-authored-by: Claude <noreply@anthropic.com>

Powered by yt-dlp, FFmpeg and PySide6.
