import io
import json
import subprocess
from pathlib import Path

import pytest

from mediatoolkit.errors import FfmpegFailedError, FfmpegMissingError, JobCancelled, UnsupportedMediaError
from mediatoolkit.ffmpeg_tools import (
    FfmpegRunner, Tagging, build_audio_args, build_audio_to_video_args, build_flac_picture_block,
    build_mp4_args, jpeg_dimensions, parse_probe, plan_tagging, probe_media, sanitize_tag,
    scale_filter, write_ffmetadata,
)
from mediatoolkit.formats import get_audio_codec
from mediatoolkit.jobs import CancelToken

FF = Path("ffmpeg.exe")


def test_audio_args_lossy_and_lossless():
    mp3 = build_audio_args(FF, Path("in.webm"), Path("out.mp3"), get_audio_codec("mp3"), 192)
    assert mp3[0] == "ffmpeg.exe" and all(isinstance(a, str) for a in mp3)
    assert mp3[mp3.index("-b:a") + 1] == "192k" and "libmp3lame" in mp3 and "-vn" in mp3
    flac = build_audio_args(FF, Path("in"), Path("out.flac"), get_audio_codec("flac"), None)
    assert "-b:a" not in flac and "flac" in flac
    wav = build_audio_args(FF, Path("in"), Path("out.wav"), get_audio_codec("wav"), None)
    assert "pcm_s16le" in wav and "-b:a" not in wav
    with pytest.raises(ValueError):
        build_audio_args(FF, Path("in"), Path("o.mp3"), get_audio_codec("mp3"), None)


def test_mp4_copy_vs_transcode():
    copy = build_mp4_args(FF, Path("v.mp4"), Path("o.mp4"), audio_in=Path("a.m4a"),
                          video_codec="avc1.640028", audio_codec="mp4a.40.2")
    assert copy[copy.index("-c:v") + 1] == "copy" and copy[copy.index("-c:a") + 1] == "copy"
    assert copy.count("-i") == 2 and "1:a:0" in copy
    vp9 = build_mp4_args(FF, Path("v.webm"), Path("o.mp4"), audio_in=Path("a.webm"),
                         video_codec="vp9", audio_codec="opus")
    assert "libx264" in vp9 and "aac" in vp9
    single = build_mp4_args(FF, Path("v.mkv"), Path("o.mp4"), video_codec="h264", audio_codec="aac")
    assert "0:a:0?" in single and single.count("-i") == 1


def test_scale_filter():
    assert scale_filter(720, 1920, 1080).startswith("scale=1280:720:")
    assert scale_filter(1080, 1080, 1920).startswith("scale=1080:1920:")  # portrait
    assert scale_filter(480, None, None).startswith("scale=854:480:")
    s = build_mp4_args(FF, Path("v.mp4"), Path("o.mp4"), video_codec="h264", audio_codec="aac",
                       scale=scale_filter(720, 1920, 1080))
    assert "libx264" in s and "-vf" in s


PROBE_JSON = {
    "streams": [
        {"codec_type": "video", "codec_name": "mjpeg", "width": 500, "height": 500,
         "disposition": {"attached_pic": 1}},
        {"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080,
         "disposition": {"attached_pic": 0}},
        {"codec_type": "audio", "codec_name": "aac", "bit_rate": "128000"},
    ],
    "format": {"format_name": "mov,mp4,m4a,3gp,3g2,mj2", "duration": "12.5", "size": "1000"},
}


def test_parse_probe_ignores_cover_art():
    p = parse_probe(PROBE_JSON, Path("x.mp4"))
    assert (p.width, p.height, p.video_codec) == (1920, 1080, "h264")
    assert p.audio_codec == "aac" and p.audio_bitrate_kbps == 128 and p.duration == 12.5
    assert p.container == "MP4" and "1920x1080" in p.summary()


def test_parse_probe_rotation_swaps_dimensions():
    data = {"streams": [{"codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080,
                         "side_data_list": [{"rotation": -90}]}], "format": {"format_name": "mp4"}}
    p = parse_probe(data, Path("x.mp4"))
    assert (p.width, p.height) == (1080, 1920) and not p.has_audio


