"""Boat calls off the UI thread, and their results back on it.

The Boat SDK is synchronous. Every call that can block (the API, ssh setup, a
snapshot build) runs in a thread pool; the job's answer is delivered by a Qt
signal, which Qt queues onto the main thread for us.
"""

from concurrent.futures import ThreadPoolExecutor
from itertools import count

from PySide6.QtCore import QObject, Signal

from harbor.core import error_text


class Jobs(QObject):
    """Submit a call, name its result, get called back on the UI thread."""

    done = Signal(str, object)
    failed = Signal(str, str)

    def __init__(self, workers: int = 8, parent: QObject | None = None):
        super().__init__(parent)
        self.pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="harbor-gui")
        self._numbers = count(1)
        self._callbacks: dict[str, tuple] = {}
        self.done.connect(self._answered)
        self.failed.connect(self._broke)

    def submit(self, call, done=None, failed=None) -> str:
        token = f"job-{next(self._numbers)}"
        self._callbacks[token] = (done, failed)
        self.pool.submit(self._work, token, call)
        return token

    def _work(self, token: str, call) -> None:
        try:
            result = call()
        except Exception as error:  # noqa: BLE001 - every failure goes to the user
            self.failed.emit(token, error_text(error))
        else:
            self.done.emit(token, result)

    def _answered(self, token: str, result) -> None:
        done, _ = self._callbacks.pop(token, (None, None))
        if done:
            done(result)

    def _broke(self, token: str, message: str) -> None:
        _, failed = self._callbacks.pop(token, (None, None))
        if failed:
            failed(message)

    def shutdown(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)
