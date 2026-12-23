import os
import types

import pytest

from mediatoolkit import fileutils
from mediatoolkit.errors import InsufficientDiskSpaceError, MediaToolkitError, SaveFailedError
from mediatoolkit.fileutils import (
    build_output_path, ensure_free_space, parse_directory, place_file, sanitize_filename, unique_path,
)


def test_invalid_chars_removed():
    assert sanitize_filename('a<b>c:d"e/f\\g|h?i*j') == "abcdefghij"


def test_control_chars_and_whitespace():
    assert sanitize_filename("a\x00b\n  c") == "ab c"


@pytest.mark.parametrize("raw,expected", [
    ("name. . ", "name"), ("name   ", "name"), ("...", "untitled"), ("", "untitled"),
])
def test_trailing_dots_spaces(raw, expected):
    assert sanitize_filename(raw) == expected


@pytest.mark.parametrize("raw", ["CON", "con", "PRN", "AUX", "NUL", "COM1", "COM9", "LPT1", "LPT9",
                                 "CON.txt", "nul.tar.gz", " com3 ", "CON."])
def test_reserved_names(raw):
    out = sanitize_filename(raw)
    assert out.startswith("_")
    assert out.split(".", 1)[0].lstrip("_").upper().strip() in {
        "CON", "PRN", "AUX", "NUL", "COM1", "COM9", "LPT1", "LPT9", "COM3"}


def test_similar_names_untouched():
    assert sanitize_filename("Console") == "Console"
    assert sanitize_filename("COM10") == "COM10"


def test_length_cap():
    out = sanitize_filename("a" * 500)
    assert len(out) == 200
    assert sanitize_filename("a" * 199 + " " + "b" * 50).endswith("a")


def test_build_output_path_keeps_total_length(tmp_path):
    p = build_output_path(tmp_path, "x" * 400, ".mp3")
    assert len(p.name) <= 200 and p.suffix == ".mp3"
    assert build_output_path(tmp_path, "CON", "mp4").name == "_CON.mp4"


def test_unique_path(tmp_path):
    target = tmp_path / "a.mp3"
    assert unique_path(target) == target
    target.write_bytes(b"1")
    assert unique_path(target).name == "a (1).mp3"
    (tmp_path / "a (1).mp3").write_bytes(b"1")
    assert unique_path(target).name == "a (2).mp3"


def test_place_file_never_overwrites(tmp_path):
    src = tmp_path / "src.bin"
    src.write_bytes(b"new")
    target = tmp_path / "out" / "file.bin"
    first = place_file(src, target)
    assert first == target and first.read_bytes() == b"new"
    second = place_file(src, target)
    assert second.name == "file (1).bin"
    assert src.exists()  # source copy is left for the caller to clean up
    assert not list((tmp_path / "out").glob("*.part"))


def test_place_file_overwrite_when_allowed(tmp_path):
    src = tmp_path / "src.bin"
    src.write_bytes(b"new")
    target = tmp_path / "t.bin"
    target.write_bytes(b"old")
    assert place_file(src, target, overwrite=True).read_bytes() == b"new"


def test_place_file_failure_raises_save_failed(tmp_path):
    src = tmp_path / "src.bin"
    src.write_bytes(b"x")
    blocker = tmp_path / "blocker"
    blocker.write_bytes(b"i am a file")
    with pytest.raises(SaveFailedError) as info:
        place_file(src, blocker / "out.bin")
    assert info.value.temp_path == src
    assert str(src) in info.value.user_message


def test_ensure_free_space(tmp_path, monkeypatch):
    ensure_free_space(tmp_path, 1, minimum=0)
    monkeypatch.setattr(fileutils.shutil, "disk_usage",
                        lambda p: types.SimpleNamespace(total=1, used=1, free=1000))
    with pytest.raises(InsufficientDiskSpaceError):
        ensure_free_space(tmp_path / "does" / "not" / "exist", 10**9)


def test_parse_directory(tmp_path):
    assert parse_directory(str(tmp_path)) == tmp_path
    with pytest.raises(MediaToolkitError):
        parse_directory("   ")
    with pytest.raises(MediaToolkitError):
        parse_directory("relative/path")
    with pytest.raises(MediaToolkitError):
        parse_directory(str(tmp_path / "bad?name"))
    f = tmp_path / "f.txt"
    f.write_text("x")
    with pytest.raises(MediaToolkitError):
        parse_directory(str(f))


def test_mib_formatting():
    from mediatoolkit.fileutils import format_mib, format_progress_mib, format_speed_mib
    m = 1024 * 1024
    assert format_mib(3 * m) == "3.0 MiB"
    assert format_progress_mib(5 * m, 10 * m) == "5.0 / 10.0 MiB"
    assert format_progress_mib(5 * m, None) == "5.0 MiB"
    assert format_speed_mib(2.5 * m) == "2.50 MiB/s" and format_speed_mib(25 * m) == "25.0 MiB/s"


def test_place_file_move_renames_without_copying(tmp_path):
    src = tmp_path / "tmp" / "big.bin"
    src.parent.mkdir()
    src.write_bytes(b"payload")
    final = place_file(src, tmp_path / "dest" / "out.bin", move=True)
    assert final.read_bytes() == b"payload" and not src.exists()          # moved, not copied
    other = tmp_path / "tmp" / "again.bin"
    other.write_bytes(b"second")
    again = place_file(other, tmp_path / "dest" / "out.bin", move=True)   # name is taken
    assert again.name == "out (1).bin" and final.read_bytes() == b"payload"


def test_place_file_move_falls_back_to_copy(tmp_path, monkeypatch):
    src = tmp_path / "a.bin"
    src.write_bytes(b"x")

    real_rename = os.rename

    def cross_drive(source, dest):
        if str(source).endswith("a.bin"):        # only the direct move crosses drives
            raise OSError(18, "Invalid cross-device link")
        return real_rename(source, dest)

    monkeypatch.setattr(fileutils.os, "rename", cross_drive)
    final = place_file(src, tmp_path / "d" / "a.bin", move=True)
    assert final.read_bytes() == b"x" and src.exists()                    # copied; caller cleans up
