import os

from mediatoolkit import tempmgr
from mediatoolkit.constants import KEEP_MARKER, PID_FILENAME, TEMP_PREFIX
from mediatoolkit.tempmgr import TempWorkspace, cleanup_all_active, cleanup_stale_temp_dirs, safe_rmtree


def test_workspace_created_with_prefix_and_removed(tmp_path):
    ws = TempWorkspace(root=tmp_path)
    assert ws.path.parent == tmp_path and ws.path.name.startswith(TEMP_PREFIX)
    (ws.path / "sub").mkdir()
    (ws.path / "sub" / "f.bin").write_bytes(b"x")
    assert ws.cleanup() is True
    assert not ws.path.exists()
    assert ws.cleanup() is True  # idempotent


def test_context_manager_cleans_on_error(tmp_path):
    try:
        with TempWorkspace(root=tmp_path) as ws:
            path = ws.path
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert not path.exists()


def test_readonly_files_are_removed(tmp_path):
    ws = TempWorkspace(root=tmp_path)
    f = ws.path / "ro.bin"
    f.write_bytes(b"x")
    os.chmod(f, 0o444)
    assert ws.cleanup()


def test_kept_workspace_survives_cleanup(tmp_path):
    ws = TempWorkspace(root=tmp_path)
    (ws.path / "out.mp4").write_bytes(b"x")
    ws.keep()
    assert ws.cleanup() is False
    cleanup_all_active()
    assert (ws.path / "out.mp4").exists() and (ws.path / KEEP_MARKER).exists()
    assert cleanup_stale_temp_dirs(tmp_path) == []  # recent kept folders are preserved


def test_cleanup_all_active_on_exit(tmp_path):
    a, b = TempWorkspace(root=tmp_path), TempWorkspace(root=tmp_path)
    cleanup_all_active()
    assert not a.path.exists() and not b.path.exists()


def test_stale_cleanup_only_touches_prefixed_dead_folders(tmp_path, monkeypatch):
    stale = tmp_path / f"{TEMP_PREFIX}stale"
    stale.mkdir()
    (stale / "junk.part").write_bytes(b"x")
    foreign = tmp_path / "somebody_elses_folder"
    foreign.mkdir()
    (foreign / "keep.txt").write_text("mine")
    plain_file = tmp_path / f"{TEMP_PREFIX}file"
    plain_file.write_text("not a dir")
    alive = tmp_path / f"{TEMP_PREFIX}alive"
    alive.mkdir()
    (alive / PID_FILENAME).write_text("424242")
    monkeypatch.setattr(tempmgr, "_pid_alive", lambda pid: pid == 424242)
    live_ws = TempWorkspace(root=tmp_path)

    removed = cleanup_stale_temp_dirs(tmp_path, min_age_seconds=0)

    assert removed == [stale]
    assert not stale.exists()
    assert (foreign / "keep.txt").exists() and plain_file.exists()
    assert alive.exists() and live_ws.path.exists()
    live_ws.cleanup()


def test_stale_cleanup_removes_old_kept_folders(tmp_path):
    old = tmp_path / f"{TEMP_PREFIX}old"
    old.mkdir()
    marker = old / KEEP_MARKER
    marker.write_text("x")
    ancient = marker.stat().st_mtime - 30 * 86400
    os.utime(marker, (ancient, ancient))
    assert cleanup_stale_temp_dirs(tmp_path, min_age_seconds=0) == [old]


def test_safe_rmtree_refuses_foreign_folders(tmp_path):
    foreign = tmp_path / "not_ours"
    foreign.mkdir()
    assert safe_rmtree(foreign, root=tmp_path) is False
    assert foreign.exists()


def test_fresh_folders_are_left_alone_by_default(tmp_path):
    fresh = tmp_path / f"{TEMP_PREFIX}fresh"
    fresh.mkdir()
    assert cleanup_stale_temp_dirs(tmp_path) == [] and fresh.exists()   # a new job may be using it
