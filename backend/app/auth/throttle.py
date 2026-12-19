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

State is shared through Redis when REDIS_URL is set, so every API
process counts the same failures; otherwise it is in process memory
(one process). See app/core/shared_store.py.
"""

import logging
import math
import threading
import time
import uuid
from collections import defaultdict, deque

from app.core import shared_store
from app.core.config import settings

logger = logging.getLogger(__name__)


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


_RETRY_AFTER = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local window = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
if redis.call('ZCARD', KEYS[1]) < tonumber(ARGV[2]) then
  return 0
end
local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
return math.max(math.ceil((tonumber(oldest[2]) + window - now) / 1000), 1)
"""

_RECORD = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
redis.call('ZADD', KEYS[1], now, ARGV[2])
redis.call('PEXPIRE', KEYS[1], tonumber(ARGV[1]))
"""


class RedisFailedLoginThrottle:
    """The same throttle, counted in Redis across all API processes.

    If Redis fails, sign-ins are not throttled (account lockout still
    applies) and an error is logged.
    """

    def __init__(
        self, client, max_failures: int, window_seconds: float, name: str = "login_failures"
    ):
        self.client = client
        self.name = name
        self.max_failures = max_failures
        self.window_ms = int(window_seconds * 1000)
        self._retry_after = client.register_script(_RETRY_AFTER)
        self._record = client.register_script(_RECORD)

    def _key(self, ip: str) -> str:
        return shared_store.key(self.name, ip)

    def retry_after(self, key: str | None) -> int:
        if not key:
            return 0
        try:
            return int(
                self._retry_after(keys=[self._key(key)], args=[self.window_ms, self.max_failures])
            )
        except Exception:
            logger.exception("Login throttle: Redis unavailable, not throttling")
            return 0

    def record_failure(self, key: str | None) -> None:
        if not key:
            return
        try:
            self._record(keys=[self._key(key)], args=[self.window_ms, uuid.uuid4().hex])
        except Exception:
            logger.exception("Login throttle: could not record a failure in Redis")

    def reset(self) -> None:
        for found in self.client.scan_iter(match=shared_store.key(self.name, "*")):
            self.client.delete(found)


def build_login_throttle(max_failures: int, window_seconds: float, name: str = "login_failures"):
    """A counter of events per key inside a sliding window.

    name keeps each counter's keys apart in Redis.
    """

    client = shared_store.get_redis()
    if client is None:
        return FailedLoginThrottle(max_failures, window_seconds)
    return RedisFailedLoginThrottle(client, max_failures, window_seconds, name)


login_throttle = build_login_throttle(
    max_failures=settings.AUTH_MAX_FAILED_LOGINS_PER_IP,
    window_seconds=settings.AUTH_IP_WINDOW_MINUTES * 60,
)

# Password reset requests: every request counts (not only failures),
# per client IP and per email address. See app/auth/links.py.
reset_ip_throttle = build_login_throttle(
    max_failures=settings.PASSWORD_RESET_MAX_PER_IP,
    window_seconds=settings.AUTH_IP_WINDOW_MINUTES * 60,
    name="reset_ip",
)
reset_account_throttle = build_login_throttle(
    max_failures=settings.PASSWORD_RESET_MAX_PER_ACCOUNT,
    window_seconds=3600,
    name="reset_account",
)
