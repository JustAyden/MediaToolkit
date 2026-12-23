"""Output-option generation and yt-dlp format selection (pure functions)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, List, Literal, Mapping, Optional, Sequence

from .constants import (
    AUDIO_BITRATES_KBPS,
    VIDEO_BUCKET_TOLERANCE,
    VIDEO_HEIGHT_LABELS,
    VIDEO_HEIGHTS,
)
from .errors import NoMatchingFormatError

FormatDict = Mapping[str, Any]
Mode = Literal["video", "audio"]


@dataclass(frozen=True)
class AudioCodec:
    key: str
    label: str
    extension: str
    ffmpeg_encoder: str
    lossy: bool
    supports_cover: bool = False   # can the format carry embedded cover art?


AUDIO_CODECS: tuple[AudioCodec, ...] = (
    AudioCodec("mp3", "MP3", ".mp3", "libmp3lame", True, True),
    AudioCodec("opus", "Opus", ".opus", "libopus", True, True),
    AudioCodec("flac", "FLAC", ".flac", "flac", False, True),
    AudioCodec("m4a", "M4A (AAC)", ".m4a", "aac", True, True),
    AudioCodec("wav", "WAV", ".wav", "pcm_s16le", False, False),
)
_CODEC_BY_KEY = {c.key: c for c in AUDIO_CODECS}


def get_audio_codec(key: str) -> AudioCodec:
    try:
        return _CODEC_BY_KEY[key]
    except KeyError:
        raise ValueError(f"Unknown audio codec: {key!r}") from None


@dataclass(frozen=True)
class VideoOption:
    """One resolution choice; ``available=False`` choices are shown disabled."""

    height: int
    label: str
    available: bool = True
    size_bytes: Optional[int] = None  # rough estimate, when the formats say how big it is


@dataclass(frozen=True)
class OutputSelection:
    """What the user wants produced."""

    mode: Mode
    height: Optional[int] = None
    codec_key: Optional[str] = None
    bitrate_kbps: Optional[int] = None
    embed_metadata: bool = False   # audio only: write title, artist and cover art into the file

    def __post_init__(self) -> None:
        if self.mode == "video":
            if not self.height or self.height <= 0:
                raise ValueError("Video output needs a target height.")
        elif self.mode == "audio":
            codec = get_audio_codec(self.codec_key or "")
            if codec.lossy:
                if self.bitrate_kbps not in AUDIO_BITRATES_KBPS:
                    raise ValueError("Lossy audio needs a bitrate from AUDIO_BITRATES_KBPS.")
            elif self.bitrate_kbps is not None:
                raise ValueError(f"{codec.label} has no bitrate setting.")
        else:
            raise ValueError(f"Unknown mode: {self.mode!r}")


def output_extension(selection: OutputSelection) -> str:
    """File extension (with dot) produced for ``selection``."""
    if selection.mode == "video":
        return ".mp4"
    return get_audio_codec(selection.codec_key or "").extension


def is_h264(codec: Optional[str]) -> bool:
    return bool(codec) and codec.lower().startswith(("avc1", "avc3", "h264", "h.264"))  # type: ignore[union-attr]


def is_mp4_audio_copyable(codec: Optional[str]) -> bool:
    return bool(codec) and codec.lower().startswith(("mp4a", "aac", "mp3"))  # type: ignore[union-attr]


def video_label(height: int) -> str:
    return VIDEO_HEIGHT_LABELS.get(height, f"{height}p")


def nominal_height(width: Optional[int], height: Optional[int]) -> int:
    """Height used for "1080p"-style labels (robust to wide, 4:3 and portrait video)."""
    if not height:
        return 0
    if width and width < height:  # portrait: use the short side
        return int(width)
    if width:
        return max(int(height), round(int(width) * 9 / 16))
    return int(height)


def bucket_height(width: Optional[int], height: Optional[int]) -> Optional[int]:
    """Largest standard resolution the video qualifies for, or None if below the lowest."""
    nominal = nominal_height(width, height)
    for h in sorted(VIDEO_HEIGHTS, reverse=True):
        if nominal >= h * VIDEO_BUCKET_TOLERANCE:
            return h
    return None


def bitrate_choices(max_source_kbps: Optional[float] = None) -> List[int]:
    """Lossy bitrates to offer; never far above the source's own bitrate."""
    all_rates = list(AUDIO_BITRATES_KBPS)
    if not max_source_kbps:
        return all_rates
    cap = min((b for b in all_rates if b >= max_source_kbps), default=max(all_rates))
    return [b for b in all_rates if b <= cap]


# --- yt-dlp format inspection ----------------------------------------------

_AUDIO_EXTS = {"m4a", "mp3", "opus", "ogg", "webm", "aac", "flac", "wav"}


def _is_storyboard(f: FormatDict) -> bool:
    return (
        f.get("ext") == "mhtml"
        or f.get("format_note") == "storyboard"
        or str(f.get("protocol") or "").startswith("mhtml")
    )


def is_video_format(f: FormatDict) -> bool:
    return not _is_storyboard(f) and f.get("vcodec") != "none" and bool(f.get("height"))


def has_audio_track(f: FormatDict) -> bool:
    return f.get("acodec") != "none"  # None means unknown; assume present


