# MediaToolkit

**A powerful, all-in-one media toolkit for Windows.**

Download, convert, and manage audio and video files
through a modern desktop interface.

[![Latest release](https://img.shields.io/github/v/release/JustAyden/MediaToolkit?label=release)](https://github.com/JustAyden/MediaToolkit/releases/latest)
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
- Playlist downloads into a folder named after the playlist, numbered in order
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

## Playlists

Paste a playlist link and click **Fetch info**. For a video link that belongs to a playlist,
tick **Download the whole playlist** first.

- Resolution means "up to": items without it use the next lower one.
- Items that fail (private, deleted, blocked) are listed and the rest continue.
- Cancelling keeps the files already finished.
- Downloading the same playlist again makes a new folder, such as `Name (1)`.
- For a YouTube channel, paste the link to its Videos tab.

Keep yt-dlp updated (`pip install -U "yt-dlp[default]"`, then rebuild), since sites change often.

## Installation

1. Download the latest exe release.
2. Launch MediaToolkit.exe.
3. Enjoy!
   
### Requirements
- Windows
- Python 3.10+
- FFmpeg and FFprobe

### Download FFmpeg and FFprobe

Open Command Prompt and run:

```cmd
cd /d "%USERPROFILE%\Downloads"
```

```cmd
curl -L "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip" -o ffmpeg.zip
```

```cmd
tar -xf ffmpeg.zip
```

Copy `ffmpeg.exe` and `ffprobe.exe` from the extracted `bin` folder into the project's `vendor/ffmpeg/` folder.
### Setup

𝗕𝗲𝗳𝗼𝗿𝗲 𝗦𝗲𝘁𝘂𝗽, 𝗙𝗙𝗺𝗽𝗲𝗴 𝗮𝗻𝗱 𝗙𝗙𝗽𝗿𝗼𝗯𝗲 𝗻𝗲𝗲𝗱 𝘁𝗼 𝗯𝗲 𝗶𝗻 𝘃𝗲𝗻𝗱𝗼𝗿/𝗳𝗳𝗺𝗽𝗲𝗴/

```bash
py -3 -m venv .venv
```
```bash
.venv\Scripts\activate
```
```bash
pip install -r requirements-dev.txt
```
```bash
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

## Screenshots

### Media Downloader — Default Dark

The default interface for downloading audio and video.

<img width="100%" alt="MediaToolkit Dark Downloader" src="https://github.com/user-attachments/assets/ace80437-34cd-42b1-bcb8-f5dc89d644a7" />

---

### Media Converter

Convert audio and video files with customizable formats, resolutions, and bitrates.

<img width="100%" alt="MediaToolkit Converter" src="https://github.com/user-attachments/assets/2f06cd78-4183-4674-9f00-264d367e0f4e" />

---

## Available Themes

MediaToolkit offers multiple visual themes to match your preferences.

###  Midnight

<img width="100%" alt="Midnight Theme" src="https://github.com/user-attachments/assets/513231c9-0466-4c79-a549-f2314a0b419e" />

###  Red

<img width="100%" alt="Red Theme" src="https://github.com/user-attachments/assets/0dd435d7-7a83-4d6e-a488-c24578fcbfa1" />

###  Blue

<img width="100%" alt="Blue Theme" src="https://github.com/user-attachments/assets/b8795763-f24f-4c55-8e69-7c8de8a69f6a" />

###  Light

<img width="100%" alt="Light Theme" src="https://github.com/user-attachments/assets/20953235-b034-4253-95ac-8eb068f40ccc" />

###  Dark

<img width="100%" alt="Dark Theme" src="https://github.com/user-attachments/assets/ace80437-34cd-42b1-bcb8-f5dc89d644a7" />

---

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
