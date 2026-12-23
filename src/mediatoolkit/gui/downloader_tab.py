"""Downloader tab."""

from __future__ import annotations

import dataclasses
from pathlib import Path
from typing import List, Optional, Union

from PySide6.QtCore import QSettings, QStandardPaths, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from ..constants import AUDIO_BITRATES_KBPS
from ..downloader import DownloadRequest, MediaInfo, PlaylistInfo
from ..errors import InvalidUrlError, MediaToolkitError
from ..ffmpeg_tools import FfmpegPaths
from ..fileutils import format_duration, parse_directory
from ..formats import AUDIO_CODECS, VideoOption, build_video_options, get_audio_codec, video_label
from ..constants import VIDEO_HEIGHTS
from ..playlist import PlaylistResult
from ..paths import default_download_dir
from ..validation import validate_url
from .base_tab import BaseTab, make_card
from .widgets import ElidedLabel, OutputOptionsWidget, section_title, tonal
from .workers import DownloadWorker, FetchInfoWorker, JobGate, PlaylistWorker, ThumbnailWorker

THUMB_WIDTH, THUMB_HEIGHT = 320, 180


def default_save_dir() -> Path:
    """Saved folder from last time if it still exists, else the Windows Downloads folder."""
    saved = QSettings("MediaToolkit", "MediaToolkit").value("save_dir", "", type=str)
    if saved and Path(saved).is_dir():
        return Path(saved)
    loc = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    return Path(loc) if loc else default_download_dir()


