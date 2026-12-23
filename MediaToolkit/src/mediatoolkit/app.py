"""Application entry point."""

from __future__ import annotations

import atexit
import importlib
import logging
import os
import sys
import threading
import time
from typing import Optional, Sequence

from . import __version__
from .constants import APP_DISPLAY_NAME
from .logging_setup import setup_logging
from .tempmgr import cleanup_all_active, cleanup_stale_temp_dirs


def _ensure_std_streams() -> None:
    """A windowed PyInstaller build has no console; give libraries harmless streams."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _background_startup() -> None:
    """Housekeeping that must not delay the window: stale temp folders, then warm up yt-dlp."""
    log = logging.getLogger(__name__)
    time.sleep(0.4)  # let the window paint first
    try:
        cleanup_stale_temp_dirs()
    except Exception:
        log.exception("Stale temp cleanup failed")
    try:  # importing now makes the first "Fetch info" start noticeably faster
        importlib.import_module("yt_dlp")
        importlib.import_module("yt_dlp.extractor")
    except Exception:
        log.debug("yt-dlp warm-up skipped", exc_info=True)


def main(argv: Optional[Sequence[str]] = None) -> int:
    _ensure_std_streams()
    setup_logging()
    log = logging.getLogger(__name__)
    log.info("Starting %s %s", APP_DISPLAY_NAME, __version__)
    atexit.register(cleanup_all_active)

    from PySide6.QtCore import Qt
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from .ffmpeg_tools import locate_ffmpeg
    from .gui.main_window import MainWindow
    from .gui.theme import apply_theme, saved_theme_key
    from .paths import asset_path

    # Crisp rendering at 125% / 150% Windows scaling instead of rounding to whole numbers.
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName(APP_DISPLAY_NAME)
    app.setApplicationVersion(__version__)
    theme_key = apply_theme(app, saved_theme_key(app))
    icon = asset_path("icon.ico")
    if icon.is_file():
        app.setWindowIcon(QIcon(str(icon)))
    tools = locate_ffmpeg()
    log.info("ffmpeg=%s ffprobe=%s", tools.ffmpeg, tools.ffprobe)
    window = MainWindow(tools, theme_key)
    app.aboutToQuit.connect(cleanup_all_active)
    window.show()
    threading.Thread(target=_background_startup, name="startup", daemon=True).start()
    return app.exec()
