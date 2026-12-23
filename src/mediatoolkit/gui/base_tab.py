"""Shared behaviour for the two tabs: scrolling layout, cards, worker bookkeeping."""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Set, Tuple

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from .workers import BaseWorker


def make_card() -> Tuple[QFrame, QVBoxLayout]:
    """A rounded surface panel and its (empty) vertical layout."""
    card = QFrame()
    card.setObjectName("card")
    layout = QVBoxLayout(card)
    layout.setContentsMargins(16, 12, 16, 12)
    layout.setSpacing(9)
    return card, layout


class BaseTab(QWidget):
    """Keeps worker threads alive until they finish and can shut them down on exit."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._threads: Set[BaseWorker] = set()

    def _scroll_layout(self) -> QVBoxLayout:
        """Build the tab frame and return the layout for the settings.

        Settings live in a scroll area so small windows still reach every control. Actions and
        progress go in ``self.footer``, pinned below it so they are always visible.
        """
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.viewport().setAutoFillBackground(False)
        inner = QWidget()
        scroll.setWidget(inner)
        inner.setAutoFillBackground(False)   # QScrollArea turns this on; off lets gradients show through
        outer.addWidget(scroll, 1)
        footer = QWidget()
        self.footer = QVBoxLayout(footer)
        self.footer.setContentsMargins(4, 12, 16, 4)
        self.footer.setSpacing(8)
        outer.addWidget(footer)
        layout = QVBoxLayout(inner)
        layout.setContentsMargins(4, 6, 12, 8)
        layout.setSpacing(10)
        return layout

    def _start(self, worker: BaseWorker) -> None:
        self._threads.add(worker)
        worker.finished.connect(lambda w=worker: self._thread_done(w))
        worker.start()

    def _thread_done(self, worker: BaseWorker) -> None:
        self._threads.discard(worker)
        worker.deleteLater()

    def shutdown(self) -> None:
        """Cancel running workers and wait for them (called when the window closes)."""
        for worker in list(self._threads):
            worker.cancel()
        for worker in list(self._threads):
            if not worker.wait(15000):
                worker.terminate()
                worker.wait(2000)

    @staticmethod
    def open_folder(folder: Path) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
