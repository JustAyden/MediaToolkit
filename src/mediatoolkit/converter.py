"""Converter logic for local files (ffprobe + FFmpeg)."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, List, Optional, Tuple

from .constants import AUDIO_VIDEO_HEIGHTS, SCALE_TOLERANCE, VIDEO_HEIGHTS
from .errors import FfmpegFailedError, NoMatchingFormatError, UnsupportedMediaError
from .ffmpeg_tools import (
    FfmpegRunner, MediaProbe, build_audio_args, build_audio_to_video_args, build_cover_extract_args,
    build_mp4_args, scale_filter,
)
from .fileutils import ensure_free_space, sanitize_filename
from .formats import (
    AUDIO_CODECS, AudioCodec, OutputSelection, VideoOption, bitrate_choices, bucket_height,
    get_audio_codec, nominal_height, output_extension, video_label,
)
from .jobs import CancelToken, ProgressCallback

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ConverterOptions:
    video_options: Tuple[VideoOption, ...]
    audio_codecs: Tuple[AudioCodec, ...]
    bitrates: Tuple[int, ...]
    video_note: str = ""          # explains audio -> video output ("artwork" or "black screen")
    prefer_video: bool = True     # False for audio files: audio output is the default there


@dataclass(frozen=True)
class ConversionRequest:
    source: Path
    probe: MediaProbe
    selection: OutputSelection


def audio_video_heights(probe: MediaProbe) -> List[int]:
    """Frame heights offered when turning an audio file into a video.

    With embedded artwork the frame is never much taller than the artwork itself (no upscaling);
    without artwork any of the standard heights works because the screen is simply black.
    """
    if probe.cover_width and probe.cover_height:
        cap = bucket_height(probe.cover_width, probe.cover_height) or 0
    else:
        cap = max(AUDIO_VIDEO_HEIGHTS)
    return [h for h in AUDIO_VIDEO_HEIGHTS if h <= cap] or [min(AUDIO_VIDEO_HEIGHTS)]


def build_converter_options(probe: MediaProbe) -> ConverterOptions:
    """Offer only outputs the source can produce without upscaling."""
    video_options: List[VideoOption] = []
    note = ""
    if not probe.has_video and probe.has_audio:
        video_options = [VideoOption(h, video_label(h), True) for h in audio_video_heights(probe)]
        note = ("Video from audio: the embedded artwork is shown on a black background."
                if probe.cover_index is not None
                else "Video from audio: no artwork was found, so the video will be a black screen.")
    elif probe.has_video:
        nominal = nominal_height(probe.width, probe.height)
        top = bucket_height(probe.width, probe.height)
        for h in VIDEO_HEIGHTS:
            if top is not None and h <= top:
                video_options.append(VideoOption(h, video_label(h), True))
        if top is None or nominal > top * SCALE_TOLERANCE:
            video_options.insert(0, VideoOption(nominal, f"Original ({probe.width}x{probe.height})", True))
    codecs = AUDIO_CODECS if probe.has_audio else ()
    bitrates = tuple(bitrate_choices(probe.audio_bitrate_kbps)) if probe.has_audio else ()
    return ConverterOptions(tuple(video_options), tuple(codecs), bitrates, note, probe.has_video)


def estimate_output_bytes(probe: MediaProbe, selection: OutputSelection) -> int:
    """Rough size of the output, used for the free-space check."""
    if selection.mode == "video":
        return int(probe.size_bytes * 1.5)
    duration = probe.duration or 0
    codec = get_audio_codec(selection.codec_key or "")
    if codec.key == "wav":
        return int(duration * 176_400) or probe.size_bytes
    if codec.key == "flac":
        return int(duration * 176_400 * 0.7) or probe.size_bytes
    return int(duration * (selection.bitrate_kbps or 320) * 1000 / 8) or probe.size_bytes


def needs_scaling(probe: MediaProbe, target_height: int) -> bool:
    return nominal_height(probe.width, probe.height) > target_height * SCALE_TOLERANCE


def build_conversion_command(request: ConversionRequest, ffmpeg: Path, dest: Path,
                             cover: Optional[Path] = None) -> List[str]:
    """Validate the request against the probe and build the FFmpeg argument list.

    ``cover`` is an extracted artwork image, used only when an audio file becomes a video.
    """
    probe, sel = request.probe, request.selection
    if sel.mode == "video":
        if not probe.has_video:
            if not probe.has_audio:
                raise UnsupportedMediaError("This file has no audio or video to convert.")
            height = int(sel.height or 0)
            if height not in audio_video_heights(probe):
                raise NoMatchingFormatError("That frame size would upscale the artwork.")
            return build_audio_to_video_args(ffmpeg, request.source, dest, height=height,
                                             cover=cover, audio_codec=probe.audio_codec)
        target = int(sel.height or 0)
        scale: Optional[str] = None
        if needs_scaling(probe, target):
            scale = scale_filter(target, probe.width, probe.height)
        elif target > nominal_height(probe.width, probe.height) * SCALE_TOLERANCE:
            raise NoMatchingFormatError("That resolution would upscale the video.")
        return build_mp4_args(ffmpeg, request.source, dest, video_codec=probe.video_codec,
                              audio_codec=probe.audio_codec, scale=scale)
    if not probe.has_audio:
        raise UnsupportedMediaError("This file has no audio track.")
    codec = get_audio_codec(sel.codec_key or "")
    return build_audio_args(ffmpeg, request.source, dest, codec, sel.bitrate_kbps)


def suggest_output_stem(source: Path) -> str:
    return sanitize_filename(source.stem)


def run_conversion(request: ConversionRequest, workspace_dir: Path, token: CancelToken,
                   on_progress: ProgressCallback, *, ffmpeg: Path,
                   runner_factory: Callable[[CancelToken], Any] = FfmpegRunner,
                   on_note: Optional[Callable[[str], None]] = None) -> Path:
    """Convert into ``workspace_dir`` (a temp folder) and return the temp output file.

    The source file is only ever read.
    """
    token.raise_if_cancelled()
    ensure_free_space(workspace_dir, int(estimate_output_bytes(request.probe, request.selection) * 1.2))
    out = workspace_dir / f"converted{output_extension(request.selection)}"
    probe = request.probe
    cover: Optional[Path] = None
    if request.selection.mode == "video" and not probe.has_video and probe.cover_index is not None:
        image = workspace_dir / "cover.png"
        try:
            runner_factory(token).run(
                build_cover_extract_args(ffmpeg, request.source, probe.cover_index, image),
                None, lambda _f: None)
            cover = image if image.is_file() else None
        except FfmpegFailedError:
            logger.warning("Could not extract the embedded artwork; using a black screen")
        if cover is None and on_note:
            on_note("The embedded artwork could not be read, so the video is a black screen.")
    cmd = build_conversion_command(request, ffmpeg, out, cover=cover)
    on_progress(0.0, "Converting...")
    runner_factory(token).run(
        cmd, request.probe.duration,
        lambda frac: on_progress(frac * 100, f"Converting...  {int(frac * 100)}%"),
    )
    if not out.is_file():
        raise FfmpegFailedError(0, "FFmpeg finished but produced no output file.")
    return out
