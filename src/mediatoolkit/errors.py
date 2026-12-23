"""Exception types and human-readable error descriptions."""

from __future__ import annotations

import errno
import socket
import urllib.error
from pathlib import Path


class MediaToolkitError(Exception):
    """Base class for errors that carry a message safe to show to the user."""

    def __init__(self, user_message: str, *, detail: str = "") -> None:
        super().__init__(user_message)
        self.user_message = user_message
        self.detail = detail


class JobCancelled(MediaToolkitError):
    """Raised inside a worker when the user cancels the job."""

    def __init__(self) -> None:
        super().__init__("The job was cancelled.")


class InvalidUrlError(MediaToolkitError, ValueError):
    """The text entered is not a usable http/https URL."""


class FfmpegMissingError(MediaToolkitError):
    """FFmpeg or ffprobe could not be found or started."""

    def __init__(self, name: str = "FFmpeg") -> None:
        super().__init__(f"{name} was not found. Reinstall the app or put {name} on your PATH.")


class FfmpegFailedError(MediaToolkitError):
    """FFmpeg exited with an error."""

    def __init__(self, returncode: int, stderr_tail: str = "") -> None:
        super().__init__(
            f"FFmpeg could not process this media (exit code {returncode}). "
            "The file may be damaged or use an unsupported format.",
            detail=stderr_tail,
        )
        self.returncode = returncode


class InsufficientDiskSpaceError(MediaToolkitError):
    """Not enough free space for the requested job."""


class NoMatchingFormatError(MediaToolkitError):
    """The source has no format matching the request."""


class UnsupportedMediaError(MediaToolkitError):
    """ffprobe could not read the file as media."""


class SaveFailedError(MediaToolkitError):
    """The finished file could not be copied to its destination; the temp copy is kept."""

    def __init__(self, temp_path: Path, cause: BaseException) -> None:
        super().__init__(
            f"Could not save the file: {describe_exception(cause)}\n\n"
            f"Your finished file was kept at:\n{temp_path}",
            detail=repr(cause),
        )
        self.temp_path = temp_path
        self.cause = cause


_NETWORK_MSG = (
    "A network problem interrupted the request. Check your internet connection and try again."
)
_DISK_FULL_MSG = "The disk is full. Free up some space or choose another drive."
_PERMISSION_MSG = (
    "Permission denied. Choose a different folder, or make sure the file is not open in another program."
)

_YTDLP_CLASS_NAMES = {
    "DownloadError", "ExtractorError", "GeoRestrictedError", "UnsupportedError",
    "YoutubeDLError", "PostProcessingError", "ContentTooShortError",
}

# (needles, message) - first match wins, so order matters.
_YTDLP_PATTERNS: list[tuple[tuple[str, ...], str]] = [
    (("unsupported url",), "This website or link is not supported."),
    (("not available in your country", "geo-restricted", "geo restricted", "geoblock",
      "blocked it in your country", "georestricted"),
     "This content is not available in your region (geo-blocked)."),
    (("age-restricted", "age restricted", "confirm your age"),
     "This content is age-restricted and cannot be downloaded without signing in."),
    (("private video", "this video is private"), "This video is private."),
    (("members-only", "join this channel", "members only"),
     "This content is for channel members only."),
    (("sign in to confirm", "not a bot", "login required", "requires login", "sign in"),
     "The site asks for a sign-in or a bot check, so this item cannot be downloaded."),
    (("video unavailable", "this video is unavailable", "has been removed", "no longer available",
      "does not exist", "been terminated", "copyright"),
     "This video is unavailable (removed, deleted or blocked)."),
    (("requested format is not available", "no video formats found", "no formats"),
     "No matching format is available for this item."),
    (("http error 429", "too many requests"),
     "The site is rate-limiting requests. Wait a few minutes and try again."),
    (("http error 404",), "The page was not found (HTTP 404). Check the URL."),
    (("http error 403", "forbidden"), "The site refused the request (HTTP 403)."),
    (("timed out", "timeout", "getaddrinfo failed", "name or service not known",
      "network is unreachable", "connection refused", "connection reset", "urlopen error",
      "remote end closed", "unable to download", "ssl"),
     _NETWORK_MSG),
]


def _is_ytdlp_error(exc: BaseException) -> bool:
    return any(cls.__name__ in _YTDLP_CLASS_NAMES for cls in type(exc).__mro__)


def describe_exception(exc: BaseException) -> str:
    """Return a short human-readable explanation for ``exc``."""
    if isinstance(exc, MediaToolkitError):
        return exc.user_message
    if _is_ytdlp_error(exc):
        text = str(exc).lower()
        for needles, message in _YTDLP_PATTERNS:
            if any(n in text for n in needles):
                return message
        return "The download failed. The site may have changed - try updating yt-dlp."
    if isinstance(exc, PermissionError):
        return _PERMISSION_MSG
    if isinstance(exc, FileNotFoundError):
        return "A required file or folder could not be found."
    if isinstance(exc, (TimeoutError, ConnectionError, socket.gaierror, urllib.error.URLError)):
        return _NETWORK_MSG
    if isinstance(exc, OSError):
        if exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) == 112:
            return _DISK_FULL_MSG
        if exc.errno in (errno.EACCES, errno.EPERM):
            return _PERMISSION_MSG
        if exc.errno == errno.ENAMETOOLONG:
            return "The file path is too long. Choose a shorter folder path."
        return f"A file system error occurred: {exc.strerror or exc}"
    return f"Something went wrong: {exc}. Details were written to the log file."
