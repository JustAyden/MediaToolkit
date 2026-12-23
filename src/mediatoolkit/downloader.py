"""Download logic: yt-dlp metadata and stream download, then FFmpeg muxing/conversion."""

from __future__ import annotations

import logging
import re
import time
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from .constants import (
    CONCURRENT_FRAGMENTS,
    DOWNLOAD_PROGRESS_SHARE,
    DOWNLOAD_RETRIES,
    MIN_FREE_BYTES,
    PROGRESS_SOURCE_INTERVAL,
    SOCKET_TIMEOUT_SECONDS,
)
from .errors import (
    FfmpegFailedError, JobCancelled, MediaToolkitError, NoMatchingFormatError, SaveFailedError,
)
from .ffmpeg_tools import (
    FfmpegRunner, build_audio_args, build_cover_jpeg_args, build_mp4_args, plan_tagging,
)
from .fileutils import (
    build_output_path, ensure_free_space, format_duration, format_progress_mib,
    format_speed_mib, place_file,
)
from .formats import (
    FormatDict, FormatPlan, OutputSelection, estimate_download_bytes, format_size_estimate,
    get_audio_codec, is_video_format, output_extension, select_formats,
)
from .jobs import CancelToken, ProgressCallback
from .paths import ytdlp_cache_dir
from .tempmgr import TempWorkspace
from .thumbnail import fetch_image_bytes, pick_thumbnail_urls
from .titles import SongNames, song_names
from .validation import validate_url

logger = logging.getLogger(__name__)

YdlFactory = Callable[[Dict[str, Any]], AbstractContextManager]

_FORMAT_KEYS = (
    "format_id", "ext", "vcodec", "acodec", "width", "height", "fps", "tbr", "abr", "vbr",
    "asr", "filesize", "filesize_approx", "protocol", "format_note", "language",
    "language_preference", "dynamic_range",
)


@dataclass(frozen=True)
class MediaInfo:
    """Metadata read from a URL (nothing is downloaded to obtain it)."""

    url: str
    title: str
    duration: Optional[float]
    thumbnail: Optional[str]
    uploader: Optional[str]
    formats: Tuple[FormatDict, ...]
    thumbnails: Tuple[str, ...] = ()   # candidate image URLs, best first
    artist: Optional[str] = None       # for tagging; falls back to the uploader/channel
    track: Optional[str] = None        # clean song title when the site provides one
    album: Optional[str] = None


@dataclass(frozen=True)
class DownloadRequest:
    url: str
    info: MediaInfo
    selection: OutputSelection
    dest_dir: Path
    name_prefix: str = ""              # e.g. "03 - " to keep playlist order


@dataclass(frozen=True)
class PlaylistEntry:
    """One item of a playlist. Its formats are read when its turn comes."""

    url: str
    title: str
    info: Optional[MediaInfo] = None   # set when the site listed the formats up front


@dataclass(frozen=True)
class PlaylistInfo:
    url: str
    title: str
    uploader: Optional[str]
    entries: Tuple[PlaylistEntry, ...]
    thumbnails: Tuple[str, ...] = ()


class _YdlLogger:
    """Routes yt-dlp's messages to our log file instead of the console."""

    def debug(self, msg: str) -> None:
        pass

    def info(self, msg: str) -> None:
        pass

    def warning(self, msg: str) -> None:
        logger.warning("yt-dlp: %s", msg)

    def error(self, msg: str) -> None:
        logger.error("yt-dlp: %s", msg)


def default_ydl_factory(opts: Dict[str, Any]) -> AbstractContextManager:
    from yt_dlp import YoutubeDL  # imported lazily so tests can run without it

    return YoutubeDL(opts)


def base_ydl_options() -> Dict[str, Any]:
    """yt-dlp options shared by every call (set programmatically, no command line)."""
    return {
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "noplaylist": True,
        "ignoreerrors": False,
        "socket_timeout": SOCKET_TIMEOUT_SECONDS,
        "retries": DOWNLOAD_RETRIES,
        "fragment_retries": DOWNLOAD_RETRIES,
        "extractor_retries": 3,
        "hls_prefer_native": True,
        "concurrent_fragment_downloads": CONCURRENT_FRAGMENTS,
        "color": "never",
        "cachedir": str(ytdlp_cache_dir()),
        "logger": _YdlLogger(),
    }


