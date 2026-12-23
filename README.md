# MediaToolkit
For most users, simply download the exe available.
YouTube &amp; Media Downloader/Converter (Windows)
Media Toolkit
A Windows desktop app (Python, PySide6) that downloads audio/video from YouTube, SoundCloud and the
other sites supported by yt-dlp, and converts local media files,
using a bundled FFmpeg. It ships as a single `MediaToolkit.exe`.
> \\\\\\\*\\\\\\\*Please respect the terms of service of the sites you download from and the copyright of the
> content.\\\\\\\*\\\\\\\* Only download material you have the right to save.
Project layout
```
MediaToolkit/
  run.py                    launcher / PyInstaller entry script
  requirements.txt          runtime dependencies
  requirements-dev.txt      + pytest and PyInstaller
  build.bat                 test + icon + PyInstaller build
  make\\\\\\\_icon.py              generates assets/icon.ico
  version\\\\\\\_info.txt          Windows version resource (1.0.0)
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
    ffmpeg\\\\\\\_tools.py         locating/probing/running FFmpeg (argument lists only)
    downloader.py           yt-dlp metadata + download + mux
    converter.py            converter options and conversion
    jobs.py                 CancelToken (kills FFmpeg children)
    paths.py, logging\\\\\\\_setup.py, app.py
    gui/                    PySide6 UI (workers, widgets, the two tabs, main window)
  tests/                    pytest suite (yt-dlp and FFmpeg are mocked)
```
Setup (development)
Install Python 3.10+ for Windows (3.11/3.12 recommended).
From this folder:
```
   py -3 -m venv .venv
   .venv\\\\\\\\Scripts\\\\\\\\activate
   pip install -r requirements-dev.txt
   ```
Put `ffmpeg.exe` and `ffprobe.exe` into `vendor\\\\\\\\ffmpeg\\\\\\\\` (or have them on your `PATH`).
Bundled copies are used first, then `PATH`.
Run the app: `python run.py`
Run the tests: `python -m pytest`
Building the .exe
Put `ffmpeg.exe` and `ffprobe.exe` in `vendor\\\\\\\\ffmpeg\\\\\\\\`, then run `build.bat`. It creates a virtual
environment, installs dependencies, runs the tests, generates the icon and runs PyInstaller with
`--onefile --windowed`. The result is `dist\\\\\\\\MediaToolkit.exe`. FFmpeg is added with `--add-binary` and
found at runtime through `sys.\\\\\\\_MEIPASS`.
The `.exe` unpacks itself on each start, so the first launch can take a few seconds.
Using the app
Downloader tab
Paste a URL and click Fetch info (an inline message appears for anything that is not an
http/https URL). Only metadata is read; nothing is downloaded yet.
Choose Video (MP4) and a resolution (only resolutions that exist for that URL are enabled), or
Audio with MP3 / Opus / FLAC / M4A (AAC) / WAV. Lossy codecs offer 320, 256, 192, 128, 96 or
64 kbps; the bitrate control is hidden for FLAC and WAV.
Pick the Save to folder (defaults to Downloads) and click Download. Speed and ETA are shown;
Cancel stops the job, kills FFmpeg and removes the temp files.
When finished, the saved path is shown with an Open folder button. An existing file with the same
name is never overwritten; the new file gets ` (1)`, ` (2)`, ...
Converter tab
Drop a file on the drop zone, or click it to open the file dialog. The name, size and detected
format are shown (read with ffprobe).
Choose MP4 (only resolutions at or below the source's) or an audio codec/bitrate (bitrates are not
offered far above the source's own).
Click Convert. When it finishes a Save as dialog asks where to put the result. Declining
discards the converted file. Your original file is never modified or deleted.
Only one job runs at a time across both tabs.
How it works / good to know
yt-dlp only downloads the chosen raw streams into a temp folder (its own post-processing is off).
Muxing and conversion are done by this app's own FFmpeg process so Cancel can always kill it.
MP4 output stream-copies H.264 video and AAC/MP3 audio. Other codecs (VP9, AV1, HEVC, Opus) are
re-encoded to H.264 + AAC for compatibility, which can be slow for 4K/8K.
Temp folders live in `%TEMP%\\\\\\\\MediaToolkit\\\\\\\\mediatoolkit\\\\\\\_\\\\\\\*`, are deleted on success, error, cancel and
exit, and leftovers from crashed sessions are removed at startup. If the final save fails, the
finished file is kept and its path is shown (it is cleaned up after 7 days).
Logs (including full tracebacks) are written to `%LOCALAPPDATA%\\\\\\\\MediaToolkit\\\\\\\\logs\\\\\\\\mediatoolkit.log`.
Thumbnails are not downloaded; the thumbnail URL is read but the image is never requested, so the
app only contacts the URL you give it. No data is collected or sent anywhere else.
Edit the offered resolutions and bitrates in `src/mediatoolkit/constants.py`.
Keeping yt-dlp updated
Sites change often, and downloads break when yt-dlp is out of date. Update regularly and rebuild:
```
pip install -U yt-dlp
```
Some recent YouTube videos may additionally need an external JavaScript runtime (for example Deno)
available to yt-dlp; see the yt-dlp documentation if downloads fail with signature/challenge errors.

Co-authored-by: Claude <noreply@anthropic.com>
