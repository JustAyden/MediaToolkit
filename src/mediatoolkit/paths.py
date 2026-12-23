"""Locations used by the app (data folder, temp root, bundled resources)."""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from .constants import APP_NAME, TEMP_ROOT_DIRNAME


def app_data_dir() -> Path:
    """Per-user data folder (``%LOCALAPPDATA%\\MediaToolkit`` on Windows)."""
    base = os.environ.get("LOCALAPPDATA")
    root = Path(base) if base else Path.home() / ".local" / "share"
    return root / APP_NAME


def log_dir() -> Path:
    return app_data_dir() / "logs"


def log_file() -> Path:
    return log_dir() / "mediatoolkit.log"


def ytdlp_cache_dir() -> Path:
    return app_data_dir() / "ytdlp-cache"


def app_temp_root() -> Path:
    """Folder inside the system temp directory that holds all of the app's temp folders."""
    return Path(tempfile.gettempdir()) / TEMP_ROOT_DIRNAME


def resource_base() -> Path:
    """Base folder for bundled resources (``sys._MEIPASS`` when frozen)."""
    meipass = getattr(sys, "_MEIPASS", None)
    if getattr(sys, "frozen", False) and meipass:
        return Path(meipass)
    return Path(__file__).resolve().parents[2]


def asset_path(name: str) -> Path:
    candidates = [resource_base() / "assets" / name, resource_base() / name]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


def default_download_dir() -> Path:
    downloads = Path.home() / "Downloads"
    return downloads if downloads.is_dir() else Path.home()
