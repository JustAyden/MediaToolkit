"""Filename sanitizing, free-space checks and safe file placement."""

from __future__ import annotations

import logging
import os
import re
import shutil
import tempfile
import unicodedata
from pathlib import Path
from typing import Optional

from .constants import MAX_FILENAME_LENGTH, MAX_WINDOWS_PATH, MIN_FREE_BYTES, SAVE_MARGIN_BYTES
from .errors import InsufficientDiskSpaceError, MediaToolkitError, SaveFailedError

logger = logging.getLogger(__name__)

_INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f]')
_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
    | {"COM\u00b9", "COM\u00b2", "COM\u00b3", "LPT\u00b9", "LPT\u00b2", "LPT\u00b3"}
)
_INVALID_DIR_PART = re.compile(r'[<>"|?*\x00-\x1f]')


def sanitize_filename(name: str, max_length: int = MAX_FILENAME_LENGTH, fallback: str = "untitled") -> str:
    """Make ``name`` a safe Windows file name.

    Removes invalid characters, trailing dots/spaces and reserved device names
    (CON, PRN, AUX, NUL, COM1-9, LPT1-9) and caps the length.
    """
    text = unicodedata.normalize("NFC", name or "")
    text = _INVALID_CHARS.sub("", text)
    text = re.sub(r"\s+", " ", text).strip().rstrip(" .")
    if not text:
        text = fallback
    if text.split(".", 1)[0].rstrip(" ").upper() in _RESERVED_NAMES:
        text = "_" + text
    if len(text) > max_length:
        text = text[:max_length].rstrip(" .") or fallback
    return text


def build_output_path(directory: Path, stem: str, ext: str, max_length: int = MAX_FILENAME_LENGTH) -> Path:
    """Return ``directory / <sanitized stem><ext>`` honouring name and Windows path limits."""
    if not ext.startswith("."):
        ext = "." + ext
    limit = max(1, max_length - len(ext))
    if os.name == "nt":
        budget = MAX_WINDOWS_PATH - len(str(directory)) - 1 - len(ext) - 6  # room for " (n)"
        limit = min(limit, max(budget, 20))
    return directory / f"{sanitize_filename(stem, max_length=limit)}{ext}"


def unique_path(path: Path) -> Path:
    """Return ``path`` or, if it exists, the first free ``name (n).ext``."""
    if not os.path.lexists(path):
        return path
    for n in range(1, 10_000):
        candidate = path.with_name(f"{path.stem} ({n}){path.suffix}")
        if not os.path.lexists(candidate):
            return candidate
    raise MediaToolkitError("Too many files with the same name already exist in that folder.")


def parse_directory(text: str) -> Path:
    """Validate a folder path typed by the user (Windows rules); returns a Path."""
    cleaned = (text or "").strip().strip('"')
    if not cleaned:
        raise MediaToolkitError("Choose a folder to save to.")
    path = Path(os.path.expandvars(cleaned)).expanduser()
    if not path.is_absolute():
        raise MediaToolkitError("Enter a full folder path, for example C:\\Users\\you\\Downloads.")
    parts = path.parts[1:] if path.anchor else path.parts
    for part in parts:
        if part in (".", ".."):
            continue
        if _INVALID_DIR_PART.search(part) or part.endswith((" ", ".")):
            raise MediaToolkitError(f"The folder path contains an invalid name: {part!r}.")
    if path.exists() and not path.is_dir():
        raise MediaToolkitError(f"{path} is a file, not a folder.")
    return path


def _nearest_existing(path: Path) -> Path:
    current = path
    while not current.exists() and current != current.parent:
        current = current.parent
    return current


def free_space_bytes(path: Path) -> int:
    """Free bytes on the drive that holds ``path`` (or its nearest existing parent)."""
    return shutil.disk_usage(_nearest_existing(path)).free


def format_bytes(n: float) -> str:
    value = float(n)
    for unit in ("B", "KiB", "MiB", "GiB"):
        if abs(value) < 1024:
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} TiB"


MIB = 1024 * 1024


def format_mib(n_bytes: float) -> str:
    """``123.4 MiB`` - the unit used for download progress."""
    return f"{n_bytes / MIB:.1f} MiB"


def format_progress_mib(done: float, total: Optional[float]) -> str:
    """``done / total MiB`` (or just ``done MiB`` when the total is unknown)."""
    if total and total > 0:
        return f"{done / MIB:.1f} / {total / MIB:.1f} MiB"
    return f"{done / MIB:.1f} MiB"


def format_speed_mib(bytes_per_second: float) -> str:
    value = bytes_per_second / MIB
    return f"{value:.2f} MiB/s" if value < 10 else f"{value:.1f} MiB/s"


def format_duration(seconds: Optional[float]) -> str:
    if seconds is None or seconds < 0:
        return "--:--"
    total = int(round(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def ensure_free_space(path: Path, required_bytes: int, *, minimum: int = MIN_FREE_BYTES) -> None:
    """Raise InsufficientDiskSpaceError if the drive of ``path`` lacks space."""
    required = max(int(required_bytes), minimum)
    free = free_space_bytes(path)
    if free < required:
        raise InsufficientDiskSpaceError(
            f"Not enough free disk space on {_nearest_existing(path).anchor or path}: "
            f"about {format_bytes(required)} needed, {format_bytes(free)} free."
        )


def place_file(src: Path, target: Path, *, overwrite: bool = False, move: bool = False) -> Path:
    """Put ``src`` at ``target``; never overwrites unless allowed.

    With ``move=True`` the file is renamed into place when both are on the same drive, which is
    instant even for multi-GB files; otherwise (or if renaming fails) it is copied through a
    partial file. Without ``move`` the source is always left untouched.

    Without ``overwrite`` an existing target gets a numeric suffix. ``src`` is left
    untouched. Any failure is raised as SaveFailedError carrying ``src`` so the caller
    can keep and report the temp file.
    """
    partial: Optional[Path] = None
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if move:
            for _ in range(10):
                final = target if overwrite else unique_path(target)
                try:
                    if overwrite:
                        os.replace(src, final)
                    else:
                        os.rename(src, final)  # fails if the name is taken (Windows) - never clobbers
                    return final
                except FileExistsError:
                    continue
                except OSError:
                    break  # different drive or similar: fall back to copying
        ensure_free_space(target.parent, src.stat().st_size + SAVE_MARGIN_BYTES, minimum=0)
        for _ in range(10):
            final = target if overwrite else unique_path(target)
            fd, partial_name = tempfile.mkstemp(prefix=".mtk-", suffix=".part", dir=str(final.parent))
            os.close(fd)
            partial = Path(partial_name)
            shutil.copyfile(src, partial)
            if overwrite:
                os.replace(partial, final)
            else:
                if os.path.lexists(final):
                    partial.unlink(missing_ok=True)
                    continue
                os.rename(partial, final)
            partial = None
            return final
        raise MediaToolkitError("Could not find a free file name in that folder.")
    except Exception as exc:
        if partial is not None:
            try:
                partial.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove partial file %s", partial)
        logger.exception("Saving %s to %s failed", src, target)
        raise SaveFailedError(src, exc) from exc
