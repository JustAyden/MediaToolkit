"""FFmpeg/ffprobe helpers: locating binaries, probing, argument building and running.

Every external process is started with an argument list - never through a shell.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import shutil
import struct
import subprocess
import threading
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Deque, List, Mapping, Optional, Sequence, Tuple

from .constants import (
    AUDIO_VIDEO_FPS, COVER_MAX_SIDE, MAX_TAG_LENGTH, MP4_AUDIO_BITRATE_KBPS, X264_CRF, X264_PRESET,
)
from .errors import FfmpegFailedError, FfmpegMissingError, UnsupportedMediaError
from .formats import AudioCodec, is_h264, is_mp4_audio_copyable
from .jobs import CancelToken
from .paths import resource_base

logger = logging.getLogger(__name__)
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
# Encoding runs below normal priority so the window and the rest of the PC stay smooth.
_ENCODE_FLAGS = _NO_WINDOW | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


# --- locating ----------------------------------------------------------------

@dataclass(frozen=True)
class FfmpegPaths:
    ffmpeg: Optional[Path]
    ffprobe: Optional[Path]

    @property
    def can_download(self) -> bool:
        return self.ffmpeg is not None

    @property
    def can_convert(self) -> bool:
        return self.ffmpeg is not None and self.ffprobe is not None


def find_binary(name: str) -> Optional[Path]:
    """Find ``name`` in the bundle (or vendor folder when running from source), then on PATH."""
    exe = f"{name}.exe" if os.name == "nt" else name
    base = resource_base()
    for folder in (base, base / "ffmpeg", base / "vendor" / "ffmpeg", base / "bin"):
        candidate = folder / exe
        if candidate.is_file():
            return candidate
    found = shutil.which(name)
    return Path(found) if found else None


def locate_ffmpeg() -> FfmpegPaths:
    return FfmpegPaths(find_binary("ffmpeg"), find_binary("ffprobe"))


# --- probing -----------------------------------------------------------------

@dataclass(frozen=True)
class MediaProbe:
    path: Path
    container: str
    duration: Optional[float]
    size_bytes: int
    has_video: bool
    width: Optional[int]
    height: Optional[int]
    video_codec: Optional[str]
    has_audio: bool
    audio_codec: Optional[str]
    audio_bitrate_kbps: Optional[float]
    cover_index: Optional[int] = None      # stream index of embedded cover art, if any
    cover_width: Optional[int] = None
    cover_height: Optional[int] = None

    def summary(self) -> str:
        parts = []
        if self.has_video:
            parts.append(f"{(self.video_codec or 'video').upper()} {self.width}x{self.height}")
        if self.has_audio:
            rate = f" {self.audio_bitrate_kbps:.0f} kb/s" if self.audio_bitrate_kbps else ""
            parts.append(f"{(self.audio_codec or 'audio').upper()}{rate}")
        if self.cover_index is not None:
            parts.append(f"cover art {self.cover_width}x{self.cover_height}")
        return f"{self.container} ({', '.join(parts)})" if parts else self.container


def _to_int(value: Any) -> Optional[int]:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _to_float(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def container_label(format_name: str) -> str:
    names = [n.strip().lower() for n in (format_name or "").split(",") if n.strip()]
    if "mp4" in names:
        return "MP4"
    if "matroska" in names:
        return "MKV/WebM"
    return names[0].upper() if names else "Unknown"


def _rotation(stream: Mapping[str, Any]) -> int:
    for side in stream.get("side_data_list") or []:
        if "rotation" in side:
            return int(_to_float(side["rotation"]) or 0)
    return int(_to_float((stream.get("tags") or {}).get("rotate")) or 0)


def parse_probe(data: Mapping[str, Any], path: Path) -> MediaProbe:
    """Build a MediaProbe from ffprobe's JSON output."""
    streams = data.get("streams") or []
    fmt = data.get("format") or {}
    video = next(
        (s for s in streams
         if s.get("codec_type") == "video" and not (s.get("disposition") or {}).get("attached_pic")),
        None,
    )
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    cover = next(
        (s for s in streams
         if s.get("codec_type") == "video" and (s.get("disposition") or {}).get("attached_pic")),
        None,
    )
    width = _to_int(video.get("width")) if video else None
    height = _to_int(video.get("height")) if video else None
    if video and abs(_rotation(video)) % 180 == 90:
        width, height = height, width
    abr = _to_float(audio.get("bit_rate")) if audio else None
    try:
        size = int(fmt.get("size") or path.stat().st_size)
    except (OSError, ValueError):
        size = 0
    return MediaProbe(
        path=path,
        container=container_label(str(fmt.get("format_name") or "")),
        duration=_to_float(fmt.get("duration")) or (_to_float(video.get("duration")) if video else None),
        size_bytes=size,
        has_video=video is not None,
        width=width,
        height=height,
        video_codec=video.get("codec_name") if video else None,
        has_audio=audio is not None,
        audio_codec=audio.get("codec_name") if audio else None,
        audio_bitrate_kbps=abr / 1000 if abr else None,
        cover_index=_to_int(cover.get("index")) if cover else None,
        cover_width=_to_int(cover.get("width")) if cover else None,
        cover_height=_to_int(cover.get("height")) if cover else None,
    )