def _formats_from_info(info: Dict[str, Any]) -> Tuple[FormatDict, ...]:
    formats = info.get("formats") or []
    if not formats and info.get("url"):  # a direct media link without a format list
        formats = [{**{k: info.get(k) for k in _FORMAT_KEYS}, "format_id": "best"}]
    return tuple({k: f.get(k) for k in _FORMAT_KEYS if k in f} for f in formats)


def fetch_info(url: str, *, whole_playlist: bool = False,
               ydl_factory: YdlFactory = default_ydl_factory) -> Union[MediaInfo, PlaylistInfo]:
    """Read metadata without downloading anything.

    A playlist link gives a PlaylistInfo. A link to one video inside a playlist
    (``watch?v=...&list=...``) gives only that video unless ``whole_playlist`` is set.
    """
    url = validate_url(url)
    opts = base_ydl_options()
    opts["skip_download"] = True
    opts["noplaylist"] = not whole_playlist
    opts["extract_flat"] = "in_playlist"   # list playlist items quickly, without opening each one
    with ydl_factory(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    if info and info.get("_type") in ("playlist", "multi_video"):
        entries = [e for e in (info.get("entries") or []) if e]
        if len(entries) == 1 and entries[0].get("formats"):   # a page wrapping a single video
            return _media_info(url, entries[0])
        return _playlist_info(url, info, entries)
    if not info:
        raise NoMatchingFormatError("No media was found at that URL.")
    return _media_info(url, info)


def _playlist_info(url: str, info: Dict[str, Any], raw: Sequence[Dict[str, Any]]) -> PlaylistInfo:
    entries: List[PlaylistEntry] = []
    for n, item in enumerate(raw, start=1):
        title = str(item.get("title") or f"Item {n}")
        link = str(item.get("webpage_url") or item.get("url") or "")
        ready: Optional[MediaInfo] = None
        if item.get("formats"):
            ready = _media_info(link or url, item)
        if link or ready:
            entries.append(PlaylistEntry(link or url, title, ready))
    if not entries:
        raise NoMatchingFormatError("That playlist has no items that can be downloaded.")
    thumbs = pick_thumbnail_urls(info) or pick_thumbnail_urls(raw[0])
    return PlaylistInfo(
        url=url,
        title=str(info.get("title") or "Playlist"),
        uploader=info.get("uploader") or info.get("channel"),
        entries=tuple(entries),
        thumbnails=tuple(thumbs),
    )


def _media_info(url: str, info: Dict[str, Any]) -> MediaInfo:
    formats = _formats_from_info(info)
    if not formats:
        raise NoMatchingFormatError("No downloadable formats were found at that URL.")
    artists = info.get("artists")
    artist = info.get("artist") or (artists[0] if isinstance(artists, list) and artists else None) \
        or info.get("creator") or info.get("uploader") or info.get("channel")
    if isinstance(artist, str):
        artist = re.sub(r"\s*-\s*Topic$", "", artist).strip() or None  # YouTube auto-generated channels
    return MediaInfo(
        url=url,
        title=str(info.get("title") or "download"),
        duration=info.get("duration"),
        thumbnail=info.get("thumbnail"),
        uploader=info.get("uploader") or info.get("channel"),
        formats=formats,
        thumbnails=tuple(pick_thumbnail_urls(info)),
        artist=artist if isinstance(artist, str) else None,
        track=info.get("track"),
        album=info.get("album"),
    )


def song_names_for(info: MediaInfo) -> SongNames:
    """The song title (and artist) with ``Artist - `` and ``(Official Audio)`` noise removed."""
    return song_names(info.title, info.track, info.artist)


def tags_from_info(info: MediaInfo) -> Dict[str, str]:
    """Tags to embed: the song title (not the whole video title), artist and album."""
    names = song_names_for(info)
    tags = {"title": names.title}
    if names.artist:
        tags["artist"] = names.artist
    if info.album:
        tags["album"] = info.album
    return tags


def _prepare_cover(info: MediaInfo, workspace: Path, ffmpeg: Path, token: CancelToken,
                   runner_factory: Callable[[CancelToken], Any]) -> Optional[Path]:
    """Download the best thumbnail and convert it to a JPEG for embedding (None if impossible)."""
    for n, url in enumerate(info.thumbnails):
        token.raise_if_cancelled()
        raw, jpg = workspace / f"cover_raw{n}", workspace / f"cover{n}.jpg"
        try:
            raw.write_bytes(fetch_image_bytes(url))
            runner_factory(token).run(build_cover_jpeg_args(ffmpeg, raw, jpg), None, lambda _f: None)
        except JobCancelled:
            raise
        except Exception as exc:
            logger.info("Cover candidate %s not usable: %s", url, exc)
            continue
        if jpg.is_file() and jpg.stat().st_size > 0:
            return jpg
    return None


class _DownloadProgress:
    """Combines yt-dlp's per-stream progress into one overall readout.

    The message looks like ``Downloading video (1/2) • 123.4 / 456.7 MiB • 3.21 MiB/s • ETA 0:42``.
    """

    def __init__(self, formats: Sequence[FormatDict], duration: Optional[float],
                 on_progress: ProgressCallback, min_interval: float = PROGRESS_SOURCE_INTERVAL) -> None:
        self._on_progress = on_progress
        self._min_interval = min_interval
        self._last_emit = float("-inf")
        self._count = len(formats)
        self._labels = ["video" if is_video_format(f) else "audio" for f in formats]
        self._expected = [float(format_size_estimate(f, duration)) for f in formats]
        self._finished = [0.0] * self._count
        self._last_percent = 0.0

    def update(self, index: int, d: Mapping[str, Any]) -> None:
        status = d.get("status")
        downloaded = float(d.get("downloaded_bytes") or 0)
        total = d.get("total_bytes") or d.get("total_bytes_estimate")
        if total:
            self._expected[index] = float(total)
        if status == "finished":
            size = downloaded or float(total or 0)
            if size:
                self._finished[index] = size
                self._expected[index] = size
            return
        if status != "downloading":
            return
        now = time.monotonic()
        if now - self._last_emit < self._min_interval:
            return  # yt-dlp can call this thousands of times a second; nobody can read that
        self._last_emit = now
        done_all = sum(self._finished[:index]) + downloaded
        if all(e > 0 for e in self._expected):
            total_all = sum(self._expected)
            fraction = done_all / total_all
            shown_done, shown_total = done_all, total_all
        else:  # some stream sizes are still unknown: show the current stream only
            stream_fraction = downloaded / float(total) if total else 0.0
            if not total and d.get("fragment_index") and d.get("fragment_count"):
                stream_fraction = d["fragment_index"] / d["fragment_count"]
            fraction = (index + min(max(stream_fraction, 0.0), 1.0)) / self._count
            shown_done, shown_total = downloaded, (float(total) if total else None)
        percent = min(max(fraction, 0.0), 1.0) * DOWNLOAD_PROGRESS_SHARE
        self._last_percent = max(self._last_percent, percent)
        stage = f"Downloading {self._labels[index]}"
        if self._count > 1:
            stage += f" ({index + 1}/{self._count})"
        parts = [stage, format_progress_mib(shown_done, shown_total)]
        if d.get("speed"):
            parts.append(format_speed_mib(float(d["speed"])))
        if d.get("eta") is not None:
            parts.append(f"ETA {format_duration(d['eta'])}")
        self._on_progress(self._last_percent, "  \u2022  ".join(parts))


def _download_format(*, url: str, fmt: FormatDict, index: int, tracker: _DownloadProgress,
                     workspace: Path, token: CancelToken, ydl_factory: YdlFactory,
                     ffmpeg: Optional[Path]) -> Path:
    """Download one format into the workspace and return the file."""
    finished: List[str] = []

    def hook(d: Dict[str, Any]) -> None:
        token.raise_if_cancelled()
        if d.get("status") == "finished" and d.get("filename"):
            finished.append(str(d["filename"]))
        tracker.update(index, d)

    opts = base_ydl_options()
    opts.update({
        "format": str(fmt["format_id"]),
        "paths": {"home": str(workspace), "temp": str(workspace)},
        "outtmpl": f"dl{index}.%(ext)s",
        "progress_hooks": [hook],
        "postprocessors": [],
        "fixup": "never",
        "overwrites": True,
        "updatetime": False,
        "windowsfilenames": True,
    })
    if ffmpeg is not None:
        opts["ffmpeg_location"] = str(ffmpeg)
    try:
        with ydl_factory(opts) as ydl:
            ydl.download([url])
    except JobCancelled:
        raise
    except Exception:
        token.raise_if_cancelled()
        raise
    token.raise_if_cancelled()
    files = [Path(p) for p in finished if Path(p).is_file()]
    if not files:
        files = sorted(
            p for p in workspace.glob(f"dl{index}.*")
            if p.is_file() and p.suffix.lower() not in {".part", ".ytdl", ".temp"}
        )
    if not files:
        raise MediaToolkitError("The download finished but no media file was produced.")
    return files[-1]


def run_download(request: DownloadRequest, token: CancelToken, on_progress: ProgressCallback, *,
                 ffmpeg: Path, ydl_factory: YdlFactory = default_ydl_factory,
                 workspace_factory: Callable[[], TempWorkspace] = TempWorkspace,
                 runner_factory: Callable[[CancelToken], Any] = FfmpegRunner,
                 on_note: Optional[Callable[[str], None]] = None) -> Path:
    """Download, convert in a temp folder, save to the destination and clean up.

    Returns the final path. The temp folder is removed on success, error and cancel;
    it is kept (and its path reported) only if the final save fails.
    """
    note = on_note or (lambda _text: None)
    workspace = workspace_factory()
    try:
        token.raise_if_cancelled()
        selection = request.selection
        plan: FormatPlan = select_formats(request.info.formats, selection)
        embed = selection.mode == "audio" and selection.embed_metadata
        cover_jpg: Optional[Path] = None
        if embed:
            audio_codec = get_audio_codec(selection.codec_key or "")
            if audio_codec.supports_cover:
                on_progress(0.0, "Fetching cover art...")
                cover_jpg = _prepare_cover(request.info, workspace.path, ffmpeg, token, runner_factory)
                if cover_jpg is None:
                    note("The cover art could not be downloaded; title and artist were still embedded.")
            else:
                note(f"{audio_codec.label} cannot hold cover art; title and artist were embedded.")
        estimate = estimate_download_bytes(plan, request.info.duration)
        ensure_free_space(workspace.path, int(estimate * 2.2), minimum=MIN_FREE_BYTES)
        ensure_free_space(request.dest_dir, int(estimate * 1.3), minimum=MIN_FREE_BYTES)

        tracker = _DownloadProgress(plan.formats, request.info.duration, on_progress)
        files = [
            _download_format(url=request.url, fmt=fmt, index=i, tracker=tracker,
                             workspace=workspace.path, token=token,
                             ydl_factory=ydl_factory, ffmpeg=ffmpeg)
            for i, fmt in enumerate(plan.formats)
        ]

        ext = output_extension(selection)
        out_tmp = workspace.path / f"output{ext}"
        if selection.mode == "video":
            assert plan.video is not None
            audio_fmt = plan.audio if plan.audio is not None else plan.video
            cmd = build_mp4_args(
                ffmpeg, files[0], out_tmp,
                audio_in=files[1] if plan.audio is not None else None,
                video_codec=plan.video.get("vcodec"), audio_codec=audio_fmt.get("acodec"),
            )
        else:
            codec = get_audio_codec(selection.codec_key or "")

            def audio_cmd(cover: Optional[Path]) -> List[str]:
                tagging = (plan_tagging(codec, tags_from_info(request.info), cover, workspace.path)
                           if embed else None)
                return build_audio_args(ffmpeg, files[0], out_tmp, codec, selection.bitrate_kbps,
                                        tagging=tagging)

            cmd = audio_cmd(cover_jpg)

        share = DOWNLOAD_PROGRESS_SHARE
        on_progress(share, "Converting...")

        def convert(command: List[str]) -> None:
            runner_factory(token).run(
                command, request.info.duration,
                lambda frac: on_progress(share + (98.0 - share) * frac,
                                         f"Converting...  {int(frac * 100)}%"),
            )

        try:
            convert(cmd)
        except FfmpegFailedError:
            if selection.mode != "audio" or cover_jpg is None:
                raise
            logger.warning("Embedding cover art failed; retrying with title and artist only")
            note("The cover art could not be embedded; title and artist were still embedded.")
            convert(audio_cmd(None))
        token.raise_if_cancelled()
        on_progress(99.0, "Saving...")
        # Audio files are named after the song ("K Like A Russian.mp3"); videos keep the full title.
        stem = song_names_for(request.info).title if selection.mode == "audio" else request.info.title
        target = build_output_path(request.dest_dir, request.name_prefix + stem, ext)
        final = place_file(out_tmp, target, move=True)
        on_progress(100.0, "Done")
        return final
    except SaveFailedError:
        workspace.keep()
        raise
    finally:
        workspace.cleanup()
