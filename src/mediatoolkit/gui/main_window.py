"""Main window: header with theme picker, and the Downloader and Converter tabs."""

from __future__ import annotations

from PySide6.QtCore import QSettings
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QLabel, QMainWindow, QMessageBox, QTabWidget, QVBoxLayout,
)

from .. import __version__
from ..constants import APP_DISPLAY_NAME
from ..ffmpeg_tools import FfmpegPaths
from ..tempmgr import cleanup_all_active
from .converter_tab import ConverterTab
from .downloader_tab import DownloaderTab
from .starfield import StarfieldWidget
from .theme import THEMES, apply_theme, theme_choices
from .workers import JobGate


class MainWindow(QMainWindow):
    def __init__(self, tools: FfmpegPaths, theme_key: str = "dark") -> None:
        super().__init__()
        self.setWindowTitle(f"{APP_DISPLAY_NAME} {__version__}")
        self.resize(900, 900)
        self.setMinimumSize(780, 620)
        self._gate = JobGate()
        central = StarfieldWidget()
        central.set_stars(theme_key in THEMES and THEMES[theme_key].stars)
        self._sky = central
        layout = QVBoxLayout(central)
        layout.setContentsMargins(24, 18, 24, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        titles.setSpacing(0)
        title = QLabel(APP_DISPLAY_NAME)
        title.setObjectName("appTitle")
        subtitle = QLabel("Download and convert audio and video")
        subtitle.setObjectName("muted")
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        theme_label = QLabel("Theme")
        theme_label.setObjectName("muted")
        self.theme_combo = QComboBox()
        for key, name in theme_choices():
            self.theme_combo.addItem(name, key)
        self.theme_combo.setMinimumWidth(140)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(theme_key)))
        self.theme_combo.currentIndexChanged.connect(self._on_theme_changed)
        header.addWidget(theme_label)
        header.addWidget(self.theme_combo)
        layout.addLayout(header)

        if tools.ffmpeg is None:
            layout.addWidget(self._banner(
                "FFmpeg was not found. Downloading and converting are disabled. "
                "Reinstall the app or add ffmpeg to your PATH."))
        elif tools.ffprobe is None:
            layout.addWidget(self._banner(
                "ffprobe was not found, so the Converter is disabled (the Downloader still works)."))
        self._downloader = DownloaderTab(self._gate, tools)
        self._converter = ConverterTab(self._gate, tools)
        tabs = QTabWidget()
        tabs.tabBar().setExpanding(False)
        tabs.addTab(self._downloader, "Downloader")
        tabs.addTab(self._converter, "Converter")
        layout.addWidget(tabs, 1)
        self.setCentralWidget(central)

    def _on_theme_changed(self, _index: int) -> None:
        key = apply_theme(QApplication.instance(), str(self.theme_combo.currentData()), remember=True)  # type: ignore[arg-type]
        self._sky.set_stars(THEMES[key].stars)
        QSettings("MediaToolkit", "MediaToolkit").setValue("theme", key)

    @staticmethod
    def _banner(text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setObjectName("banner")
        return label

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        if self._gate.busy:
            answer = QMessageBox.question(
                self, "Job running", "A job is still running. Cancel it and quit?")
            if answer != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._downloader.shutdown()
        self._converter.shutdown()
        cleanup_all_active()
        event.accept()