def probe_media(path: Path, ffprobe: Path, *, run: Callable[..., Any] = subprocess.run) -> MediaProbe:
    """Read a local file's streams with ffprobe."""
    cmd = [str(ffprobe), "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", "-i", str(path)]
    try:
        done = run(cmd, capture_output=True, timeout=60, stdin=subprocess.DEVNULL,
                   creationflags=_NO_WINDOW)
    except FileNotFoundError:
        raise FfmpegMissingError("ffprobe") from None
    except subprocess.TimeoutExpired:
        raise UnsupportedMediaError("Reading this file took too long. It may be damaged.") from None
    if done.returncode != 0:
        logger.warning("ffprobe failed: %s", done.stderr.decode("utf-8", "replace")[-500:])
        raise UnsupportedMediaError("This file could not be read as audio or video.")
    try:
        data = json.loads(done.stdout.decode("utf-8", "replace"))
    except ValueError:
        raise UnsupportedMediaError("This file could not be read as audio or video.") from None
    result = parse_probe(data, path)
    if not result.has_video and not result.has_audio:
        raise UnsupportedMediaError("This file contains no audio or video streams.")
    return result


# --- argument builders -------------------------------------------------------

def _base(ffmpeg: Path) -> List[str]:
    return [str(ffmpeg), "-hide_banner", "-nostdin", "-y", "-loglevel", "error"]


def scale_filter(target_height: int, src_width: Optional[int], src_height: Optional[int]) -> str:
    """Downscale filter fitting the video in a 16:9 box (swapped for portrait), never upscaling."""
    long_side = int(round(target_height * 16 / 9 / 2)) * 2
    portrait = bool(src_width and src_height and src_width < src_height)
    w, h = (target_height, long_side) if portrait else (long_side, target_height)
    return f"scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2"


_CONTROL_CHARS = re.compile(r"[\x00-\x1f\x7f]")


def sanitize_tag(value: Optional[str], max_length: int = MAX_TAG_LENGTH) -> str:
    """Make a tag value safe and tidy: no control characters, collapsed spaces, capped length."""
    text = re.sub(r"\s+", " ", _CONTROL_CHARS.sub(" ", value or "")).strip()
    return text[:max_length].rstrip()


