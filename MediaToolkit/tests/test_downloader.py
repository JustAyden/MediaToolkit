from pathlib import Path

import pytest

from mediatoolkit.downloader import DownloadRequest, MediaInfo, fetch_info, run_download
from mediatoolkit.errors import (
    InvalidUrlError, JobCancelled, NoMatchingFormatError, SaveFailedError, describe_exception,
)
from mediatoolkit.formats import OutputSelection
from mediatoolkit.jobs import CancelToken
from mediatoolkit.tempmgr import TempWorkspace

INFO = {
    "title": "A/B: Song?", "duration": 30, "thumbnail": "https://t/x.jpg", "uploader": "Me",
    "formats": [
        {"format_id": "137", "width": 1920, "height": 1080, "vcodec": "avc1", "acodec": "none", "tbr": 100},
        {"format_id": "140", "vcodec": "none", "acodec": "mp4a.40.2", "abr": 128, "ext": "m4a"},
    ],
}


def make_factory(info=None, *, token_to_cancel=None):
    created = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts
            created.append(self)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def extract_info(self, url, download=False):
            assert download is False and self.opts["skip_download"] is True
            return info

        def download(self, urls):
            home = Path(self.opts["paths"]["home"])
            f = home / self.opts["outtmpl"].replace("%(ext)s", "mp4")
            f.write_bytes(b"x" * 64)
            if token_to_cancel:
                token_to_cancel.cancel()
            hook = self.opts["progress_hooks"][0]
            hook({"status": "downloading", "downloaded_bytes": 32, "total_bytes": 64, "speed": 2048, "eta": 4})
            hook({"status": "finished", "filename": str(f)})

    return FakeYDL, created


class FakeRunner:
    commands = []

    def __init__(self, token):
        self.token = token

    def run(self, cmd, duration, on_progress):
        FakeRunner.commands.append(cmd)
        Path(cmd[-1]).write_bytes(b"out")
        on_progress(0.5)
        on_progress(1.0)


def media_info():
    return MediaInfo("https://x.test/v", "A/B: Song?", 30, None, None, tuple(INFO["formats"]))


def request(tmp_path, selection):
    return DownloadRequest("https://x.test/v", media_info(), selection, tmp_path / "dest")


def test_fetch_info_metadata_only():
    factory, created = make_factory(INFO)
    info = fetch_info(" https://x.test/v ", ydl_factory=factory)
    assert info.title == "A/B: Song?" and info.duration == 30 and info.thumbnail == "https://t/x.jpg"
    assert len(info.formats) == 2 and info.url == "https://x.test/v"
    opts = created[0].opts
    assert opts["noplaylist"] and opts["socket_timeout"] > 0 and opts["retries"] > 0


def test_fetch_info_errors():
    factory, _ = make_factory(None)
    with pytest.raises(InvalidUrlError):
        fetch_info("not a url", ydl_factory=factory)
    with pytest.raises(NoMatchingFormatError):
        fetch_info("https://x.test/v", ydl_factory=factory)
    factory, _ = make_factory({"title": "t", "formats": []})
    with pytest.raises(NoMatchingFormatError):
        fetch_info("https://x.test/v", ydl_factory=factory)


def test_fetch_info_direct_link_without_formats():
    factory, _ = make_factory({"title": "t", "url": "https://x/y.mp3", "ext": "mp3", "acodec": "mp3"})
    info = fetch_info("https://x.test/v", ydl_factory=factory)
    assert info.formats[0]["format_id"] == "best"


def run(tmp_path, selection, factory, token=None, on_progress=None):
    FakeRunner.commands = []
    root = tmp_path / "tmp"
    return run_download(
        request(tmp_path, selection), token or CancelToken(), on_progress or (lambda p, m: None),
        ffmpeg=Path("ffmpeg.exe"), ydl_factory=factory,
        workspace_factory=lambda: TempWorkspace(root=root), runner_factory=FakeRunner,
    ), root


def test_video_download_end_to_end_cleans_temp(tmp_path):
    factory, created = make_factory()
    updates = []
    final, root = run(tmp_path, OutputSelection("video", height=1080), factory,
                      on_progress=lambda p, m: updates.append((p, m)))
    assert final.parent == tmp_path / "dest" and final.name == "AB Song.mp4"
    assert final.read_bytes() == b"out"
    assert list(root.iterdir()) == []                      # temp folder deleted
    assert len(created) == 2                               # video + audio fetched separately
    assert all(c.opts["postprocessors"] == [] and c.opts["fixup"] == "never" for c in created)
    cmd = FakeRunner.commands[0]
    assert isinstance(cmd, list) and cmd.count("-i") == 2 and "copy" in cmd
    assert updates[-1][0] == 100.0 and any("ETA" in m for _, m in updates)
    assert [p for p, _ in updates] == sorted(p for p, _ in updates)


