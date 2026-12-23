"""Temp-folder management: creation, cleanup, exit cleanup and stale-folder removal."""

from __future__ import annotations

import logging
import os
import shutil
import stat
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import List, Optional, Set

from .constants import KEEP_MARKER, KEPT_TEMP_MAX_AGE_DAYS, PID_FILENAME, TEMP_PREFIX
from .paths import app_temp_root

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_ACTIVE: Set["TempWorkspace"] = set()


def _on_rm_error(func, path, _exc) -> None:  # type: ignore[no-untyped-def]
    """rmtree error handler: clear the read-only flag and retry once."""
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        pass


def _rmtree(path: Path) -> None:
    if sys.version_info >= (3, 12):
        shutil.rmtree(path, onexc=_on_rm_error)
    else:
        shutil.rmtree(path, onerror=_on_rm_error)


def _is_owned_temp_dir(path: Path, root: Path) -> bool:
    try:
        return (
            path.name.startswith(TEMP_PREFIX)
            and path.parent.resolve() == root.resolve()
            and not path.is_symlink()
        )
    except OSError:
        return False


def safe_rmtree(path: Path, root: Optional[Path] = None) -> bool:
    """Delete ``path`` only if it is one of the app's temp folders. Returns True if gone."""
    root = root or path.parent
    if not _is_owned_temp_dir(path, root):
        logger.error("Refusing to delete %s: not an app temp folder", path)
        return False
    for _ in range(4):
        if not path.exists():
            return True
        _rmtree(path)
        if not path.exists():
            return True
        time.sleep(0.25)  # files may be briefly locked after a process was killed
    return not path.exists()


class TempWorkspace:
    """A ``tempfile.mkdtemp()`` folder with the app prefix, cleaned up explicitly."""

    def __init__(self, root: Optional[Path] = None) -> None:
        base = Path(root) if root is not None else app_temp_root()
        base.mkdir(parents=True, exist_ok=True)
        self.path = Path(tempfile.mkdtemp(prefix=TEMP_PREFIX, dir=str(base)))
        self._kept = False
        self._removed = False
        try:
            (self.path / PID_FILENAME).write_text(str(os.getpid()), encoding="ascii")
        except OSError:
            logger.warning("Could not write owner file in %s", self.path)
        with _lock:
            _ACTIVE.add(self)

    @property
    def kept(self) -> bool:
        return self._kept

    def keep(self) -> None:
        """Preserve this folder (used when saving failed); it is skipped by cleanup."""
        self._kept = True
        try:
            (self.path / KEEP_MARKER).write_text("kept after a failed save\n", encoding="utf-8")
        except OSError:
            pass
        with _lock:
            _ACTIVE.discard(self)

    def cleanup(self) -> bool:
        """Delete the folder and everything in it. No-op if kept. Returns True if gone."""
        if self._kept:
            return False
        if self._removed:
            return True
        ok = safe_rmtree(self.path, root=self.path.parent)
        if ok:
            self._removed = True
            with _lock:
                _ACTIVE.discard(self)
        else:
            logger.warning("Could not fully remove temp folder %s", self.path)
        return ok

    def __enter__(self) -> "TempWorkspace":
        return self

    def __exit__(self, *exc: object) -> None:
        self.cleanup()


def cleanup_all_active() -> None:
    """Remove every workspace still registered (called on app exit)."""
    with _lock:
        items = list(_ACTIVE)
    for ws in items:
        try:
            ws.cleanup()
        except Exception:  # pragma: no cover - best effort at exit
            logger.exception("Cleanup failed for %s", ws.path)


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return ctypes.get_last_error() == 5  # access denied => process exists
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def cleanup_stale_temp_dirs(root: Optional[Path] = None, min_age_seconds: float = 30.0) -> List[Path]:
    """Remove leftovers of crashed sessions: prefixed folders whose owner process is gone.

    Folders touched in the last ``min_age_seconds`` are skipped, so this can safely run in the
    background while a new job is starting.

    Folders kept after a failed save are preserved for KEPT_TEMP_MAX_AGE_DAYS.
    """
    base = Path(root) if root is not None else app_temp_root()
    if not base.is_dir():
        return []
    with _lock:
        active = {ws.path for ws in _ACTIVE}
    removed: List[Path] = []
    for child in base.iterdir():
        try:
            if not child.is_dir() or child.is_symlink() or not child.name.startswith(TEMP_PREFIX):
                continue
            if child in active or time.time() - child.stat().st_mtime < min_age_seconds:
                continue
            marker = child / KEEP_MARKER
            if marker.exists():
                age_days = (time.time() - marker.stat().st_mtime) / 86400
                if age_days < KEPT_TEMP_MAX_AGE_DAYS:
                    continue
            pid_file = child / PID_FILENAME
            if pid_file.exists():
                try:
                    pid = int(pid_file.read_text(encoding="ascii").strip())
                except (OSError, ValueError):
                    pid = 0
                if pid != os.getpid() and _pid_alive(pid):
                    continue
            if safe_rmtree(child, root=base):
                removed.append(child)
        except OSError:
            logger.warning("Skipping %s during stale cleanup", child, exc_info=True)
    if removed:
        logger.info("Removed %d stale temp folder(s)", len(removed))
    return removed
