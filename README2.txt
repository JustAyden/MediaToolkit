# Media Toolkit

A Windows desktop app (Python, PySide6) that downloads audio/video from YouTube, SoundCloud and the
other sites supported by [yt-dlp](https://github.com/yt-dlp/yt-dlp), and converts local media files,
using a bundled FFmpeg. It ships as a single `MediaToolkit.exe`.

> **Please respect the terms of service of the sites you download from and the copyright of the
> content.** Only download material you have the right to save.

## Project layout

```
MediaToolkit/
  run.py                    launcher / PyInstaller entry script
  requirements.txt          runtime dependencies
  requirements-dev.txt      + pytest and PyInstaller
  build.bat                 test + icon + PyInstaller build
  make_icon.py              generates assets/icon.ico
  version_info.txt          Windows version resource (1.0.0)
  pytest.ini
  assets/icon.ico
  vendor/ffmpeg/            put ffmpeg.exe and ffprobe.exe here
  src/mediatoolkit/
    constants.py            offered resolutions/bitrates, limits (edit the lists here)
    errors.py               exceptions + human-readable messages
    validation.py           URL validation
    fileutils.py            filename sanitizing, free space, safe save (no silent overwrite)
    tempmgr.py              temp folders, exit cleanup, stale-folder cleanup
    formats.py              output options and yt-dlp format selection
    ffmpeg_tools.py         locating/probing/running FFmpeg (argument lists only)
    downloader.py           yt-dlp metadata + download + mux
    converter.py            converter options and conversion
    jobs.py                 CancelToken (kills FFmpeg children)
    paths.py, logging_setup.py, app.py
    thumbnail.py            thumbnail choice + safe image download
    titles.py               song-title cleanup ("Artist - Song (Official Audio)" -> "Song")
    gui/                    PySide6 UI (themes, workers, widgets, imaging, the two tabs, main window)
  tests/                    pytest suite (yt-dlp and FFmpeg are mocked)
```

## Setup (development)

1. Install Python 3.10+ for Windows (3.11/3.12 recommended).
2. From this folder:
   ```
   py -3 -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements-dev.txt
   ```
3. Put `ffmpeg.exe` and `ffprobe.exe` into `vendor\ffmpeg\` (or have them on your `PATH`).
   Bundled copies are used first, then `PATH`.
4. Run the app: `python run.py`
5. Run the tests: `python -m pytest`

## Building the .exe

Put `ffmpeg.exe` and `ffprobe.exe` in `vendor\ffmpeg\`, then run `build.bat`. It creates a virtual
environment, installs dependencies, runs the tests, generates the icon and runs PyInstaller with
`--onefile --windowed`. The result is `dist\MediaToolkit.exe`. FFmpeg is added with `--add-binary` and
found at runtime through `sys._MEIPASS`.

The `.exe` unpacks itself on each start, so the first launch can take a few seconds.

## Using the app

**Downloader tab**

1. Paste a URL and click **Fetch info** (an inline message appears for anything that is not an
   http/https URL). Only metadata is read; nothing is downloaded yet.
2. Choose **Video (MP4)** and a resolution (only resolutions that exist for that URL are enabled), or
   **Audio** with MP3 / Opus / FLAC / M4A (AAC) / WAV. Lossy codecs offer 320, 256, 192, 128, 96 or
   64 kbps; the bitrate control is hidden for FLAC and WAV.
3. Pick the **Save to** folder (defaults to Downloads) and click **Download**. Speed and ETA are shown;
   **Cancel** stops the job, kills FFmpeg and removes the temp files.
   Progress reads like `Downloading video (1/2) • 44.4 / 123.4 MiB • 8.40 MiB/s • ETA 0:09`
   (done / total in MiB across the video and audio streams, speed, time left). Resolutions and
   bitrates show a rough size estimate, e.g. `1080p (~123 MiB)` and `192 kbps (~4.9 MiB)`.
   **Embed title, artist and cover art** (audio only, off by default): when ticked, the file gets its
   title, artist and album tags plus the video's thumbnail as cover art. Tags come from the site's own
   metadata (the clean track name and artist when the site provides them, otherwise the video title and
   the uploader/channel). MP3, M4A (AAC), FLAC and Opus can hold cover art; WAV can only hold title
   and artist, and the app says so. The cover is cropped to a
   centred 1:1 square (like real album art) from the 16:9 thumbnail and capped at 1000 px. If the cover can't be downloaded or embedded, you still get the
   tags and a note explains what was skipped. Cover art is a normal extra request to the site's image
   server, just like the thumbnail preview.
   **File and title names:** audio files are named after the song only, e.g. `K Like A Russian.mp3`
   (and the title tag matches). The leading `Artist - ` and upload labels such as `(Official Audio)`,
   `[Official Music Video]` or `- Lyric Video` are removed; parts of the real title like `(feat. X)`,
   `(Remix)` or `(Live)` are kept. Video downloads keep the full title.
4. When finished, the saved path is shown with an **Open folder** button. An existing file with the same
   name is never overwritten; the new file gets ` (1)`, ` (2)`, ...

**Converter tab**

1. Drop a file on the drop zone, or click it to open the file dialog. The name, size and detected
   format are shown (read with ffprobe).
2. Choose MP4 (only resolutions at or below the source's) or an audio codec/bitrate (bitrates are not
   offered far above the source's own).
   **Audio files can become videos too.** Choose *Video (MP4)* for an MP3/M4A/FLAC/etc. file: if it has
   embedded artwork, the video shows that artwork centred on a black background; if not, the video is a
   plain black screen. Frame sizes are 1080p / 720p / 480p / 360p, and with artwork the frame is never
   much taller than the artwork itself (no upscaling). The audio is kept (copied when it is already
   AAC/MP3, otherwise re-encoded to AAC), and the file's title/artist tags carry over.
3. Click **Convert**. When it finishes a **Save as** dialog asks where to put the result. Declining
   discards the converted file. Your original file is never modified or deleted.

Only one job runs at a time across both tabs.

## Look and feel

Pick a **Theme** in the top-right corner: **Dark**, **Light**, **Blue**, **Red** or **Midnight** (a purple-to-black
gradient with a starry sky and crescent moon). The choice is remembered; until you pick one, the app matches the Windows light/dark setting.
Theme colours live in `src/mediatoolkit/gui/theme.py`. Settings scroll if the window is small, while the
action buttons, progress bar and status stay pinned at the bottom. The last "Save to" folder is remembered.

## Performance

- Progress from yt-dlp (which can report thousands of times a second) reaches the window at most 10 times a
  second, so the interface stays responsive during fast downloads.
- DASH/HLS downloads fetch 4 fragments in parallel.
- A finished file is *moved* into place when it is on the same drive as your temp folder (instant, even for
  multi-GB videos) and copied otherwise.
- FFmpeg encodes at below-normal priority so the rest of the PC stays smooth.
- Thumbnails are decoded and scaled off the interface thread; yt-dlp is loaded in the background after the
  window appears so the first *Fetch info* is quicker.
- Tuning values are in `src/mediatoolkit/constants.py`.

## How it works / good to know

- yt-dlp only downloads the chosen raw streams into a temp folder (its own post-processing is off).
  Muxing and conversion are done by this app's own FFmpeg process so Cancel can always kill it.
- MP4 output stream-copies H.264 video and AAC/MP3 audio. Other codecs (VP9, AV1, HEVC, Opus) are
  re-encoded to H.264 + AAC for compatibility, which can be slow for 4K/8K.
- Temp folders live in `%TEMP%\MediaToolkit\mediatoolkit_*`, are deleted on success, error, cancel and
  exit, and leftovers from crashed sessions are removed at startup. If the *final save* fails, the
  finished file is kept and its path is shown (it is cleaned up after 7 days).
- Logs (including full tracebacks) are written to `%LOCALAPPDATA%\MediaToolkit\logs\mediatoolkit.log`.
- **Thumbnails:** after *Fetch info* the app shows the video's or song's cover image (YouTube, SoundCloud
  and any other site that provides one). This is one extra plain request (no cookies, HTTP/HTTPS only,
  5 MiB limit, 15 s timeout) to the image server named in the site's own metadata, e.g. `i.ytimg.com`
  or `sndcdn.com`. Untick **Show thumbnail** to turn it off; the choice is remembered. A missing or
  broken image never blocks anything. No data is collected or sent anywhere else.
- Edit the offered resolutions and bitrates in `src/mediatoolkit/constants.py`.

## Keeping yt-dlp updated

Sites change often, and downloads break when yt-dlp is out of date. Update regularly and rebuild:

```
pip install -U yt-dlp
```

Some recent YouTube videos may additionally need an external JavaScript runtime (for example Deno)
available to yt-dlp; see the yt-dlp documentation if downloads fail with signature/challenge errors.
