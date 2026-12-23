import pytest

from mediatoolkit.constants import AUDIO_BITRATES_KBPS, VIDEO_HEIGHTS
from mediatoolkit.errors import NoMatchingFormatError
from mediatoolkit.formats import (
    AUDIO_CODECS, OutputSelection, bitrate_choices, bucket_height, build_video_options,
    get_audio_codec, nominal_height, output_extension, select_formats,
)


def vf(fid, w, h, vcodec="avc1.640028", acodec="none", tbr=1000, proto="https", **kw):
    return {"format_id": fid, "width": w, "height": h, "vcodec": vcodec, "acodec": acodec,
            "tbr": tbr, "protocol": proto, **kw}


def af(fid, acodec="mp4a.40.2", abr=128, **kw):
    return {"format_id": fid, "vcodec": "none", "acodec": acodec, "abr": abr, "ext": "m4a",
            "protocol": "https", **kw}


FORMATS = [
    vf("137", 1920, 1080, tbr=4000), vf("248", 1920, 1080, vcodec="vp9", tbr=5000),
    vf("136", 1280, 720, tbr=2000), vf("18", 640, 360, acodec="mp4a.40.2", tbr=500),
    {"format_id": "sb0", "ext": "mhtml", "vcodec": "none", "acodec": "none", "height": 90, "width": 160,
     "format_note": "storyboard", "protocol": "mhtml"},
    af("140", abr=129), af("251", acodec="opus", abr=160, ext="webm"),
]


def test_only_existing_resolutions_enabled():
    opts = {o.height: o.available for o in build_video_options(FORMATS)}
    assert set(opts) == set(VIDEO_HEIGHTS)
    assert [h for h, ok in opts.items() if ok] == [1080, 720, 360]


def test_low_res_fallback():
    opts = build_video_options([vf("1", 426, 240)])
    assert opts[-1].height == 240 and opts[-1].available
    assert not any(o.available for o in opts[:-1])


def test_audio_only_has_no_video_options():
    assert not any(o.available for o in build_video_options([af("140")]))


@pytest.mark.parametrize("w,h,expected", [
    (1920, 1080, 1080), (1920, 800, 1080), (1366, 768, 720), (1080, 1920, 1080),
    (7680, 4320, 4320), (3840, 2160, 2160), (426, 240, None), (1440, 1080, 1080),
])
def test_bucket_height(w, h, expected):
    assert bucket_height(w, h) == expected


def test_nominal_height_unknown_width():
    assert nominal_height(None, 720) == 720 and nominal_height(None, None) == 0


def test_select_video_prefers_h264_and_adds_audio():
    plan = select_formats(FORMATS, OutputSelection("video", height=1080))
    assert plan.video["format_id"] == "137"
    assert plan.audio["format_id"] == "140"  # AAC preferred for MP4 so it can be copied
    assert [f["format_id"] for f in plan.formats] == ["137", "140"]


def test_select_video_combined_format_needs_no_audio():
    plan = select_formats(FORMATS, OutputSelection("video", height=360))
    assert plan.video["format_id"] == "18" and plan.audio is None


def test_select_video_missing_height():
    with pytest.raises(NoMatchingFormatError):
        select_formats(FORMATS, OutputSelection("video", height=2160))


def test_select_audio_best_audio_only():
    plan = select_formats(FORMATS, OutputSelection("audio", codec_key="mp3", bitrate_kbps=192))
    assert plan.audio["format_id"] == "251" and plan.video is None


def test_select_audio_falls_back_to_combined():
    plan = select_formats([vf("18", 640, 360, acodec="mp4a.40.2")],
                          OutputSelection("audio", codec_key="flac"))
    assert plan.video["format_id"] == "18"


def test_select_audio_none_available():
    with pytest.raises(NoMatchingFormatError):
        select_formats([vf("v", 1280, 720)], OutputSelection("audio", codec_key="flac"))


def test_audio_codec_options():
    assert [c.key for c in AUDIO_CODECS] == ["mp3", "opus", "flac", "m4a", "wav"]
    assert get_audio_codec("flac").lossy is False and get_audio_codec("mp3").lossy
    assert AUDIO_BITRATES_KBPS == (320, 256, 192, 128, 96, 64)


def test_selection_validation_and_extension():
    assert output_extension(OutputSelection("video", height=720)) == ".mp4"
    assert output_extension(OutputSelection("audio", codec_key="opus", bitrate_kbps=96)) == ".opus"
    assert output_extension(OutputSelection("audio", codec_key="wav")) == ".wav"
    with pytest.raises(ValueError):
        OutputSelection("audio", codec_key="mp3")            # lossy needs a bitrate
    with pytest.raises(ValueError):
        OutputSelection("audio", codec_key="flac", bitrate_kbps=128)  # lossless has none
    with pytest.raises(ValueError):
        OutputSelection("audio", codec_key="mp3", bitrate_kbps=120)   # not an offered bitrate
    with pytest.raises(ValueError):
        OutputSelection("video")


def test_bitrate_choices_capped_by_source():
    assert bitrate_choices() == list(AUDIO_BITRATES_KBPS)
    assert bitrate_choices(128) == [128, 96, 64]
    assert bitrate_choices(130) == [192, 128, 96, 64]
    assert bitrate_choices(900) == list(AUDIO_BITRATES_KBPS)
    assert bitrate_choices(40) == [64]


def test_resolution_labels_include_size_estimate():
    formats = [vf("137", 1920, 1080, filesize=300 * 1024 * 1024), af("140", filesize=10 * 1024 * 1024)]
    opts = {o.height: o for o in build_video_options(formats, duration=100)}
    assert opts[1080].label == "1080p (~310 MiB)" and opts[1080].size_bytes == 310 * 1024 * 1024
    assert opts[720].label == "720p" and opts[720].size_bytes is None and not opts[720].available
