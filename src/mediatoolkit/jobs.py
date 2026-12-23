"""Job infrastructure shared by the downloader and converter."""

from __future__ import annotations

import threading
from typing import Any, Callable, List

from .errors import JobCancelled

#: Called with (percent 0-100, status message).
ProgressCallback = Callable[[float, str], None]


def _kill(proc: Any) -> None:
    try:
        if proc.poll() is None:
            proc.kill()
    except OSError:
        pass


class CancelToken:
    """Thread-safe cancellation flag that also kills registered child processes."""

    def __init__(self) -> None:
        self._event = threading.Event()
        self._lock = threading.Lock()
        self._procs: List[Any] = []

    @property
    def is_cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        """Request cancellation and kill every registered process."""
        self._event.set()
        with self._lock:
            procs = list(self._procs)
        for proc in procs:
            _kill(proc)

    def raise_if_cancelled(self) -> None:
        if self._event.is_set():
            raise JobCancelled()

    def register(self, proc: Any) -> None:
        """Track a child process; it is killed immediately if already cancelled."""
        with self._lock:
            self._procs.append(proc)
        if self._event.is_set():
            _kill(proc)

    def unregister(self, proc: Any) -> None:
        with self._lock:
            if proc in self._procs:
                self._procs.remove(proc)
