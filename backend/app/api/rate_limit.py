"""Per-user rate limiting for the expensive endpoints (chat, RAG).

Each chat turn runs local LLMs for up to minutes, so a handful of
requests can saturate the machine. Two limits per user:

- requests per minute (sliding window), and
- requests running at the same time.

Over a limit the API answers 429 with a Retry-After header.

State is shared through Redis when REDIS_URL is set, so the limits
hold across every API process; otherwise it is in process memory,
which is correct for one process (see app/core/shared_store.py).
"""

import asyncio
import logging
import math
import time
import uuid
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, HTTPException, status

from app.api.deps import get_current_user
from app.auth.context import UserContext
from app.core import shared_store
from app.core.config import settings

logger = logging.getLogger(__name__)

CONCURRENT_RETRY_AFTER = 5
CONCURRENT_MESSAGE = "You already have a request in progress. Please wait for it to finish."
RATE_MESSAGE = "Too many requests. Please wait a moment and try again."


class RateLimitExceeded(HTTPException):
    def __init__(self, message: str, retry_after: int):
        super().__init__(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=message,
            headers={"Retry-After": str(max(retry_after, 1))},
        )


class RateLimiter:
    def __init__(self, per_minute: int, max_concurrent: int, window_seconds: float = 60.0):
        self.per_minute = per_minute
        self.max_concurrent = max_concurrent
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._running: dict[str, int] = defaultdict(int)
        self._lock = asyncio.Lock()

    async def acquire(self, key: str) -> None:
        async with self._lock:
            now = time.monotonic()
            hits = self._hits[key]
            while hits and now - hits[0] >= self.window:
                hits.popleft()

            if self._running[key] >= self.max_concurrent:
                raise RateLimitExceeded(CONCURRENT_MESSAGE, retry_after=CONCURRENT_RETRY_AFTER)

            if len(hits) >= self.per_minute:
                retry_after = math.ceil(self.window - (now - hits[0]))
                raise RateLimitExceeded(RATE_MESSAGE, retry_after=retry_after)

            hits.append(now)
            self._running[key] += 1

    async def release(self, key: str) -> None:
        async with self._lock:
            self._running[key] = max(self._running[key] - 1, 0)
            if not self._running[key] and not self._hits[key]:
                self._running.pop(key, None)
                self._hits.pop(key, None)

    @asynccontextmanager
    async def slot(self, key: str) -> AsyncIterator[None]:
        await self.acquire(key)
        try:
            yield
        finally:
            await self.release(key)

    def reset(self) -> None:
        self._hits.clear()
        self._running.clear()


# Atomic check-and-take of one slot. Redis time is used so every API
# process agrees on the clock. Returns {0, 0} when taken, or
# {1 = too many running | 2 = too many per window, retry_after_seconds}.
_ACQUIRE = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local window = tonumber(ARGV[1])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now - window)
if tonumber(redis.call('GET', KEYS[2]) or '0') >= tonumber(ARGV[3]) then
  return {1, 0}
end
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[2]) then
  local oldest = redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')
  return {2, math.max(math.ceil((tonumber(oldest[2]) + window - now) / 1000), 1)}
end
redis.call('ZADD', KEYS[1], now, ARGV[5])
redis.call('PEXPIRE', KEYS[1], window)
redis.call('INCR', KEYS[2])
redis.call('EXPIRE', KEYS[2], tonumber(ARGV[4]))
return {0, 0}
"""

_RELEASE = """
if tonumber(redis.call('DECR', KEYS[1])) <= 0 then
  redis.call('DEL', KEYS[1])
end
"""


class RedisRateLimiter:
    """The same two limits, counted in Redis across all API processes.

    The running-request counter expires after running_ttl seconds, so a
    process that dies mid-request cannot keep a user's slot forever.
    If Redis fails, requests are let through and an error is logged.
    """

    def __init__(
        self,
        client,
        name: str,
        per_minute: int,
        max_concurrent: int,
        window_seconds: float = 60.0,
        running_ttl_seconds: int = 900,
    ):
        self.client = client
        self.name = name
        self.per_minute = per_minute
        self.max_concurrent = max_concurrent
        self.window_ms = int(window_seconds * 1000)
        self.running_ttl = running_ttl_seconds
        self._acquire = client.register_script(_ACQUIRE)
        self._release = client.register_script(_RELEASE)

    def _keys(self, key: str) -> list[str]:
        return [
            shared_store.key("ratelimit", self.name, "hits", key),
            shared_store.key("ratelimit", self.name, "running", key),
        ]

    def _acquire_sync(self, key: str) -> list[int]:
        return self._acquire(
            keys=self._keys(key),
            args=[
                self.window_ms,
                self.per_minute,
                self.max_concurrent,
                self.running_ttl,
                uuid.uuid4().hex,
            ],
        )

    async def acquire(self, key: str) -> None:
        try:
            outcome, retry_after = await asyncio.to_thread(self._acquire_sync, key)
        except Exception:
            logger.exception("Rate limiter: Redis unavailable, letting the request through")
            return

        if outcome == 1:
            raise RateLimitExceeded(CONCURRENT_MESSAGE, retry_after=CONCURRENT_RETRY_AFTER)
        if outcome == 2:
            raise RateLimitExceeded(RATE_MESSAGE, retry_after=int(retry_after))

    async def release(self, key: str) -> None:
        try:
            await asyncio.to_thread(self._release, keys=[self._keys(key)[1]])
        except Exception:
            logger.exception("Rate limiter: could not release a slot in Redis")

    @asynccontextmanager
    async def slot(self, key: str) -> AsyncIterator[None]:
        await self.acquire(key)
        try:
            yield
        finally:
            await self.release(key)

    def reset(self) -> None:
        pattern = shared_store.key("ratelimit", self.name, "*")
        for found in self.client.scan_iter(match=pattern):
            self.client.delete(found)


def build_rate_limiter(name: str, per_minute: int, max_concurrent: int):
    client = shared_store.get_redis()
    if client is None:
        return RateLimiter(per_minute=per_minute, max_concurrent=max_concurrent)
    return RedisRateLimiter(
        client,
        name,
        per_minute=per_minute,
        max_concurrent=max_concurrent,
        # A chat request can run this long; after it a held slot frees itself.
        running_ttl_seconds=int(settings.CHAT_REQUEST_TIMEOUT_SECONDS) + 60,
    )


chat_limiter = build_rate_limiter(
    "chat",
    per_minute=settings.CHAT_RATE_LIMIT_PER_MINUTE,
    max_concurrent=settings.CHAT_MAX_CONCURRENT_PER_USER,
)


async def chat_rate_limit(
    user: UserContext = Depends(get_current_user),
) -> AsyncIterator[UserContext]:
    """Dependency for request/response endpoints: holds one of the
    user's slots while the endpoint runs. The streaming endpoint takes
    and releases its slot itself, around the stream."""

    async with chat_limiter.slot(str(user.user_id)):
        yield user


speech_limiter = build_rate_limiter(
    "speech",
    per_minute=settings.SPEECH_RATE_LIMIT_PER_MINUTE,
    max_concurrent=1,
)


async def speech_rate_limit(
    user: UserContext = Depends(get_current_user),
) -> AsyncIterator[UserContext]:
    """One recording at a time per person, on its own count: talking
    does not use up the person's questions."""

    async with speech_limiter.slot(str(user.user_id)):
        yield user
