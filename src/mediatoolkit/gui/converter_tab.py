"""Converter tab."""

from __future__ import annotations

import html
from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFileDialog, QHBoxLayout, QLabel, QMessageBox, QProgressBar, QPushButton, QWidget,
)

from ..converter import ConversionRequest, build_converter_options
from ..ffmpeg_tools import FfmpegPaths, MediaProbe
from ..fileutils import format_bytes, format_duration, unique_path
from .base_tab import BaseTab, make_card
from .downloader_tab import default_save_dir
from .widgets import DropZone, ElidedLabel, OutputOptionsWidget, section_title, tonal
from .workers import ConvertedFile, ConvertWorker, JobGate, ProbeWorker, SaveWorker


class ConverterTab(BaseTab):
    def __init__(self, gate: JobGate, tools: FfmpegPaths, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._gate = gate
        self._tools = tools
        self._probe: Optional[MediaProbe] = None
        self._convert_worker: Optional[ConvertWorker] = None
        self._pending: Optional[ConvertedFile] = None
        self._last_output: Optional[Path] = None
        self._notes: List[str] = []
        self._build_ui()
        gate.changed.connect(lambda _busy: self._refresh())
        self._refresh()

    def _build_ui(self) -> None:
        layout = self._scroll_layout()
        self.drop_zone = DropZone()
        layout.addWidget(self.drop_zone)

        file_card, file_layout = make_card()
        file_layout.addWidget(section_title("File"))
        self.file_label = QLabel("No file selected.")
        self.file_label.setWordWrap(True)
        self.file_label.setTextFormat(Qt.TextFormat.RichText)
        self.file_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        file_layout.addWidget(self.file_label)
        layout.addWidget(file_card)

        box, box_layout = make_card()
        box_layout.addWidget(section_title("Output"))
        self.options = OutputOptionsWidget()
        box_layout.addWidget(self.options)
        self.video_note = QLabel()
        self.video_note.setObjectName("muted")
        self.video_note.setWordWrap(True)
        self.video_note.hide()
        box_layout.addWidget(self.video_note)
        layout.addWidget(box)

        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.convert_button = QPushButton("Convert")
        self.cancel_button = tonal(QPushButton("Cancel"))
        self.open_button = tonal(QPushButton("Open folder"))
        buttons.addWidget(self.convert_button)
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
        self.status_label = ElidedLabel("Drop a file above to begin.")
        self.footer.addWidget(self.status_label)
        self.result_label = QLabel()
        self.result_label.setObjectName("muted")
        self.result_label.setWordWrap(True)
        self.result_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.result_label.hide()
        self.footer.addWidget(self.result_label)
        layout.addStretch(1)

        self.drop_zone.file_selected.connect(self._set_source)
        self.convert_button.clicked.connect(self._start_convert)
        self.cancel_button.clicked.connect(self._cancel)
        self.open_button.clicked.connect(self._open_folder)
        self.options.selection_changed.connect(self._refresh)

    def _refresh(self) -> None:
        busy = self._gate.busy
        self.drop_zone.setEnabled(self._tools.can_convert and not busy)
        self.options.setEnabled(self._probe is not None and not busy)
        self.convert_button.setEnabled(
            self._tools.can_convert and not busy and self._probe is not None
            and self.options.selection() is not None)
        self.cancel_button.setEnabled(self._convert_worker is not None)

    # -- choosing a file ------------------------------------------------------
    def _set_source(self, path: Path) -> None:
        if self._gate.busy or self._tools.ffprobe is None:
            return
        if not path.is_file():
            self.status_label.setText("That is not a file.")
            return
        if not self._gate.acquire():
            return
        self._probe = None
        self._reset_result()
        self.file_label.setText(f"Reading {html.escape(path.name)}...")
        self.status_label.setText("Inspecting file...")
        worker = ProbeWorker(path, self._tools.ffprobe)
        worker.succeeded.connect(self._on_probe)
        worker.failed.connect(self._on_probe_failed)
        worker.cancelled.connect(self._gate.release)
        self._start(worker)

    def _on_probe(self, probe: MediaProbe) -> None:
        self._probe = probe
        self.file_label.setText(
            f"<b>{html.escape(probe.path.name)}</b><br>"
            f"Size: {format_bytes(probe.size_bytes)} &nbsp;\u2022&nbsp; Duration: {format_duration(probe.duration)}<br>"
            f"Format: {html.escape(probe.summary())}")
        opts = build_converter_options(probe)
        self.options.set_video_options(opts.video_options, prefer_video=opts.prefer_video)
        self.video_note.setText(opts.video_note)
        self.video_note.setVisible(bool(opts.video_note))
        self.options.set_audio_options(opts.audio_codecs, opts.bitrates, probe.duration)
        self.status_label.setText("Choose an output format and click Convert.")
        self._gate.release()

    def _on_probe_failed(self, message: str) -> None:
        self.file_label.setText("No file selected.")
        self.status_label.setText(message)
        self.video_note.hide()
        self.options.clear_video_options()
        self._gate.release()
        QMessageBox.warning(self, "Cannot read file", message)

    # -- convert ----------------------------------------------------------------
    def _start_convert(self) -> None:
        selection = self.options.selection()
        if self._probe is None or selection is None or self._tools.ffmpeg is None:
            return
        if not self._gate.acquire():
            return
        self._reset_result()
        self._set_progress(0.0)
        request = ConversionRequest(self._probe.path, self._probe, selection)
        worker = ConvertWorker(request, self._tools.ffmpeg)
        worker.progress.connect(self._on_progress)
        worker.note.connect(self._notes.append)
        worker.succeeded.connect(self._on_converted)
        worker.failed.connect(self._on_failed)
        worker.cancelled.connect(self._on_cancelled)
        self._convert_worker = worker
        self.status_label.setText("Starting...")
        self._start(worker)
        self._refresh()

    def _cancel(self) -> None:
        if self._convert_worker is not None:
            self._convert_worker.cancel()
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
        self._convert_worker = None
        self._gate.release()
        self._refresh()

    def _on_failed(self, message: str) -> None:
        self.status_label.setText(message)
        self._end_job()
        QMessageBox.warning(self, "Conversion failed", message)

    def _on_cancelled(self) -> None:
        self._set_progress(0.0)
        self.status_label.setText("Cancelled. Temporary files were removed.")
        self._end_job()

    # -- save as ------------------------------------------------------------------
    def _on_converted(self, converted: ConvertedFile) -> None:
        self._convert_worker = None
        self._pending = converted
        self._set_progress(100.0)
        self.status_label.setText("Conversion finished. Choose where to save it.")
        self._refresh()
        assert self._probe is not None
        suggested = unique_path(default_save_dir() / f"{converted.stem}{converted.extension}")
        if suggested == self._probe.path:
            suggested = unique_path(suggested.with_name(f"{converted.stem} (converted){converted.extension}"))
        ext = converted.extension
        chosen, _ = QFileDialog.getSaveFileName(
            self, "Save converted file as", str(suggested), f"*{ext};;All files (*.*)")
        if not chosen:  # user declined: discard the temp output
            try:
                converted.workspace.cleanup()
            finally:
                self._pending = None
                self.status_label.setText("Not saved. The converted file was discarded.")
                self._end_job()
            return
        target = Path(chosen)
        if target.suffix.lower() != ext:
            target = target.with_name(target.name + ext)
        # The native dialog already asked before replacing an existing file; never touch the source.
        overwrite = target.exists()
        try:
            if overwrite and self._probe.path.exists() and target.samefile(self._probe.path):
                overwrite = False
        except OSError:
            overwrite = False
        self.status_label.setText("Saving...")
        worker = SaveWorker(converted, target, overwrite)
        worker.succeeded.connect(self._on_saved)
        worker.failed.connect(self._on_save_failed)
        worker.cancelled.connect(self._on_cancelled)
        self._start(worker)

    def _on_saved(self, path: Path) -> None:
        self._pending = None
        self._last_output = Path(path)
        self.status_label.setText("Saved.")
        self.result_label.setText("\n".join([f"Saved to: {path}", *self._notes]))
        self.result_label.show()
        self.open_button.show()
        self._end_job()

    def _on_save_failed(self, message: str) -> None:
        self._pending = None
        self.status_label.setText(message)
        self._end_job()
        QMessageBox.warning(self, "Could not save", message)

    def _reset_result(self) -> None:
        self.result_label.hide()
        self.open_button.hide()
        self._last_output = None
        self._notes = []

    def _open_folder(self) -> None:
        if self._last_output is not None:
            self.open_folder(self._last_output.parent)

    def shutdown(self) -> None:
        super().shutdown()
        if self._pending is not None:
            self._pending.workspace.cleanup()
            self._pending = None