class DownloaderTab(BaseTab):
    def __init__(self, gate: JobGate, tools: FfmpegPaths, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._gate = gate
        self._tools = tools
        self._settings = QSettings("MediaToolkit", "MediaToolkit")
        self._info: Optional[Union[MediaInfo, PlaylistInfo]] = None
        self._download_worker: Optional[Union[DownloadWorker, PlaylistWorker]] = None
        self._last_output: Optional[Path] = None
        self._notes: List[str] = []
        self._build_ui()
        gate.changed.connect(lambda _busy: self._refresh())
        self._refresh()

    # -- UI -----------------------------------------------------------------
    def _build_ui(self) -> None:
        layout = self._scroll_layout()

        # Source -----------------------------------------------------------------------------
        source, src = make_card()
        src.addWidget(section_title("Source"))
        row = QHBoxLayout()
        row.setSpacing(10)
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("Paste a video or audio link (http or https)")
        self.url_edit.setClearButtonEnabled(True)
        self.fetch_button = QPushButton("Fetch info")
        row.addWidget(self.url_edit, 1)
        row.addWidget(self.fetch_button)
        src.addLayout(row)
        self.url_error = QLabel()
        self.url_error.setObjectName("error")
        self.url_error.setWordWrap(True)
        self.url_error.hide()
        src.addWidget(self.url_error)
        self.playlist_check = QCheckBox("Download the whole playlist (for video links that are part of one)")
        src.addWidget(self.playlist_check)
        self.thumb_check = QCheckBox("Show thumbnail (loads the image from the site's image server)")
        self.thumb_check.setChecked(self._settings.value("show_thumbnails", True, type=bool))
        src.addWidget(self.thumb_check)
        layout.addWidget(source)

        # Media (hidden until fetched) ---------------------------------------------------------
        self.media_card, card_layout = make_card()
        card_row = QHBoxLayout()
        card_row.setSpacing(18)
        self.thumb_label = QLabel()
        self.thumb_label.setObjectName("thumb")
        self.thumb_label.setFixedSize(THUMB_WIDTH, THUMB_HEIGHT)
        self.thumb_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        text_col = QVBoxLayout()
        text_col.setSpacing(6)
        self.title_label = QLabel()
        self.title_label.setObjectName("title")
        self.title_label.setWordWrap(True)
        self.title_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.meta_label = QLabel()
        self.meta_label.setObjectName("muted")
        self.meta_label.setWordWrap(True)
        text_col.addWidget(self.title_label)
        text_col.addWidget(self.meta_label)
        text_col.addStretch(1)
        card_row.addWidget(self.thumb_label)
        card_row.addLayout(text_col, 1)
        card_layout.addLayout(card_row)
        self.media_card.hide()
        layout.addWidget(self.media_card)

        # Output -----------------------------------------------------------------------------
        box, box_layout = make_card()
        box_layout.addWidget(section_title("Output"))
        self.options = OutputOptionsWidget()
        box_layout.addWidget(self.options)
        self.embed_check = QCheckBox("Embed title, artist and cover art")
        self.embed_check.setChecked(self._settings.value("embed_metadata", False, type=bool))
        self.embed_hint = QLabel()
        self.embed_hint.setObjectName("muted")
        self.embed_hint.setWordWrap(True)
        box_layout.addWidget(self.embed_check)
        box_layout.addWidget(self.embed_hint)
        layout.addWidget(box)

        # Actions and progress -----------------------------------------------------------------
        save_row = QHBoxLayout()
        save_row.setSpacing(10)
        save_caption = QLabel("Save to")
        save_caption.setObjectName("muted")
        self.dir_edit = QLineEdit(str(default_save_dir()))
        self.browse_button = tonal(QPushButton("Browse..."))
        save_row.addWidget(save_caption)
        save_row.addWidget(self.dir_edit, 1)
        save_row.addWidget(self.browse_button)
        self.footer.addLayout(save_row)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.download_button = QPushButton("Download")
        self.cancel_button = tonal(QPushButton("Cancel"))
        self.open_button = tonal(QPushButton("Open folder"))
        buttons.addWidget(self.download_button)
        buttons.addWidget(self.cancel_button)
        buttons.addStretch(1)
        buttons.addWidget(self.open_button)
        self.footer.addLayout(buttons)
        self.open_button.hide()

        bar_row = QHBoxLayout()
        self.progress = QProgressBar()
        self.progress.setRange(0, 1000)
        self.progress.setTextVisible(False)
        self.percent_label = QLabel("0%")
        self.percent_label.setObjectName("percent")
        self.percent_label.setMinimumWidth(46)
        self.percent_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        bar_row.addWidget(self.progress, 1)
        bar_row.addWidget(self.percent_label)
        self.footer.addLayout(bar_row)
        self.status_label = ElidedLabel("Paste a link and click Fetch info.")
        self.footer.addWidget(self.status_label)
        self.result_label = QLabel()
        self.result_label.setObjectName("muted")
        self.result_label.setWordWrap(True)
        self.result_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.result_label.hide()
        self.footer.addWidget(self.result_label)
        layout.addStretch(1)

        self.fetch_button.clicked.connect(self._fetch)
        self.url_edit.returnPressed.connect(self._fetch)
        self.url_edit.textChanged.connect(self._on_url_changed)
        self.playlist_check.toggled.connect(self._on_playlist_toggled)
        self.thumb_check.toggled.connect(self._on_thumb_toggled)
        self.embed_check.toggled.connect(self._on_embed_toggled)
        self.browse_button.clicked.connect(self._browse)
        self.download_button.clicked.connect(self._start_download)
        self.cancel_button.clicked.connect(self._cancel)
        self.open_button.clicked.connect(self._open_folder)
        self.options.selection_changed.connect(self._refresh)

    def _refresh(self) -> None:
        busy = self._gate.busy
        tools_ok = self._tools.can_download
        has_info = self._info is not None
        self.url_edit.setEnabled(not busy)
        self.playlist_check.setEnabled(not busy)
        self.fetch_button.setEnabled(tools_ok and not busy and bool(self.url_edit.text().strip()))
        self.options.setEnabled(has_info and not busy)
        self.dir_edit.setEnabled(not busy)
        self.browse_button.setEnabled(not busy)
        self.download_button.setEnabled(
            tools_ok and not busy and has_info and self.options.selection() is not None)
        self.cancel_button.setEnabled(self._download_worker is not None)
        self._refresh_embed_ui()

    def _refresh_embed_ui(self) -> None:
        """The embed option only applies to audio downloads; the hint says what the format can hold."""
        selection = self.options.selection()
        show = self._info is not None and selection is not None and selection.mode == "audio"
        self.embed_check.setVisible(show)
        self.embed_check.setEnabled(not self._gate.busy)
        codec = get_audio_codec(selection.codec_key) if show and selection and selection.codec_key else None
        limited = codec is not None and not codec.supports_cover  # only worth a note when something is left out
        if limited:
            self.embed_hint.setText(f"{codec.label} cannot hold pictures, so only the title and artist are added.")
        self.embed_check.setToolTip("Adds the title and artist, plus the thumbnail as square cover art.")
        self.embed_hint.setVisible(limited and self.embed_check.isChecked())

    def _on_embed_toggled(self, checked: bool) -> None:
        self._settings.setValue("embed_metadata", checked)
        self._refresh_embed_ui()

    # -- URL / fetch --------------------------------------------------------
    def _on_url_changed(self) -> None:
        self.url_error.hide()
        if self._info is not None and self.url_edit.text().strip() != self._info.url:
            self._info = None
            self.media_card.hide()
            self.options.clear_video_options()
        self._refresh()

    def _on_playlist_toggled(self, _checked: bool) -> None:
        """What was fetched no longer matches the choice, so it must be fetched again."""
        if self._info is not None:
            self._info = None
            self.media_card.hide()
            self.options.clear_video_options()
            self.status_label.setText("Click Fetch info again.")
        self._refresh()

    def _fetch(self) -> None:
        if not self.fetch_button.isEnabled():
            return
        try:
            url = validate_url(self.url_edit.text())
        except InvalidUrlError as exc:
            self.url_error.setText(exc.user_message)
            self.url_error.show()
            return
        if not self._gate.acquire():
            return
        self._reset_result()
        self.status_label.setText("Fetching info...")
        worker = FetchInfoWorker(url, self.playlist_check.isChecked())
        worker.succeeded.connect(self._on_info)
        worker.failed.connect(self._on_fetch_failed)
        worker.cancelled.connect(self._gate.release)
        self._start(worker)

    def _on_info(self, info: Union[MediaInfo, PlaylistInfo]) -> None:
        self._info = info
        self.title_label.setText(info.title)
        if isinstance(info, PlaylistInfo):
            meta = [f"Playlist  \u2022  {len(info.entries)} items"]
            video = [VideoOption(h, f"Up to {video_label(h)}", True) for h in VIDEO_HEIGHTS]
            duration = None
            hint = "Choose a format. Files are saved in a folder named after the playlist."
        else:
            meta = [f"Duration {format_duration(info.duration)}"]
            video = build_video_options(info.formats, info.duration)
            duration = info.duration
            hint = "Choose an output format and click Download."
        if info.uploader:
            meta.insert(0, info.uploader)
        self.meta_label.setText("  \u2022  ".join(meta))
        self.media_card.show()
        self._load_thumbnail(info)
        self.options.set_video_options(video)
        if isinstance(info, PlaylistInfo):
            combo = self.options._res_combo
            combo.setCurrentIndex(combo.findData(1080))   # a sensible default, not 8K
        self.options.set_audio_options(AUDIO_CODECS, AUDIO_BITRATES_KBPS, duration)
        self.status_label.setText(hint)
        self._gate.release()

    def _on_fetch_failed(self, message: str) -> None:
        self.status_label.setText(message)
        self._gate.release()
        QMessageBox.warning(self, "Could not read this link", message)

    # -- thumbnail ------------------------------------------------------------
    def _on_thumb_toggled(self, checked: bool) -> None:
        self._settings.setValue("show_thumbnails", checked)
        if self._info is not None:
            self._load_thumbnail(self._info)

    def _load_thumbnail(self, info: Union[MediaInfo, PlaylistInfo]) -> None:
        self.thumb_label.clear()
        if not info.thumbnails or not self.thumb_check.isChecked():
            self.thumb_label.hide()
            return
        self.thumb_label.setText("Loading thumbnail...")
        self.thumb_label.show()
        worker = ThumbnailWorker(info.thumbnails, THUMB_WIDTH, THUMB_HEIGHT, self.devicePixelRatioF())
        worker.succeeded.connect(lambda image, u=info.url: self._on_thumbnail(u, image))
        worker.failed.connect(lambda _msg, u=info.url: self._on_thumbnail_failed(u))
        self._start(worker)

    def _on_thumbnail(self, url: str, image: QImage) -> None:
        if self._info is None or self._info.url != url or not self.thumb_check.isChecked():
            return
        self.thumb_label.setPixmap(QPixmap.fromImage(image))   # already scaled and rounded off-thread

    def _on_thumbnail_failed(self, url: str) -> None:
        if self._info is not None and self._info.url == url:
            self.thumb_label.hide()  # no image is fine; the title and options still work

    # -- save location --------------------------------------------------------
    def _browse(self) -> None:
        start = self.dir_edit.text().strip() or str(default_save_dir())
        chosen = QFileDialog.getExistingDirectory(self, "Choose a folder", start)
        if chosen:
            self.dir_edit.setText(str(Path(chosen)))

    # -- download -------------------------------------------------------------
    def _start_download(self) -> None:
        if self._info is None:
            return
        selection = self.options.selection()
        if selection is None:
            self.status_label.setText("Choose an output option first.")
            return
        try:
            dest = parse_directory(self.dir_edit.text())
        except MediaToolkitError as exc:
            QMessageBox.warning(self, "Save location", exc.user_message)
            return
        assert self._tools.ffmpeg is not None
        if selection.mode == "audio" and self.embed_check.isChecked():
            selection = dataclasses.replace(selection, embed_metadata=True)
        if not self._gate.acquire():
            return
        self._settings.setValue("save_dir", str(dest))
        self._reset_result()
        self._set_progress(0.0)
        worker: Union[DownloadWorker, PlaylistWorker]
        if isinstance(self._info, PlaylistInfo):
            worker = PlaylistWorker(self._info, selection, dest, self._tools.ffmpeg)
            worker.succeeded.connect(self._on_playlist_done)
        else:
            request = DownloadRequest(self._info.url, self._info, selection, dest)
            worker = DownloadWorker(request, self._tools.ffmpeg)
            worker.succeeded.connect(self._on_done)
        worker.progress.connect(self._on_progress)
        worker.note.connect(self._notes.append)
        worker.failed.connect(self._on_failed)
        worker.cancelled.connect(self._on_cancelled)
        self._download_worker = worker
        self.status_label.setText("Starting...")
        self._start(worker)
        self._refresh()

    def _cancel(self) -> None:
        if self._download_worker is not None:
            self._download_worker.cancel()
            self.cancel_button.setEnabled(False)
            self.status_label.setText("Cancelling...")

    def _set_progress(self, percent: float) -> None:
        value = int(percent * 10)
        if value != self.progress.value():
            self.progress.setValue(value)
            self.percent_label.setText(f"{int(percent)}%")

    def _on_progress(self, percent: float, message: str) -> None:
        self._set_progress(percent)
        self.status_label.setText(message)

    def _end_job(self) -> None:
        self._download_worker = None
        self._gate.release()
        self._refresh()

    def _on_done(self, path: Path) -> None:
        self._last_output = Path(path)
        self._set_progress(100.0)
        self.status_label.setText("Download complete.")
        self.result_label.setText("\n".join([f"Saved to: {path}", *self._notes]))
        self.result_label.show()
        self.open_button.show()
        self._end_job()

    def _on_playlist_done(self, result: PlaylistResult) -> None:
        self._last_output = result.folder
        self._set_progress(100.0)
        summary = f"Saved {len(result.saved)} of {result.total} items."
        if result.stopped_early:
            summary += " Stopped early because the site is rate-limiting requests."
        self.status_label.setText(summary)
        lines = [f"Saved to: {result.folder}", *self._notes[:3]]
        if result.failed:
            lines += [f"{len(result.failed)} failed (details in the log):", *result.failed[:4]]
        self.result_label.setText("\n".join(lines))
        self.result_label.show()
        self.open_button.show()
        self._end_job()

    def _on_failed(self, message: str) -> None:
        self.status_label.setText(message)
        self._end_job()
        QMessageBox.warning(self, "Download failed", message)

    def _on_cancelled(self) -> None:
        self._set_progress(0.0)
        kept = " Finished playlist items were kept." if isinstance(self._info, PlaylistInfo) else ""
        self.status_label.setText("Cancelled. Temporary files were removed." + kept)
        self._end_job()

    def _reset_result(self) -> None:
        self.result_label.hide()
        self.open_button.hide()
        self._last_output = None
        self._notes = []

    def _open_folder(self) -> None:
        if self._last_output is not None:
            path = self._last_output
            self.open_folder(path if path.is_dir() else path.parent)
