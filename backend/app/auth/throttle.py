"""Throttle failed sign-ins per client IP.

Account lockout alone protects one account from password guessing,
but it also lets anyone lock any user out by sending wrong passwords
for their username, and an attacker can rotate usernames to guess
across every account. Counting failures per IP limits both: after
AUTH_MAX_FAILED_LOGINS_PER_IP failures inside the window, that IP is
refused (429) before its attempt is checked, so it can no longer
guess passwords or push other accounts into lockout.

Only failures count, and a successful login does not clear them, so
an attacker cannot reset the counter by signing in to their own
account in between.

State is in process memory, like the chat rate limiter: correct for
one API process. Several workers or replicas need a shared store
(Redis) instead.
"""

import math
import threading
import time
from collections import defaultdict, deque

from app.core.config import settings


class FailedLoginThrottle:
    def __init__(self, max_failures: int, window_seconds: float):
        self.max_failures = max_failures
        self.window = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        # The login route is sync (runs in the threadpool): thread lock.
        self._lock = threading.Lock()

    def _prune(self, key: str, now: float) -> deque[float]:
        failures = self._failures[key]
        while failures and now - failures[0] >= self.window:
            failures.popleft()
        if not failures:
            self._failures.pop(key, None)
        return failures

    def retry_after(self, key: str | None) -> int:
        """Seconds until this IP may try again; 0 if it may try now."""

        if not key:
            return 0
        with self._lock:
            now = time.monotonic()
            failures = self._prune(key, now)
            if len(failures) < self.max_failures:
                return 0
            return max(math.ceil(self.window - (now - failures[0])), 1)

    def record_failure(self, key: str | None) -> None:
        if not key:
            return
        with self._lock:
            self._failures[key].append(time.monotonic())

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()


login_throttle = FailedLoginThrottle(
    max_failures=settings.AUTH_MAX_FAILED_LOGINS_PER_IP,
    window_seconds=settings.AUTH_IP_WINDOW_MINUTES * 60,
)
