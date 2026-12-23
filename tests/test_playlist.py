from pathlib import Path

import pytest

from mediatoolkit.downloader import MediaInfo, PlaylistEntry, PlaylistInfo, fetch_info
from mediatoolkit.errors import JobCancelled, MediaToolkitError, NoMatchingFormatError
from mediatoolkit.formats import OutputSelection, fit_selection
from mediatoolkit.jobs import CancelToken
from mediatoolkit.playlist import create_playlist_folder, run_playlist_download

FORMATS = ({"format_id": "1", "width": 1280, "height": 720, "vcodec": "avc1", "acodec": "mp4a"},)
AUDIO = OutputSelection("audio", codec_key="flac")


def playlist(*titles, name="My: Mix?"):
    return PlaylistInfo("https://x.test/p", name, None,
                        tuple(PlaylistEntry(f"https://x.test/{t}", t) for t in titles))


def get_info(entry):
    if entry.title == "bad":
        raise MediaToolkitError("Private video.")
    return MediaInfo(entry.url, entry.title, 1, None, None, FORMATS)


def download(request, token, report, **_kw):
    path = request.dest_dir / f"{request.name_prefix}{request.info.title}.flac"
    path.write_bytes(b"x")
    report(100, "Done")
    return path


def run(tmp_path, pl, token=None, **kw):
    kw.setdefault("download", download)
    return run_playlist_download(pl, AUDIO, tmp_path, token or CancelToken(), lambda p, m: None,
                                 ffmpeg=Path("ffmpeg"), get_info=get_info, **kw)


def test_saves_into_named_folder_and_continues_past_failures(tmp_path):
    result = run(tmp_path, playlist("a", "bad", "c"))
    assert result.folder == tmp_path / "My Mix"
    assert [p.name for p in result.saved] == ["01 - a.flac", "03 - c.flac"]
    assert result.total == 3 and result.failed == ("2. bad: Private video.",)


def test_existing_folder_is_not_reused(tmp_path):
    assert create_playlist_folder(tmp_path, "Vol. 2").name == "Vol. 2"
    assert create_playlist_folder(tmp_path, "Vol. 2").name == "Vol. 2 (1)"
    assert create_playlist_folder(tmp_path, "CON").name == "_CON"


def test_all_failed_leaves_no_empty_folder(tmp_path):
    with pytest.raises(MediaToolkitError):
        run(tmp_path, playlist("bad"))
    assert list(tmp_path.iterdir()) == []


def test_cancel_keeps_finished_files(tmp_path):
    token = CancelToken()

    def first_then_cancel(request, *a, **kw):
        path = download(request, *a, **kw)
        token.cancel()
        return path

    with pytest.raises(JobCancelled):
        run(tmp_path, playlist("a", "b"), token, download=first_then_cancel)
    assert [p.name for p in (tmp_path / "My Mix").iterdir()] == ["01 - a.flac"]


def test_fit_selection():
    assert fit_selection(OutputSelection("video", height=2160), FORMATS).height == 720
    assert fit_selection(OutputSelection("video", height=360), FORMATS).height == 720
    assert fit_selection(AUDIO, FORMATS) is AUDIO
    with pytest.raises(NoMatchingFormatError):
        fit_selection(OutputSelection("video", height=720), ())


@pytest.mark.parametrize("whole", [False, True])
def test_fetch_info_returns_playlist(whole):
    seen = {}

    class Fake:
        def __init__(self, opts):
            seen.update(opts)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            return {"_type": "playlist", "title": "Mix",
                    "entries": [{"url": "https://x.test/1", "title": "One"}, None,
                                {"url": "https://x.test/2", "title": "Two"}]}

    info = fetch_info("https://x.test/p", whole_playlist=whole, ydl_factory=Fake)
    assert isinstance(info, PlaylistInfo) and [e.title for e in info.entries] == ["One", "Two"]
    assert seen["noplaylist"] is (not whole) and seen["extract_flat"] == "in_playlist"
