"""Application-wide constants.

The offered resolutions and bitrates live here so they are easy to edit in one place.
"""

from __future__ import annotations

APP_NAME = "MediaToolkit"
APP_DISPLAY_NAME = "Media Toolkit"

# --- Temp folders -----------------------------------------------------------
TEMP_PREFIX = "mediatoolkit_"          # every temp folder the app creates starts with this
TEMP_ROOT_DIRNAME = "MediaToolkit"     # created inside the system temp directory
PID_FILENAME = ".owner-pid"            # records which process owns a temp folder
KEEP_MARKER = ".keep"                  # set when a save failed and the file is preserved
KEPT_TEMP_MAX_AGE_DAYS = 7

# --- Output naming ----------------------------------------------------------
MAX_FILENAME_LENGTH = 200
MAX_WINDOWS_PATH = 259

# --- Offered choices (edit here) -------------------------------------------
VIDEO_HEIGHTS: tuple[int, ...] = (4320, 2160, 1440, 1080, 720, 480, 360)
VIDEO_HEIGHT_LABELS: dict[int, str] = {
    4320: "4320p (8K)",
    2160: "2160p (4K)",
    1440: "1440p",
    1080: "1080p",
    720: "720p",
    480: "480p",
    360: "360p",
}
AUDIO_BITRATES_KBPS: tuple[int, ...] = (320, 256, 192, 128, 96, 64)
DEFAULT_AUDIO_BITRATE_KBPS = 192

# A format counts as "N p" when its nominal height is at least N * this factor.
VIDEO_BUCKET_TOLERANCE = 0.95
# Scaling is only applied when the source is taller than target * this factor.
SCALE_TOLERANCE = 1.05

# --- Network ----------------------------------------------------------------
SOCKET_TIMEOUT_SECONDS = 30
DOWNLOAD_RETRIES = 5

# --- Performance ------------------------------------------------------------------
PROGRESS_SOURCE_INTERVAL = 0.05     # yt-dlp callbacks are formatted at most 20x per second ...
PROGRESS_UI_INTERVAL = 0.10         # ... and reach the window at most 10x per second
CONCURRENT_FRAGMENTS = 4            # parallel fragment downloads for DASH/HLS streams
THUMBNAIL_TIMEOUT_SECONDS_FAST = 8

# --- FFmpeg encoding --------------------------------------------------------
MP4_AUDIO_BITRATE_KBPS = 192
X264_CRF = 20
X264_PRESET = "veryfast"

# --- Audio to video (Converter) ------------------------------------------------
AUDIO_VIDEO_FPS = 5                        # still image: a low frame rate keeps files tiny
AUDIO_VIDEO_HEIGHTS: tuple[int, ...] = (1080, 720, 480, 360)

# --- Metadata embedding ----------------------------------------------------------
COVER_MAX_SIDE = 1000                      # embedded cover art is scaled down to this
MAX_TAG_LENGTH = 300

# --- Disk space -------------------------------------------------------------
MIN_FREE_BYTES = 200 * 1024 * 1024
SAVE_MARGIN_BYTES = 10 * 1024 * 1024

# --- Progress ---------------------------------------------------------------
DOWNLOAD_PROGRESS_SHARE = 85.0   # % of the bar used by the download phase

MEDIA_EXTENSIONS = (
    "mp4 mkv webm mov avi flv wmv m4v ts mpg mpeg 3gp ogv "
    "mp3 m4a aac wav flac ogg opus wma aiff mka"
).split()
MEDIA_FILE_FILTER = (
    "Media files (" + " ".join(f"*.{e}" for e in MEDIA_EXTENSIONS) + ");;All files (*.*)"
)
