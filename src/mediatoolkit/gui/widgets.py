"""Reusable widgets: segmented output selector, drop zone, elided label and small helpers."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor, QDragEnterEvent, QDropEvent, QKeyEvent, QMouseEvent, QPainter, QPainterPath, QPalette, QPen,
)
from PySide6.QtWidgets import (
    QButtonGroup, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QVBoxLayout, QWidget,
)

from ..constants import AUDIO_BITRATES_KBPS, DEFAULT_AUDIO_BITRATE_KBPS, MEDIA_FILE_FILTER
from ..formats import AUDIO_CODECS, AudioCodec, OutputSelection, VideoOption, get_audio_codec


def tonal(button: QPushButton) -> QPushButton:
    """Mark a button as a secondary (tonal) action for the theme."""
    button.setProperty("variant", "tonal")
    return button


def section_title(text: str) -> QLabel:
    """Small muted heading used at the top of a card."""
    label = QLabel(text.upper())
    label.setObjectName("sectionTitle")
    return label


class ElidedLabel(QLabel):
    """Single-line label that shortens long text with "..." instead of resizing the layout.

    Status text changes many times a second during a download; a normal wrapping label would
    re-layout the whole tab whenever its height changed, which is visible as jitter.
    """

    def __init__(self, text: str = "", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._full = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setText(text)

    def setText(self, text: str) -> None:  # noqa: N802 - Qt naming
        if text == self._full:
            return
        self._full = text
        self.setToolTip(text)
        self.update()

    def text(self) -> str:
        return self._full

    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(100, self.fontMetrics().height() + 8)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        return QSize(0, self.fontMetrics().height() + 8)

    def paintEvent(self, _event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        painter = QPainter(self)
        painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        elided = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, self.width())
        painter.drawText(self.rect(), int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter), elided)


class OutputOptionsWidget(QWidget):
    """Video (MP4) / Audio segmented choice with resolution, codec and bitrate selectors."""

    selection_changed = Signal()

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._video_radio = self._segment("Video (MP4)", "left")
        self._audio_radio = self._segment("Audio", "right")
        self._group = QButtonGroup(self)
        self._group.addButton(self._video_radio)
        self._group.addButton(self._audio_radio)
        self._res_label = QLabel("Resolution")
        self._res_combo = QComboBox()
        self._codec_label = QLabel("Format")
        self._codec_combo = QComboBox()
        self._bitrate_label = QLabel("Bitrate")
        self._bitrate_combo = QComboBox()

        segment_row = QHBoxLayout()
        segment_row.setSpacing(0)
        segment_row.addWidget(self._video_radio)
        segment_row.addWidget(self._audio_radio)
        segment_row.addStretch(1)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(10)
        for row, (label, combo) in enumerate((
                (self._res_label, self._res_combo),
                (self._codec_label, self._codec_combo),
                (self._bitrate_label, self._bitrate_combo))):
            label.setObjectName("muted")
            label.setMinimumWidth(76)
            grid.addWidget(label, row, 0)
            grid.addWidget(combo, row, 1)
        grid.setColumnStretch(1, 1)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(12)
        root.addLayout(segment_row)
        root.addLayout(grid)

        self.set_audio_options(AUDIO_CODECS, AUDIO_BITRATES_KBPS)
        self._video_radio.setChecked(True)
        self._video_radio.toggled.connect(self._on_mode_changed)
        self._res_combo.currentIndexChanged.connect(lambda _i: self.selection_changed.emit())
        self._codec_combo.currentIndexChanged.connect(self._on_codec_changed)
        self._bitrate_combo.currentIndexChanged.connect(lambda _i: self.selection_changed.emit())
        self._refresh()

    @staticmethod
    def _segment(text: str, position: str) -> QPushButton:
        button = QPushButton(text)
        button.setCheckable(True)
        button.setProperty("segment", position)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    # -- population ---------------------------------------------------------
    def set_video_options(self, options: Sequence[VideoOption], prefer_video: bool = True) -> None:
        """Fill the resolution list; unavailable entries are shown disabled.

        ``prefer_video`` picks Video as the default mode (False for audio files in the Converter).
        """
        self._res_combo.blockSignals(True)
        self._res_combo.clear()
        first_enabled = -1
        for i, opt in enumerate(options):
            label = opt.label if opt.available else f"{opt.label} (not available)"
            self._res_combo.addItem(label, opt.height)
            item = self._res_combo.model().item(i)  # type: ignore[attr-defined]
            item.setEnabled(opt.available)
            if opt.available and first_enabled < 0:
                first_enabled = i
        self._res_combo.setCurrentIndex(first_enabled)
        self._res_combo.blockSignals(False)
        self._refresh()
        if self._has_video():
            (self._video_radio if prefer_video else self._audio_radio).setChecked(True)
            self._refresh()

    def set_audio_options(self, codecs: Sequence[AudioCodec], bitrates: Sequence[int],
                          duration: Optional[float] = None) -> None:
        """Fill codec and bitrate lists; bitrates show a rough size when the duration is known."""
        self._codec_combo.blockSignals(True)
        self._codec_combo.clear()
        for codec in codecs:
            self._codec_combo.addItem(codec.label, codec.key)
        self._codec_combo.blockSignals(False)
        self._bitrate_combo.blockSignals(True)
        self._bitrate_combo.clear()
        for rate in bitrates:
            label = f"{rate} kbps"
            if duration:
                label += f" (~{rate * 1000 / 8 * duration / 1048576:.1f} MiB)"
            self._bitrate_combo.addItem(label, rate)
        idx = self._bitrate_combo.findData(DEFAULT_AUDIO_BITRATE_KBPS)
        self._bitrate_combo.setCurrentIndex(idx if idx >= 0 else 0 if bitrates else -1)
        self._bitrate_combo.blockSignals(False)
        self._refresh()

    def clear_video_options(self) -> None:
        self.set_video_options([])

    # -- state --------------------------------------------------------------
    def _has_video(self) -> bool:
        i = self._res_combo.currentIndex()
        return i >= 0 and self._res_combo.model().item(i).isEnabled()  # type: ignore[attr-defined]

    def _has_audio(self) -> bool:
        return self._codec_combo.count() > 0

    def _current_codec(self) -> Optional[AudioCodec]:
        key = self._codec_combo.currentData()
        return get_audio_codec(key) if key else None

    def _on_mode_changed(self, _checked: bool) -> None:
        self._refresh()
        self.selection_changed.emit()

    def _on_codec_changed(self, _i: int) -> None:
        self._refresh()
        self.selection_changed.emit()

    def _refresh(self) -> None:
        video_ok, audio_ok = self._has_video(), self._has_audio()
        self._video_radio.setEnabled(video_ok)
        self._audio_radio.setEnabled(audio_ok)
        if self._video_radio.isChecked() and not video_ok and audio_ok:
            self._audio_radio.setChecked(True)
        elif self._audio_radio.isChecked() and not audio_ok and video_ok:
            self._video_radio.setChecked(True)
        video_mode = self._video_radio.isChecked()
        for w in (self._res_label, self._res_combo):
            w.setVisible(video_mode)
        for w in (self._codec_label, self._codec_combo):
            w.setVisible(not video_mode)
        codec = self._current_codec()
        show_rate = (not video_mode) and codec is not None and codec.lossy
        self._bitrate_label.setVisible(show_rate)  # hidden for FLAC and WAV
        self._bitrate_combo.setVisible(show_rate)

    def selection(self) -> Optional[OutputSelection]:
        """The current choice, or None if nothing valid is selected."""
        if self._video_radio.isChecked():
            if not (self._video_radio.isEnabled() and self._has_video()):
                return None
            return OutputSelection(mode="video", height=int(self._res_combo.currentData()))
        codec = self._current_codec()
        if not self._audio_radio.isEnabled() or codec is None:
            return None
        rate: Optional[int] = None
        if codec.lossy:
            data = self._bitrate_combo.currentData()
            if data is None:
                return None
            rate = int(data)
        return OutputSelection(mode="audio", codec_key=codec.key, bitrate_kbps=rate)


class _DropIcon(QWidget):
    """A round badge with an arrow, drawn in the theme's accent colour (resolution independent)."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(56, 56)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def paintEvent(self, _event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        accent = self.palette().color(QPalette.ColorRole.Accent)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        badge = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        fill = QColor(accent)          # a copy: fading the badge must not fade the arrow
        fill.setAlphaF(0.16)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawEllipse(badge)
        painter.setPen(QPen(accent, 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        c = badge.center()
        path = QPainterPath(QPointF(c.x(), c.y() + 9))
        path.lineTo(c.x(), c.y() - 9)
        path.moveTo(c.x() - 8, c.y() - 1)
        path.lineTo(c.x(), c.y() - 9)
        path.lineTo(c.x() + 8, c.y() - 1)
        painter.drawPath(path)


class DropZone(QFrame):
    """Accepts dropped files or opens a file dialog when clicked."""

    file_selected = Signal(object)  # emits a pathlib.Path

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setObjectName("dropZone")
        self.setAcceptDrops(True)
        self.setMinimumHeight(150)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setProperty("dragging", "false")
        title = QLabel("Drop a media file here")
        title.setObjectName("title")
        hint = QLabel("or click to browse  \u2022  video and audio files")
        hint.setObjectName("muted")
        for w in (title, hint):
            w.setAlignment(Qt.AlignmentFlag.AlignCenter)
            w.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        layout = QVBoxLayout(self)
        layout.setSpacing(6)
        layout.addStretch(1)
        layout.addWidget(_DropIcon(), 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(title)
        layout.addWidget(hint)
        layout.addStretch(1)

    @staticmethod
    def _first_local_file(mime) -> Optional[Path]:  # type: ignore[no-untyped-def]
        for url in mime.urls():
            if url.isLocalFile():
                path = Path(url.toLocalFile())
                if path.is_file():
                    return path
        return None

    def _set_dragging(self, flag: bool) -> None:
        self.setProperty("dragging", "true" if flag else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802
        if self.isEnabled() and self._first_local_file(event.mimeData()):
            event.acceptProposedAction()
            self._set_dragging(True)
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:  # type: ignore[no-untyped-def]  # noqa: N802
        self._set_dragging(False)
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802
        self._set_dragging(False)
        path = self._first_local_file(event.mimeData())
        if path is not None:
            event.acceptProposedAction()
            self.file_selected.emit(path)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self.browse()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.browse()
        else:
            super().keyPressEvent(event)

    def browse(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, "Select a media file", "", MEDIA_FILE_FILTER)
        if name:
            self.file_selected.emit(Path(name))
