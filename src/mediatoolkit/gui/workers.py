"""Worker threads and the global one-job-at-a-time gate."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtGui import QImage

from ..converter import ConversionRequest, run_conversion, suggest_output_stem
from ..downloader import DownloadRequest, fetch_info, run_download
from ..constants import PROGRESS_UI_INTERVAL
from ..playlist import run_playlist_download
from ..formats import OutputSelection
from ..downloader import PlaylistInfo
from ..errors import JobCancelled, MediaToolkitError, SaveFailedError, describe_exception
from ..ffmpeg_tools import probe_media
from ..fileutils import place_file
from ..formats import output_extension
from ..jobs import CancelToken
from .imaging import rounded_image
from ..tempmgr import TempWorkspace
from ..thumbnail import fetch_image_bytes

logger = logging.getLogger(__name__)


class JobGate(QObject):
    """Allows only one job at a time across both tabs."""

    changed = Signal(bool)

    def __init__(self) -> None:
        super().__init__()
        self._busy = False

    @property
    def busy(self) -> bool:
        return self._busy

    def acquire(self) -> bool:
        if self._busy:
            return False
        self._busy = True
        self.changed.emit(True)
        return True

    def release(self) -> None:
        if self._busy:
            self._busy = False
            self.changed.emit(False)


class BaseWorker(QThread):
    """Runs ``execute`` off the GUI thread and reports through signals."""

    progress = Signal(float, str)
    succeeded = Signal(object)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.token = CancelToken()
        self._last_report = float("-inf")
        self._last_stage = ""

    def cancel(self) -> None:
        self.token.cancel()

    def execute(self) -> Any:  # pragma: no cover - overridden
        raise NotImplementedError

    def run(self) -> None:
        try:
            result = self.execute()
        except JobCancelled:
            self.cancelled.emit()
        except Exception as exc:
            if self.token.is_cancelled:
                self.cancelled.emit()
                return
            logger.exception("%s failed", type(self).__name__)
            self.failed.emit(describe_exception(exc))
        else:
            self.succeeded.emit(result)

    def _report(self, percent: float, message: str) -> None:
        """Forward progress to the window at most ~10x a second.

        A busy download calls back thousands of times a second; queueing every call would flood
        the GUI thread and make the window stutter. A change of stage ("Downloading audio",
        "Converting...", "Saving...") and the final 100% always go through immediately.
        """
        now = time.monotonic()
        stage = re.sub(r"[\d.%]+", "", message.split("\u2022", 1)[0]).strip()
        if percent < 100.0 and stage == self._last_stage and now - self._last_report < PROGRESS_UI_INTERVAL:
            return
        self._last_stage, self._last_report = stage, now
        self.progress.emit(percent, message)


class FetchInfoWorker(BaseWorker):
    def __init__(self, url: str, whole_playlist: bool = False) -> None:
        super().__init__()
        self._url = url
        self._whole_playlist = whole_playlist

    def execute(self) -> Any:
        info = fetch_info(self._url, whole_playlist=self._whole_playlist)
        self.token.raise_if_cancelled()
        return info


class ThumbnailWorker(BaseWorker):
    """Loads the first usable thumbnail from the candidate URLs (failure is not an error to show)."""

    def __init__(self, urls: Sequence[str], width: int, height: int, dpr: float = 1.0) -> None:
        super().__init__()
        self._urls = list(urls)
        self._size = (width, height, dpr)

    def execute(self) -> Any:
        for url in self._urls:
            self.token.raise_if_cancelled()
            try:
                image = QImage.fromData(fetch_image_bytes(url))
            except JobCancelled:
                raise
            except Exception as exc:
                logger.info("Thumbnail %s not usable: %s", url, exc)
                continue
            if not image.isNull():  # scaled and rounded here, off the GUI thread
                return rounded_image(image, *self._size[:2], dpr=self._size[2])
        raise MediaToolkitError("No thumbnail could be loaded.")


class DownloadWorker(BaseWorker):
    note = Signal(str)   # non-fatal remarks, e.g. "cover art could not be embedded"

    def __init__(self, request: DownloadRequest, ffmpeg: Path) -> None:
        super().__init__()
        self._request = request
        self._ffmpeg = ffmpeg

    def execute(self) -> Any:
        return run_download(self._request, self.token, self._report, ffmpeg=self._ffmpeg,
                            on_note=self.note.emit)


class PlaylistWorker(BaseWorker):
    note = Signal(str)

    def __init__(self, playlist: PlaylistInfo, selection: OutputSelection, dest: Path, ffmpeg: Path) -> None:
        super().__init__()
        self._job = (playlist, selection, dest)
        self._ffmpeg = ffmpeg

    def execute(self) -> Any:
        playlist, selection, dest = self._job
        return run_playlist_download(playlist, selection, dest, self.token, self._report,
                                     ffmpeg=self._ffmpeg, on_note=self.note.emit)


class ProbeWorker(BaseWorker):
    def __init__(self, path: Path, ffprobe: Path) -> None:
        super().__init__()
        self._path = path
        self._ffprobe = ffprobe

    def execute(self) -> Any:
        return probe_media(self._path, self._ffprobe)


@dataclass
class ConvertedFile:
    """A finished conversion waiting in a temp folder for the user to pick a save location."""

    workspace: TempWorkspace
    path: Path
    stem: str
    extension: str


class ConvertWorker(BaseWorker):
    note = Signal(str)

    def __init__(self, request: ConversionRequest, ffmpeg: Path) -> None:
        super().__init__()
        self._request = request
        self._ffmpeg = ffmpeg

    def execute(self) -> Any:
        workspace = TempWorkspace()
        handed_off = False
        try:
            out = run_conversion(self._request, workspace.path, self.token, self._report,
                                 ffmpeg=self._ffmpeg, on_note=self.note.emit)
            result = ConvertedFile(workspace, out, suggest_output_stem(self._request.source),
                                   output_extension(self._request.selection))
            handed_off = True
            return result
        finally:
            if not handed_off:
                workspace.cleanup()


class SaveWorker(BaseWorker):
    def __init__(self, converted: ConvertedFile, target: Path, overwrite: bool) -> None:
        super().__init__()
        self._converted = converted
        self._target = target
        self._overwrite = overwrite

    def execute(self) -> Any:
        try:
            return place_file(self._converted.path, self._target, overwrite=self._overwrite, move=True)
        except SaveFailedError:
            self._converted.workspace.keep()
            raise
        finally:
            self._converted.workspace.cleanup()  # no-op if kept
