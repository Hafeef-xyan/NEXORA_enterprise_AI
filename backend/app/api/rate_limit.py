"""Per-user rate limiting for the expensive endpoints (chat, RAG).

Each chat turn runs local LLMs for up to minutes, so a handful of
requests can saturate the machine. Two limits per user:

- requests per minute (sliding window), and
- requests running at the same time.

Over a limit the API answers 429 with a Retry-After header.

State is in process memory: correct for one API process. Running
several workers or replicas needs a shared store (Redis) instead.
"""

import asyncio
import math
import time
from collections import defaultdict, deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import Depends, HTTPException, status

from app.api.deps import get_current_user
from app.auth.context import UserContext
from app.core.config import settings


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
                raise RateLimitExceeded(
                    "You already have a request in progress. Please wait for it to finish.",
                    retry_after=5,
                )

            if len(hits) >= self.per_minute:
                retry_after = math.ceil(self.window - (now - hits[0]))
                raise RateLimitExceeded(
                    "Too many requests. Please wait a moment and try again.",
                    retry_after=retry_after,
                )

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


chat_limiter = RateLimiter(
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