def jpeg_dimensions(data: bytes) -> Tuple[int, int]:
    """(width, height) of a JPEG, or (0, 0) if it cannot be read."""
    i = 2
    while i < len(data) - 9:
        if data[i] != 0xFF:
            i += 1
            continue
        marker = data[i + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            i += 2
            continue
        length = struct.unpack(">H", data[i + 2:i + 4])[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            height, width = struct.unpack(">HH", data[i + 5:i + 9])
            return width, height
        i += 2 + length
    return 0, 0


def build_flac_picture_block(jpeg: bytes) -> bytes:
    """A FLAC/Vorbis ``METADATA_BLOCK_PICTURE`` structure (front cover, JPEG)."""
    width, height = jpeg_dimensions(jpeg)
    mime = b"image/jpeg"
    return (struct.pack(">I", 3) + struct.pack(">I", len(mime)) + mime + struct.pack(">I", 0)
            + struct.pack(">IIII", width, height, 24, 0) + struct.pack(">I", len(jpeg)) + jpeg)


def _escape_ffmetadata(text: str) -> str:
    for ch in ("\\", "=", ";", "#", "\n"):
        text = text.replace(ch, "\\" + ch)
    return text


def write_ffmetadata(path: Path, tags: Mapping[str, str], jpeg: Optional[bytes] = None) -> None:
    """Write an FFmpeg metadata file; used for Opus where the cover goes in a Vorbis comment.

    A file (not command-line arguments) is used because the encoded picture can be very long.
    """
    lines = [";FFMETADATA1"] + [f"{k}={_escape_ffmetadata(v)}" for k, v in tags.items()]
    if jpeg:
        encoded = base64.b64encode(build_flac_picture_block(jpeg)).decode("ascii")
        lines.append("METADATA_BLOCK_PICTURE=" + _escape_ffmetadata(encoded))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


@dataclass(frozen=True)
class Tagging:
    """How tags and cover art are handed to FFmpeg for one output format."""

    tags: Optional[Mapping[str, str]] = None   # passed with -metadata
    cover: Optional[Path] = None               # JPEG attached as a picture stream
    meta_file: Optional[Path] = None           # ffmetadata file (Opus)


def plan_tagging(codec: AudioCodec, tags: Mapping[str, str], cover_jpeg: Optional[Path],
                 workspace: Path) -> Tagging:
    """Choose the right embedding method for ``codec`` (MP3/M4A/FLAC: picture stream, Opus: comment)."""
    clean = {k: sanitize_tag(v) for k, v in tags.items() if sanitize_tag(v)}
    if codec.key == "opus":
        meta = workspace / "tags.ffmeta"
        write_ffmetadata(meta, clean, cover_jpeg.read_bytes() if cover_jpeg else None)
        return Tagging(meta_file=meta)
    return Tagging(tags=clean, cover=cover_jpeg if codec.supports_cover else None)


def build_audio_args(ffmpeg: Path, src: Path, dest: Path, codec: AudioCodec,
                     bitrate_kbps: Optional[int], *, tagging: Optional[Tagging] = None) -> List[str]:
    """FFmpeg command extracting/encoding the first audio stream of ``src`` (optionally tagged)."""
    tagging = tagging or Tagging()
    args = _base(ffmpeg) + ["-i", str(src)]
    next_input = 1
    cover_input = meta_input = None
    if tagging.cover is not None:
        args += ["-i", str(tagging.cover)]
        cover_input, next_input = next_input, next_input + 1
    if tagging.meta_file is not None:
        args += ["-f", "ffmetadata", "-i", str(tagging.meta_file)]
        meta_input = next_input
    args += ["-map", "0:a:0"]
    args += ["-map", f"{cover_input}:v:0"] if cover_input is not None else ["-vn"]
    args += ["-map_metadata", str(meta_input if meta_input is not None else 0)]
    args += ["-c:a", codec.ffmpeg_encoder]
    if codec.lossy:
        if not bitrate_kbps:
            raise ValueError(f"{codec.label} needs a bitrate.")
        args += ["-b:a", f"{bitrate_kbps}k"]
    if codec.key == "mp3":
        args += ["-id3v2_version", "3"]
    if codec.key == "m4a":
        args += ["-movflags", "+faststart"]
    if cover_input is not None:
        args += ["-c:v", "copy", "-disposition:v:0", "attached_pic"]
        if codec.key == "mp3":
            args += ["-metadata:s:v", "title=Album cover", "-metadata:s:v", "comment=Cover (front)"]
    for key, value in (tagging.tags or {}).items():
        args += ["-metadata", f"{key}={value}"]
    args.append(str(dest))
    return args


def build_cover_jpeg_args(ffmpeg: Path, src: Path, dest: Path) -> List[str]:
    """Convert a downloaded image (JPEG/PNG/WebP) to a centred 1:1 JPEG, at most COVER_MAX_SIDE wide.

    Video thumbnails are 16:9; album art is square, so the centre square is cropped out
    (``crop`` centres the window by default). Already-square images are left as they are.
    """
    side = f"min({COVER_MAX_SIDE},iw)"
    return _base(ffmpeg) + ["-i", str(src), "-frames:v", "1",
                            "-vf", f"crop='min(iw,ih)':'min(iw,ih)',scale='{side}':-2",
                            "-q:v", "2", str(dest)]


def build_cover_extract_args(ffmpeg: Path, src: Path, stream_index: int, dest: Path) -> List[str]:
    """Extract the embedded cover-art stream of an audio file to an image file."""
    return _base(ffmpeg) + ["-i", str(src), "-map", f"0:{stream_index}", "-frames:v", "1", str(dest)]


def canvas_width(height: int) -> int:
    """Width of a 16:9 frame that is ``height`` tall (kept even)."""
    return int(round(height * 16 / 9 / 2)) * 2


def build_audio_to_video_args(ffmpeg: Path, audio_in: Path, dest: Path, *, height: int,
                              cover: Optional[Path] = None, audio_codec: Optional[str] = None) -> List[str]:
    """MP4 from an audio file: the cover art centred on black, or just a black screen."""
    width = canvas_width(height)
    args = _base(ffmpeg)
    if cover is not None:
        args += ["-loop", "1", "-framerate", str(AUDIO_VIDEO_FPS), "-i", str(cover)]
    else:
        args += ["-f", "lavfi", "-i", f"color=c=black:s={width}x{height}:r={AUDIO_VIDEO_FPS}"]
    args += ["-i", str(audio_in), "-map", "0:v:0", "-map", "1:a:0", "-map_metadata", "1"]
    if cover is not None:
        args += ["-vf", f"scale={width}:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,"
                        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1"]
    args += ["-c:v", "libx264", "-preset", X264_PRESET, "-tune", "stillimage", "-crf", str(X264_CRF),
             "-pix_fmt", "yuv420p"]
    if is_mp4_audio_copyable(audio_codec):
        args += ["-c:a", "copy"]
    else:
        args += ["-c:a", "aac", "-b:a", f"{MP4_AUDIO_BITRATE_KBPS}k"]
    args += ["-shortest", "-movflags", "+faststart", str(dest)]
    return args


def build_mp4_args(ffmpeg: Path, video_in: Path, dest: Path, *, audio_in: Optional[Path] = None,
                   video_codec: Optional[str] = None, audio_codec: Optional[str] = None,
                   scale: Optional[str] = None) -> List[str]:
    """FFmpeg command producing an MP4: stream-copy H.264/AAC, otherwise re-encode."""
    args = _base(ffmpeg) + ["-i", str(video_in)]
    if audio_in is not None:
        args += ["-i", str(audio_in)]
    args += ["-map", "0:v:0"]
    args += ["-map", "1:a:0"] if audio_in is not None else ["-map", "0:a:0?"]
    if scale is not None or not is_h264(video_codec):
        args += ["-c:v", "libx264", "-preset", X264_PRESET, "-crf", str(X264_CRF),
                 "-pix_fmt", "yuv420p"]
        if scale is not None:
            args += ["-vf", scale]
    else:
        args += ["-c:v", "copy"]
    if is_mp4_audio_copyable(audio_codec):
        args += ["-c:a", "copy"]
    else:
        args += ["-c:a", "aac", "-b:a", f"{MP4_AUDIO_BITRATE_KBPS}k"]
    args += ["-movflags", "+faststart", "-map_metadata", "0", str(dest)]
    return args


# --- running -----------------------------------------------------------------

class FfmpegRunner:
    """Runs one FFmpeg command, reports progress and supports cancellation."""

    def __init__(self, token: CancelToken, popen: Callable[..., Any] = subprocess.Popen) -> None:
        self._token = token
        self._popen = popen

    def run(self, cmd: Sequence[str], duration: Optional[float] = None,
            on_progress: Optional[Callable[[float], None]] = None) -> None:
        """Run ``cmd`` (argument list). Raises JobCancelled or FfmpegFailedError."""
        self._token.raise_if_cancelled()
        full = [cmd[0], "-progress", "pipe:1", "-nostats", *cmd[1:]]
        try:
            proc = self._popen(full, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, creationflags=_ENCODE_FLAGS)
        except FileNotFoundError:
            raise FfmpegMissingError("FFmpeg") from None
        self._token.register(proc)
        tail: Deque[str] = deque(maxlen=40)

        def drain() -> None:
            for raw in iter(proc.stderr.readline, b""):
                tail.append(raw.decode("utf-8", "replace").rstrip())

        reader = threading.Thread(target=drain, daemon=True)
        reader.start()
        try:
            for raw in iter(proc.stdout.readline, b""):
                key, _, value = raw.decode("utf-8", "replace").strip().partition("=")
                if key in ("out_time_us", "out_time_ms") and value.lstrip("-").isdigit():
                    if duration and on_progress:
                        on_progress(min(max(int(value) / 1_000_000 / duration, 0.0), 1.0))
            returncode = proc.wait()
        finally:
            self._token.unregister(proc)
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            for stream in (proc.stdout, proc.stderr):
                try:
                    stream.close()
                except (OSError, ValueError):
                    pass
            reader.join(timeout=2)
        self._token.raise_if_cancelled()
        if returncode != 0:
            text = "\n".join(tail)
            logger.error("FFmpeg failed (%s): %s", returncode, text)
            raise FfmpegFailedError(returncode, text)
        if on_progress:
            on_progress(1.0)