def test_audio_download(tmp_path):
    factory, created = make_factory()
    final, root = run(tmp_path, OutputSelection("audio", codec_key="mp3", bitrate_kbps=128), factory)
    assert final.suffix == ".mp3" and len(created) == 1
    cmd = FakeRunner.commands[0]
    assert cmd[cmd.index("-b:a") + 1] == "128k" and list(root.iterdir()) == []


def test_existing_output_is_not_overwritten(tmp_path):
    (tmp_path / "dest").mkdir()
    existing = tmp_path / "dest" / "AB Song.mp3"
    existing.write_bytes(b"precious")
    factory, _ = make_factory()
    final, _ = run(tmp_path, OutputSelection("audio", codec_key="mp3", bitrate_kbps=128), factory)
    assert existing.read_bytes() == b"precious" and final.name == "AB Song (1).mp3"


def test_cancel_deletes_temp_and_raises(tmp_path):
    token = CancelToken()
    factory, _ = make_factory(token_to_cancel=token)
    with pytest.raises(JobCancelled):
        run(tmp_path, OutputSelection("video", height=1080), factory, token=token)
    assert list((tmp_path / "tmp").iterdir()) == []
    assert not (tmp_path / "dest").exists()


def test_errors_clean_temp(tmp_path):
    class Boom:
        def __init__(self, opts): pass
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def download(self, urls): raise OSError("network down")

    with pytest.raises(OSError):
        run(tmp_path, OutputSelection("audio", codec_key="flac"), Boom)
    assert list((tmp_path / "tmp").iterdir()) == []


def test_failed_save_keeps_temp_file_and_reports_path(tmp_path):
    (tmp_path / "dest").write_bytes(b"a file where a folder should be")
    factory, _ = make_factory()
    with pytest.raises(SaveFailedError) as info:
        run(tmp_path, OutputSelection("audio", codec_key="flac"), factory)
    kept = info.value.temp_path
    assert kept.is_file() and kept.read_bytes() == b"out"
    assert str(kept) in describe_exception(info.value)
    assert (kept.parent / ".keep").exists()


def test_no_matching_format_cleans_up(tmp_path):
    factory, _ = make_factory()
    with pytest.raises(NoMatchingFormatError):
        run(tmp_path, OutputSelection("video", height=2160), factory)
    assert list((tmp_path / "tmp").iterdir()) == []


def test_progress_message_shows_done_total_mib_speed_eta():
    from mediatoolkit.downloader import _DownloadProgress
    mib = 1024 * 1024
    formats = [{"format_id": "v", "vcodec": "avc1", "height": 720, "filesize": 10 * mib},
               {"format_id": "a", "vcodec": "none", "acodec": "mp4a", "filesize": 5 * mib}]
    seen = []
    tracker = _DownloadProgress(formats, 60, lambda p, m: seen.append((p, m)), min_interval=0)
    tracker.update(0, {"status": "downloading", "downloaded_bytes": 5 * mib, "total_bytes": 10 * mib,
                       "speed": 2.5 * mib, "eta": 65})
    pct, msg = seen[-1]
    assert msg == "Downloading video (1/2)  \u2022  5.0 / 15.0 MiB  \u2022  2.50 MiB/s  \u2022  ETA 1:05"
    assert round(pct, 1) == round(5 / 15 * 85, 1)
    tracker.update(0, {"status": "finished", "downloaded_bytes": 10 * mib})
    tracker.update(1, {"status": "downloading", "downloaded_bytes": 1 * mib, "total_bytes": 5 * mib,
                       "speed": 12 * mib})
    pct2, msg2 = seen[-1]
    assert "audio (2/2)" in msg2 and "11.0 / 15.0 MiB" in msg2 and "12.0 MiB/s" in msg2 and pct2 > pct


def test_progress_with_unknown_totals_shows_done_only_and_never_goes_backwards():
    from mediatoolkit.downloader import _DownloadProgress
    seen = []
    tracker = _DownloadProgress([{"format_id": "x", "height": 720, "vcodec": "avc1"}], None,
                                lambda p, m: seen.append((p, m)), min_interval=0)
    tracker.update(0, {"status": "downloading", "downloaded_bytes": 3 * 1024 * 1024})
    assert seen[-1][1] == "Downloading video  \u2022  3.0 MiB"
    tracker.update(0, {"status": "downloading", "downloaded_bytes": 1, "fragment_index": 5, "fragment_count": 10})
    assert seen[-1][0] >= seen[0][0]


