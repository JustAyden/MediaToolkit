from pathlib import Path

import pytest

from mediatoolkit.converter import (
    ConversionRequest, build_converter_options, build_conversion_command, run_conversion,
    suggest_output_stem,
)
from mediatoolkit.errors import JobCancelled, NoMatchingFormatError, UnsupportedMediaError
from mediatoolkit.ffmpeg_tools import MediaProbe
from mediatoolkit.formats import OutputSelection
from mediatoolkit.jobs import CancelToken


def probe(w=1280, h=720, vcodec="h264", acodec="aac", abr=128.0, video=True, audio=True, path="in.mkv"):
    return MediaProbe(Path(path), "MKV", 60.0, 10_000_000, video, w if video else None,
                      h if video else None, vcodec if video else None, audio,
                      acodec if audio else None, abr if audio else None)


def test_no_upscale_options_720p_source():
    opts = build_converter_options(probe())
    assert [o.height for o in opts.video_options] == [720, 480, 360]
    assert 2160 not in [o.height for o in opts.video_options]


def test_4k_source_offers_all_standard_heights():
    opts = build_converter_options(probe(3840, 2160))
    assert [o.height for o in opts.video_options] == [2160, 1440, 1080, 720, 480, 360]


def test_odd_source_gets_original_option():
    opts = build_converter_options(probe(1780, 1000))
    assert opts.video_options[0].label.startswith("Original (1780x1000)")
    assert [o.height for o in opts.video_options[1:]] == [720, 480, 360]


def test_audio_only_source():
    opts = build_converter_options(probe(video=False, abr=128.0))
    assert len(opts.audio_codecs) == 5 and opts.bitrates == (128, 96, 64)
    assert [o.height for o in opts.video_options] == [1080, 720, 480, 360]   # black screen: any size
    assert not opts.prefer_video and "black screen" in opts.video_note


def test_video_only_source_has_no_audio_options():
    opts = build_converter_options(probe(audio=False))
    assert opts.audio_codecs == () and opts.bitrates == ()


def test_command_copy_when_not_scaling():
    req = ConversionRequest(Path("in.mkv"), probe(), OutputSelection("video", height=720))
    cmd = build_conversion_command(req, Path("ffmpeg"), Path("o.mp4"))
    assert "copy" in cmd and "-vf" not in cmd


def test_command_scales_down_and_reencodes():
    req = ConversionRequest(Path("in.mkv"), probe(1920, 1080), OutputSelection("video", height=720))
    cmd = build_conversion_command(req, Path("ffmpeg"), Path("o.mp4"))
    assert "libx264" in cmd and "-vf" in cmd


def test_upscale_is_rejected():
    req = ConversionRequest(Path("in.mkv"), probe(), OutputSelection("video", height=2160))
    with pytest.raises(NoMatchingFormatError):
        build_conversion_command(req, Path("ffmpeg"), Path("o.mp4"))


def test_missing_streams_are_rejected():
    nothing = ConversionRequest(Path("x"), probe(video=False, audio=False), OutputSelection("video", height=720))
    with pytest.raises(UnsupportedMediaError):
        build_conversion_command(nothing, Path("ffmpeg"), Path("o.mp4"))
    silent = ConversionRequest(Path("v.mp4"), probe(audio=False),
                               OutputSelection("audio", codec_key="flac"))
    with pytest.raises(UnsupportedMediaError):
        build_conversion_command(silent, Path("ffmpeg"), Path("o.flac"))


class FakeRunner:
    def __init__(self, token):
        self.token = token

    def run(self, cmd, duration, on_progress):
        assert isinstance(cmd, list)
        Path(cmd[-1]).write_bytes(b"converted")
        on_progress(1.0)


def test_run_conversion_writes_only_to_workspace_and_leaves_source(tmp_path):
    src = tmp_path / "source.mkv"
    src.write_bytes(b"original")
    ws = tmp_path / "ws"
    ws.mkdir()
    req = ConversionRequest(src, probe(path=str(src)), OutputSelection("audio", codec_key="flac"))
    seen = []
    out = run_conversion(req, ws, CancelToken(), lambda p, m: seen.append(p), ffmpeg=Path("ffmpeg"),
                         runner_factory=FakeRunner)
    assert out.parent == ws and out.suffix == ".flac" and out.read_bytes() == b"converted"
    assert src.read_bytes() == b"original" and seen[-1] == 100.0


