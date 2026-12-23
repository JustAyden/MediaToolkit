"""Launcher used for development and as the PyInstaller entry script."""

import sys
from pathlib import Path

# Allow `python run.py` from a source checkout (src/ is not installed as a package).
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from mediatoolkit.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