def test_fetch_info_collects_thumbnail_candidates():
    info = dict(INFO, thumbnails=[{"url": "https://i/a.jpg", "width": 1280, "height": 720},
                                  {"url": "https://i/b.jpg", "width": 120, "height": 90}])
    factory, _ = make_factory(info)
    assert fetch_info("https://x.test/v", ydl_factory=factory).thumbnails[0] == "https://i/a.jpg"


# ---- metadata embedding -------------------------------------------------------------------------
import mediatoolkit.downloader as dlmod
from mediatoolkit.errors import FfmpegFailedError


def embed_request(tmp_path, codec="mp3", rate=192, thumbs=("https://i/c.jpg",), embed=True):
    info = MediaInfo("https://x.test/v", "Full Title (Official)", 30, None, "Uploader", tuple(INFO["formats"]),
                     tuple(thumbs), artist="The Artist", track="Clean Title", album="The Album")
    sel = OutputSelection("audio", codec_key=codec, bitrate_kbps=rate, embed_metadata=embed)
    return DownloadRequest("https://x.test/v", info, sel, tmp_path / "dest")


def run_embed(tmp_path, req, runner, monkeypatch, fetch=None):
    monkeypatch.setattr(dlmod, "fetch_image_bytes", fetch or (lambda url: b"\xff\xd8fake"))
    factory, _ = make_factory()
    notes = []
    final = run_download(req, CancelToken(), lambda p, m: None, ffmpeg=Path("ffmpeg"), ydl_factory=factory,
                         workspace_factory=lambda: TempWorkspace(root=tmp_path / "tmp"),
                         runner_factory=runner, on_note=notes.append)
    return final, notes


class Recorder(FakeRunner):
    commands = []

    def run(self, cmd, duration, on_progress):
        Recorder.commands.append(cmd)
        super().run(cmd, duration, on_progress)


def test_embed_adds_tags_and_cover(tmp_path, monkeypatch):
    Recorder.commands = []
    final, notes = run_embed(tmp_path, embed_request(tmp_path), Recorder, monkeypatch)
    cover_cmd, main = Recorder.commands
    assert cover_cmd[-1].endswith("cover0.jpg") and "-vf" in cover_cmd          # image -> standard JPEG
    assert "title=Clean Title" in main and "artist=The Artist" in main and "album=The Album" in main
    assert main.count("-i") == 2 and "attached_pic" in " ".join(main)
    assert notes == [] and final.suffix == ".mp3" and list((tmp_path / "tmp").iterdir()) == []


def test_embed_is_off_by_default(tmp_path, monkeypatch):
    Recorder.commands = []
    run_embed(tmp_path, embed_request(tmp_path, embed=False), Recorder, monkeypatch,
              fetch=lambda u: pytest.fail("must not fetch the cover when embedding is off"))
    assert len(Recorder.commands) == 1 and "-metadata" not in Recorder.commands[0]


def test_embed_opus_uses_metadata_file(tmp_path, monkeypatch):
    Recorder.commands = []
    run_embed(tmp_path, embed_request(tmp_path, codec="opus", rate=128), Recorder, monkeypatch)
    main = Recorder.commands[-1]
    assert "ffmetadata" in main and "-metadata" not in main


def test_embed_wav_is_tags_only_with_note(tmp_path, monkeypatch):
    Recorder.commands = []
    final, notes = run_embed(tmp_path, embed_request(tmp_path, codec="wav", rate=None), Recorder, monkeypatch,
                             fetch=lambda u: pytest.fail("WAV cannot hold a cover"))
    assert "title=Clean Title" in Recorder.commands[0] and notes and "WAV" in notes[0]


def test_embed_cover_download_failure_still_tags(tmp_path, monkeypatch):
    from mediatoolkit.thumbnail import ThumbnailError

    def boom(url):
        raise ThumbnailError("offline")

    Recorder.commands = []
    final, notes = run_embed(tmp_path, embed_request(tmp_path), Recorder, monkeypatch, fetch=boom)
    assert len(Recorder.commands) == 1 and "title=Clean Title" in Recorder.commands[0]
    assert notes and "cover art could not be downloaded" in notes[0]