def test_probe_media_uses_arg_list_and_handles_errors():
    seen = {}

    def ok(cmd, **kw):
        seen["cmd"], seen["kw"] = cmd, kw
        return subprocess.CompletedProcess(cmd, 0, json.dumps(PROBE_JSON).encode(), b"")

    probe_media(Path("C:/a b/x.mp4"), Path("ffprobe.exe"), run=ok)
    assert isinstance(seen["cmd"], list) and "shell" not in seen["kw"]
    assert seen["cmd"][-1] == str(Path("C:/a b/x.mp4"))

    with pytest.raises(UnsupportedMediaError):
        probe_media(Path("x"), Path("p"), run=lambda c, **k: subprocess.CompletedProcess(c, 1, b"", b"bad"))
    with pytest.raises(UnsupportedMediaError):
        probe_media(Path("x"), Path("p"), run=lambda c, **k: subprocess.CompletedProcess(c, 0, b"{}", b""))

    def missing(cmd, **kw):
        raise FileNotFoundError()

    with pytest.raises(FfmpegMissingError):
        probe_media(Path("x"), Path("p"), run=missing)


class FakeProc:
    def __init__(self, stdout=b"", stderr=b"", returncode=0):
        self.stdout, self.stderr = io.BytesIO(stdout), io.BytesIO(stderr)
        self._rc, self.killed, self._done = returncode, False, False

    def poll(self):
        return None if not (self._done or self.killed) else self._rc

    def wait(self):
        self._done = True
        return self._rc

    def kill(self):
        self.killed = True


def test_runner_reports_progress_and_never_uses_shell():
    proc = FakeProc(b"out_time_us=5000000\nprogress=continue\nout_time_us=10000000\nprogress=end\n")
    calls = {}

    def popen(cmd, **kw):
        calls["cmd"], calls["kw"] = cmd, kw
        return proc

    seen = []
    FfmpegRunner(CancelToken(), popen=popen).run(["ffmpeg", "-i", "a"], 10.0, seen.append)
    assert seen[:2] == [0.5, 1.0]
    assert calls["cmd"][:3] == ["ffmpeg", "-progress", "pipe:1"] and "shell" not in calls["kw"]


def test_runner_failure_carries_stderr():
    proc = FakeProc(stderr=b"Invalid data found\n", returncode=1)
    with pytest.raises(FfmpegFailedError) as info:
        FfmpegRunner(CancelToken(), popen=lambda c, **k: proc).run(["ffmpeg"], None)
    assert "Invalid data" in info.value.detail


def test_runner_missing_binary():
    def popen(cmd, **kw):
        raise FileNotFoundError()

    with pytest.raises(FfmpegMissingError):
        FfmpegRunner(CancelToken(), popen=popen).run(["nope"], None)


def test_cancel_kills_child_process():
    token = CancelToken()
    proc = FakeProc(returncode=-9)

    def popen(cmd, **kw):
        token.cancel()  # cancel arrives while the process is running
        return proc

    with pytest.raises(JobCancelled):
        FfmpegRunner(token, popen=popen).run(["ffmpeg"], None)
    assert proc.killed


def test_cancel_before_start_never_spawns():
    token = CancelToken()
    token.cancel()
    with pytest.raises(JobCancelled):
        FfmpegRunner(token, popen=lambda *a, **k: pytest.fail("spawned")).run(["ffmpeg"], None)


def fake_jpeg(w=640, h=480):
    import struct
    return (b"\xff\xd8" + b"\xff\xe0" + struct.pack(">H", 16) + b"JFIF\x00" + b"\x01\x01\x00\x00\x01\x00\x01\x00\x00"
            + b"\xff\xc0" + struct.pack(">HBHHB", 11, 8, h, w, 3) + b"\x00" * 20 + b"\xff\xd9")


