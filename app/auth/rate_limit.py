from __future__ import annotations

from collections import deque
from threading import Lock
from time import monotonic


class LoginRateLimiter:
    """Límite de intentos fallidos en memoria, por IP.

    Determinista porque producción usa un solo worker de Gunicorn.
    """

    def __init__(self, max_failures: int = 5, window_seconds: int = 15 * 60) -> None:
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self._failures: dict[str, deque[float]] = {}
        self._lock = Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        failures = self._failures.setdefault(key, deque())
        cutoff = now - self.window_seconds
        while failures and failures[0] <= cutoff:
            failures.popleft()
        return failures

    def allow(self, key: str) -> bool:
        with self._lock:
            return len(self._prune(key, monotonic())) < self.max_failures

    def record_failure(self, key: str) -> None:
        with self._lock:
            self._prune(key, monotonic()).append(monotonic())

    def retry_after(self, key: str) -> int:
        with self._lock:
            failures = self._prune(key, monotonic())
            if not failures:
                return 0
            return max(1, int(failures[0] + self.window_seconds - monotonic()))

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()