def test_embed_retries_without_cover_if_ffmpeg_rejects_it(tmp_path, monkeypatch):
    calls = []

    class Picky(FakeRunner):
        def run(self, cmd, duration, on_progress):
            calls.append(cmd)
            if "attached_pic" in " ".join(cmd):
                raise FfmpegFailedError(1, "cannot attach")
            super().run(cmd, duration, on_progress)

    final, notes = run_embed(tmp_path, embed_request(tmp_path), Picky, monkeypatch)
    assert final.exists() and notes and "could not be embedded" in notes[0]
    assert "attached_pic" not in " ".join(calls[-1]) and "title=Clean Title" in calls[-1]
    assert list((tmp_path / "tmp").iterdir()) == []


def test_fetch_info_reads_artist_track_album():
    info = dict(INFO, artists=["Real Artist - Topic"], track="Song", album="LP", uploader="Chan")
    factory, _ = make_factory(info)
    got = fetch_info("https://x.test/v", ydl_factory=factory)
    assert (got.artist, got.track, got.album) == ("Real Artist", "Song", "LP")
    plain = fetch_info("https://x.test/v", ydl_factory=make_factory(INFO)[0])
    assert plain.artist == "Me" and plain.track is None            # falls back to the uploader
    from mediatoolkit.downloader import tags_from_info
    assert tags_from_info(got) == {"title": "Song", "artist": "Real Artist", "album": "LP"}


def test_audio_file_and_title_tag_use_the_song_name_only(tmp_path, monkeypatch):
    info = MediaInfo("https://x.test/v", "Juice WRLD - K Like A Russian (Official Audio)", 30, None,
                     "Juice WRLD", tuple(INFO["formats"]), ("https://i/c.jpg",), artist="Juice WRLD")
    sel = OutputSelection("audio", codec_key="mp3", bitrate_kbps=192, embed_metadata=True)
    Recorder.commands = []
    final, _ = run_embed(tmp_path, DownloadRequest("https://x.test/v", info, sel, tmp_path / "dest"),
                         Recorder, monkeypatch)
    assert final.name == "K Like A Russian.mp3"
    main = Recorder.commands[-1]
    assert "title=K Like A Russian" in main and "artist=Juice WRLD" in main


def test_plain_audio_download_file_name_is_cleaned_too(tmp_path):
    info = MediaInfo("https://x.test/v", "Juice WRLD - K Like A Russian (Official Audio)", 30, None,
                     "Juice WRLD", tuple(INFO["formats"]), artist="Juice WRLD")
    sel = OutputSelection("audio", codec_key="mp3", bitrate_kbps=192)
    FakeRunner.commands = []
    factory, _ = make_factory()
    final = run_download(DownloadRequest("https://x.test/v", info, sel, tmp_path / "dest"), CancelToken(),
                         lambda p, m: None, ffmpeg=Path("ffmpeg"), ydl_factory=factory,
                         workspace_factory=lambda: TempWorkspace(root=tmp_path / "tmp"), runner_factory=FakeRunner)
    assert final.name == "K Like A Russian.mp3"


def test_video_file_keeps_the_full_title(tmp_path):
    info = MediaInfo("https://x.test/v", "Juice WRLD - K Like A Russian (Official Video)", 30, None,
                     "Juice WRLD", tuple(INFO["formats"]), artist="Juice WRLD")
    req = DownloadRequest("https://x.test/v", info, OutputSelection("video", height=1080), tmp_path / "dest")
    factory, _ = make_factory()
    final = run_download(req, CancelToken(), lambda p, m: None, ffmpeg=Path("ffmpeg"), ydl_factory=factory,
                         workspace_factory=lambda: TempWorkspace(root=tmp_path / "tmp"), runner_factory=FakeRunner)
    assert final.name == "Juice WRLD - K Like A Russian (Official Video).mp4"


def test_progress_source_is_throttled():
    from mediatoolkit.downloader import _DownloadProgress
    seen = []
    tracker = _DownloadProgress([{"format_id": "x", "height": 720, "vcodec": "avc1"}], None,
                                lambda p, m: seen.append(p), min_interval=0.5)
    for i in range(10_000):                       # a flood of callbacks inside one interval
        tracker.update(0, {"status": "downloading", "downloaded_bytes": i, "total_bytes": 10_000})
    assert len(seen) == 1


def test_concurrent_fragments_enabled():
    assert dlmod.base_ydl_options()["concurrent_fragment_downloads"] >= 2