def test_sanitize_tag_and_jpeg_dimensions():
    assert sanitize_tag("  A\x00\n b\t\tc ") == "A b c" and sanitize_tag(None) == "" and len(sanitize_tag("x" * 999)) == 300
    assert jpeg_dimensions(fake_jpeg(640, 480)) == (640, 480) and jpeg_dimensions(b"nope") == (0, 0)


def test_picture_block_layout():
    import struct
    jpeg = fake_jpeg(10, 20)
    block = build_flac_picture_block(jpeg)
    assert struct.unpack(">I", block[:4])[0] == 3                       # front cover
    mime_len = struct.unpack(">I", block[4:8])[0]
    assert block[8:8 + mime_len] == b"image/jpeg"
    w, h, depth, colors, size = struct.unpack(">IIIII", block[12 + mime_len:32 + mime_len])
    assert (w, h, size) == (10, 20, len(jpeg)) and block.endswith(jpeg)


def test_ffmetadata_file_escapes_special_characters(tmp_path):
    path = tmp_path / "m.ffmeta"
    write_ffmetadata(path, {"title": "a=b;c#d\\e"}, fake_jpeg())
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[0] == ";FFMETADATA1" and lines[1] == "title=a\\=b\\;c\\#d\\\\e"
    assert lines[2].startswith("METADATA_BLOCK_PICTURE=") and "\n" not in lines[2][:20]


def test_plan_tagging_per_format(tmp_path):
    cover = tmp_path / "c.jpg"
    cover.write_bytes(fake_jpeg())
    tags = {"title": "T", "artist": " A\n", "album": ""}
    for key in ("mp3", "m4a", "flac"):
        t = plan_tagging(get_audio_codec(key), tags, cover, tmp_path)
        assert t.cover == cover and t.meta_file is None and t.tags == {"title": "T", "artist": "A"}
    opus = plan_tagging(get_audio_codec("opus"), tags, cover, tmp_path)
    assert opus.meta_file and opus.meta_file.is_file() and opus.cover is None and opus.tags is None
    wav = plan_tagging(get_audio_codec("wav"), tags, cover, tmp_path)
    assert wav.cover is None and wav.tags["title"] == "T"       # WAV: tags only


def test_audio_args_with_cover_and_tags():
    t = Tagging(tags={"title": "Song", "artist": "Me"}, cover=Path("cover.jpg"))
    cmd = build_audio_args(FF, Path("in.webm"), Path("o.mp3"), get_audio_codec("mp3"), 192, tagging=t)
    assert cmd.count("-i") == 2 and "1:v:0" in cmd and "-vn" not in cmd
    assert cmd[cmd.index("-disposition:v:0") + 1] == "attached_pic" and "title=Song" in cmd and "artist=Me" in cmd
    assert all(isinstance(a, str) for a in cmd)
    plain = build_audio_args(FF, Path("in.webm"), Path("o.mp3"), get_audio_codec("mp3"), 192)
    assert "-vn" in plain and "-disposition:v:0" not in plain and "-metadata" not in plain
    op = build_audio_args(FF, Path("in"), Path("o.opus"), get_audio_codec("opus"), 128,
                          tagging=Tagging(meta_file=Path("t.ffmeta")))
    assert op[op.index("-f") + 1] == "ffmetadata" and op[op.index("-map_metadata") + 1] == "1"


def test_audio_to_video_filters():
    cmd = build_audio_to_video_args(FF, Path("a.flac"), Path("o.mp4"), height=480, cover=Path("c.png"))
    assert "scale=854:480:force_original_aspect_ratio=decrease:force_divisible_by=2,pad=854:480:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1" in cmd
    assert "stillimage" in cmd and "libx264" in cmd


def test_cover_is_cropped_to_a_centred_square():
    from mediatoolkit.ffmpeg_tools import build_cover_jpeg_args
    cmd = build_cover_jpeg_args(FF, Path("raw"), Path("cover.jpg"))
    vf = cmd[cmd.index("-vf") + 1]
    assert vf.startswith("crop='min(iw,ih)':'min(iw,ih)',") and "min(1000,iw)" in vf
    assert cmd[-1] == "cover.jpg" and all(isinstance(a, str) for a in cmd)
