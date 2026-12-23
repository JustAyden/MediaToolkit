"""Download every item of a playlist into a folder named after it."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, List, Optional, Tuple

from .downloader import (
    DownloadRequest, MediaInfo, PlaylistEntry, PlaylistInfo, fetch_info, run_download,
)
from .errors import (
    InsufficientDiskSpaceError, JobCancelled, MediaToolkitError, NoMatchingFormatError,
    SaveFailedError, describe_exception,
)
from .fileutils import sanitize_filename
from .formats import OutputSelection, fit_selection
from .jobs import CancelToken, ProgressCallback

logger = logging.getLogger(__name__)

MAX_FOLDER_NAME = 80   # leaves room for file names inside Windows' path limit


@dataclass(frozen=True)
class PlaylistResult:
    folder: Path
    saved: Tuple[Path, ...]
    failed: Tuple[str, ...]          # "3. Title: reason"
    total: int
    stopped_early: bool = False      # the site started rate-limiting


def create_playlist_folder(dest_dir: Path, title: str) -> Path:
    """Make a new folder for the playlist; an existing one gets " (1)", " (2)", ..."""
    name = sanitize_filename(title, max_length=MAX_FOLDER_NAME, fallback="Playlist")
    dest_dir.mkdir(parents=True, exist_ok=True)
    for n in range(1000):
        folder = dest_dir / (f"{name} ({n})" if n else name)
        try:
            folder.mkdir()
            return folder
        except FileExistsError:
            continue
    raise MediaToolkitError("Too many folders with that playlist name already exist.")


def _entry_info(entry: PlaylistEntry) -> MediaInfo:
    if entry.info is not None:
        return entry.info
    info = fetch_info(entry.url)
    if not isinstance(info, MediaInfo):
        raise NoMatchingFormatError("This entry is another playlist. Paste its link on its own.")
    return info


def run_playlist_download(
    playlist: PlaylistInfo, selection: OutputSelection, dest_dir: Path, token: CancelToken,
    on_progress: ProgressCallback, *, ffmpeg: Path,
    on_note: Optional[Callable[[str], None]] = None,
    get_info: Callable[[PlaylistEntry], MediaInfo] = _entry_info,
    download: Callable[..., Path] = run_download,
) -> PlaylistResult:
    """Download the items one at a time.

    A failed item is recorded and the rest carry on. Cancelling keeps the finished files.
    A full disk or a failed save stops the whole job.
    """
    note = on_note or (lambda _text: None)
    token.raise_if_cancelled()
    folder = create_playlist_folder(dest_dir, playlist.title)
    total = len(playlist.entries)
    width = max(2, len(str(total)))
    saved: List[Path] = []
    failed: List[str] = []
    stopped = False
    try:
        for index, entry in enumerate(playlist.entries):
            token.raise_if_cancelled()
            number = index + 1

            def report(percent: float, message: str, index: int = index, title: str = entry.title) -> None:
                on_progress((index + percent / 100) / total * 100,
                            f"[{index + 1}/{total}] {message}  \u2022  {title}")

            report(0.0, "Reading info...")
            try:
                info = get_info(entry)
                token.raise_if_cancelled()
                request = DownloadRequest(entry.url, info, fit_selection(selection, info.formats),
                                          folder, name_prefix=f"{number:0{width}d} - ")
                saved.append(download(request, token, report, ffmpeg=ffmpeg,
                                      on_note=lambda text, t=entry.title: note(f"{t}: {text}")))
            except (JobCancelled, InsufficientDiskSpaceError, SaveFailedError):
                raise
            except Exception as exc:
                token.raise_if_cancelled()
                logger.exception("Playlist item %d (%s) failed", number, entry.url)
                reason = describe_exception(exc)
                failed.append(f"{number}. {entry.title}: {reason}")
                if "rate-limiting" in reason:
                    stopped = True
                    break
        if not saved:
            raise MediaToolkitError(
                "Nothing from the playlist could be downloaded.\n\n" + "\n".join(failed[:5]))
        on_progress(100.0, "Done")
        return PlaylistResult(folder, tuple(saved), tuple(failed), total, stopped)
    finally:
        try:
            folder.rmdir()   # only succeeds when empty
        except OSError:
            pass