def test_run_conversion_cancelled(tmp_path):
    token = CancelToken()
    token.cancel()
    req = ConversionRequest(Path("in.mkv"), probe(), OutputSelection("video", height=720))
    with pytest.raises(JobCancelled):
        run_conversion(req, tmp_path, token, lambda p, m: None, ffmpeg=Path("ffmpeg"),
                       runner_factory=FakeRunner)


def test_suggest_output_stem():
    assert suggest_output_stem(Path("C:/x/My: Movie?.mkv")) == "My Movie"


def audio_probe(cover=None, **kw):
    p = probe(video=False, path="song.mp3", acodec="mp3", **kw)
    if cover:
        p = MediaProbe(**{**p.__dict__, "cover_index": 1, "cover_width": cover[0], "cover_height": cover[1]})
    return p


def test_audio_with_artwork_never_upscales_the_art():
    opts = build_converter_options(audio_probe(cover=(500, 500)))
    assert [o.height for o in opts.video_options] == [480, 360] and "artwork" in opts.video_note
    assert [o.height for o in build_converter_options(audio_probe(cover=(1400, 1400))).video_options] \
        == [1080, 720, 480, 360]
    assert [o.height for o in build_converter_options(audio_probe(cover=(200, 200))).video_options] == [360]


def test_audio_to_video_commands():
    black = ConversionRequest(Path("song.mp3"), audio_probe(), OutputSelection("video", height=720))
    cmd = build_conversion_command(black, Path("ffmpeg"), Path("o.mp4"))
    assert "lavfi" in cmd and "color=c=black:s=1280x720:r=5" in cmd and "-shortest" in cmd
    assert cmd[cmd.index("-c:a") + 1] == "copy" and "-vf" not in cmd      # mp3 can be copied into MP4
    art = build_conversion_command(black, Path("ffmpeg"), Path("o.mp4"), cover=Path("cover.png"))
    assert "-loop" in art and "cover.png" in art and "lavfi" not in art and "pad=1280:720" in art[art.index("-vf") + 1]
    flac = ConversionRequest(Path("s.flac"), audio_probe(), OutputSelection("video", height=720))
    flac_probe = MediaProbe(**{**flac.probe.__dict__, "audio_codec": "flac"})
    out = build_conversion_command(ConversionRequest(Path("s.flac"), flac_probe, flac.selection),
                                   Path("ffmpeg"), Path("o.mp4"))
    assert out[out.index("-c:a") + 1] == "aac"


def test_audio_to_video_rejects_art_upscale():
    req = ConversionRequest(Path("s.mp3"), audio_probe(cover=(500, 500)), OutputSelection("video", height=1080))
    with pytest.raises(NoMatchingFormatError):
        build_conversion_command(req, Path("ffmpeg"), Path("o.mp4"))


def test_run_conversion_extracts_artwork_then_falls_back_to_black(tmp_path):
    req = ConversionRequest(Path("s.mp3"), audio_probe(cover=(1000, 1000)), OutputSelection("video", height=720))
    commands = []

    class R(FakeRunner):
        def run(self, cmd, duration, on_progress):
            commands.append(cmd)
            if "-map" in cmd and "0:1" in cmd:           # artwork extraction
                Path(cmd[-1]).write_bytes(b"png")
                return
            super().run(cmd, duration, on_progress)

    notes = []
    out = run_conversion(req, tmp_path, CancelToken(), lambda p, m: None, ffmpeg=Path("ffmpeg"),
                         runner_factory=R, on_note=notes.append)
    assert out.name == "converted.mp4" and "-loop" in commands[1] and notes == []

    from mediatoolkit.errors import FfmpegFailedError

    class Broken(FakeRunner):
        def run(self, cmd, duration, on_progress):
            if "0:1" in cmd:
                raise FfmpegFailedError(1, "bad image")
            super().run(cmd, duration, on_progress)

    notes.clear()
    run_conversion(req, tmp_path, CancelToken(), lambda p, m: None, ffmpeg=Path("ffmpeg"),
                   runner_factory=Broken, on_note=notes.append)
    assert notes and "black screen" in notes[0]