def is_audio_only_format(f: FormatDict) -> bool:
    if _is_storyboard(f) or f.get("height"):
        return False
    if f.get("vcodec") not in (None, "none"):
        return False
    acodec = f.get("acodec")
    if acodec == "none":
        return False
    return bool(acodec) or bool(f.get("abr")) or f.get("ext") in _AUDIO_EXTS


def _is_hls(f: FormatDict) -> bool:
    return "m3u8" in str(f.get("protocol") or "")


def _num(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _video_score(f: FormatDict) -> tuple:
    return (_num(f.get("language_preference")), is_h264(f.get("vcodec")), not _is_hls(f),
            _num(f.get("tbr")), _num(f.get("fps")))


def _audio_score(f: FormatDict) -> tuple:
    return (_num(f.get("language_preference")), _num(f.get("abr")) or _num(f.get("tbr")),
            not _is_hls(f))


def _audio_score_for_mp4(f: FormatDict) -> tuple:
    """Prefer AAC audio for MP4 so it can be stream-copied instead of re-encoded."""
    lang, rate, not_hls = _audio_score(f)
    return (lang, is_mp4_audio_copyable(f.get("acodec")), rate, not_hls)


def build_video_options(formats: Sequence[FormatDict], duration: Optional[float] = None) -> List[VideoOption]:
    """Resolution choices for a URL: every standard height, disabled when not offered.

    Available choices carry a rough size estimate in their label when it can be worked out.
    """
    videos = [f for f in formats if is_video_format(f)]
    available = {b for f in videos if (b := bucket_height(f.get("width"), f.get("height")))}
    options: List[VideoOption] = []
    for h in VIDEO_HEIGHTS:
        ok = h in available
        label, size = video_label(h), None
        if ok:
            try:
                plan = select_formats(formats, OutputSelection("video", height=h))
                size = estimate_download_bytes(plan, duration) or None
            except NoMatchingFormatError:
                size = None
            if size:
                label += f" (~{size / 1048576:.0f} MiB)"
        options.append(VideoOption(h, label, ok, size))
    if videos and not available:
        best = max(nominal_height(f.get("width"), f.get("height")) for f in videos)
        options.append(VideoOption(best, f"{best}p (best available)", True))
    return options


@dataclass(frozen=True)
class FormatPlan:
    """The yt-dlp formats to download (video first, then audio)."""

    video: Optional[FormatDict] = None
    audio: Optional[FormatDict] = None

    @property
    def formats(self) -> List[FormatDict]:
        return [f for f in (self.video, self.audio) if f is not None]


def select_formats(formats: Sequence[FormatDict], selection: OutputSelection) -> FormatPlan:
    """Choose the formats to download for ``selection`` or raise NoMatchingFormatError."""
    usable = [f for f in formats if not _is_storyboard(f)]
    if selection.mode == "audio":
        audio_only = [f for f in usable if is_audio_only_format(f)]
        if audio_only:
            return FormatPlan(audio=max(audio_only, key=_audio_score))
        combined = [f for f in usable if is_video_format(f) and has_audio_track(f)]
        if combined:  # smallest download that still contains audio
            return FormatPlan(video=min(combined, key=lambda f: (f.get("height") or 0)))
        raise NoMatchingFormatError("This item has no audio track to extract.")

    target = int(selection.height or 0)
    videos = [f for f in usable if is_video_format(f)]
    pool = [f for f in videos if bucket_height(f.get("width"), f.get("height")) == target]
    if not pool and target not in VIDEO_HEIGHTS:  # the "best available" low-res fallback option
        pool = [f for f in videos if nominal_height(f.get("width"), f.get("height")) <= target]
    if not pool:
        raise NoMatchingFormatError(f"No {target}p video format is available for this item.")
    video = max(pool, key=_video_score)
    audio = None
    if video.get("acodec") == "none":
        audio_only = [f for f in usable if is_audio_only_format(f)]
        if audio_only:
            audio = max(audio_only, key=_audio_score_for_mp4)
    return FormatPlan(video=video, audio=audio)


def fit_selection(selection: OutputSelection, formats: Sequence[FormatDict]) -> OutputSelection:
    """Treat a video height as "this or lower", for playlists where items differ.

    If an item has nothing that small, its smallest resolution is used instead.
    """
    if selection.mode != "video":
        return selection
    heights = [o.height for o in build_video_options(formats) if o.available]
    if not heights:
        raise NoMatchingFormatError("This item has no video. Choose Audio to download it.")
    lower = [h for h in heights if h <= int(selection.height or 0)]
    return replace(selection, height=max(lower) if lower else min(heights))


def format_size_estimate(f: FormatDict, duration: Optional[float]) -> int:
    size = f.get("filesize") or f.get("filesize_approx")
    if size:
        return int(size)
    tbr = _num(f.get("tbr"))
    if tbr and duration:
        return int(tbr * 1000 / 8 * duration)
    return 0


def estimate_download_bytes(plan: FormatPlan, duration: Optional[float]) -> int:
    """Best-effort download size in bytes (0 when unknown)."""
    return sum(format_size_estimate(f, duration) for f in plan.formats)
