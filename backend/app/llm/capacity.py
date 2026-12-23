"""One limit on model work across all users.

The per-user limits (app/api/rate_limit.py) stop one person from
flooding the API, but many people asking at once can still queue more
work on the GPU than it can finish: every answer then slows down until
requests time out. This admits at most MODEL_MAX_CONCURRENT_TURNS chat
turns and document questions at a time. Up to MODEL_QUEUE_MAX more wait
their turn, first come first served, for at most
MODEL_QUEUE_MAX_WAIT_SECONDS. Past that the API answers 503 with a
Retry-After estimated from how long recent turns took.

The limit is per API process. The stack runs one process; when
running several, divide the limit between them.
"""

import asyncio
import math
import time
from collections import deque
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import HTTPException, status

from app.core.config import settings
from app.core.metrics import (
    MODEL_ADMISSIONS,
    MODEL_QUEUE_WAIT,
    MODEL_TURNS_LIMIT,
    MODEL_TURNS_QUEUED,
    MODEL_TURNS_RUNNING,
)

BUSY_MESSAGE = (
    "NEXORA is answering as many questions as it can right now. Please try again shortly."
)
# Until turns have been timed, assume a typical one takes this long.
DEFAULT_TURN_SECONDS = 20.0
MIN_RETRY_AFTER = 5
MAX_RETRY_AFTER = 300


class ModelBusy(HTTPException):
    """503: no model capacity now; Retry-After says when to ask again.
    The error code is "busy", so clients can tell it from an outage."""

    code = "busy"

    def __init__(self, retry_after: int):
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=BUSY_MESSAGE,
            headers={"Retry-After": str(retry_after)},
        )


class ModelCapacity:
    def __init__(self, max_running: int, max_queued: int, max_wait_seconds: float):
        self.max_running = max_running
        self.max_queued = max_queued
        self.max_wait = max_wait_seconds
        self.running = 0
        self._waiters: deque[asyncio.Future[None]] = deque()
        # Average turn time, updated as turns finish (moving average).
        self.turn_seconds = DEFAULT_TURN_SECONDS
        MODEL_TURNS_LIMIT.set(max_running)
        self._report()

    @property
    def queued(self) -> int:
        return len(self._waiters)

    def retry_after(self) -> int:
        """Seconds until a slot is likely free for one more request."""

        if not self.max_running:
            return MIN_RETRY_AFTER
        ahead = self.queued + 1
        estimate = self.turn_seconds * ahead / self.max_running
        return max(MIN_RETRY_AFTER, min(MAX_RETRY_AFTER, math.ceil(estimate)))

    def _report(self) -> None:
        MODEL_TURNS_RUNNING.set(self.running)
        MODEL_TURNS_QUEUED.set(self.queued)

    async def acquire(self) -> None:
        if self.running < self.max_running and not self._waiters:
            self.running += 1
            MODEL_ADMISSIONS.labels("admitted").inc()
            MODEL_QUEUE_WAIT.observe(0)
            self._report()
            return

        if self.queued >= self.max_queued:
            MODEL_ADMISSIONS.labels("rejected").inc()
            raise ModelBusy(self.retry_after())

        waiter: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiters.append(waiter)
        self._report()
        started = time.monotonic()
        try:
            await asyncio.wait_for(asyncio.shield(waiter), timeout=self.max_wait)
        except TimeoutError:
            if waiter.done() and not waiter.cancelled():
                # Handed a slot at the last moment: give it on.
                self._release_slot()
            else:
                waiter.cancel()
            MODEL_ADMISSIONS.labels("timed_out").inc()
            raise ModelBusy(self.retry_after()) from None
        except BaseException:
            # The client left while waiting.
            if waiter.done() and not waiter.cancelled():
                self._release_slot()
            else:
                waiter.cancel()
            raise
        finally:
            if waiter in self._waiters:
                self._waiters.remove(waiter)
            self._report()

        MODEL_ADMISSIONS.labels("queued").inc()
        MODEL_QUEUE_WAIT.observe(time.monotonic() - started)

    def release(self, seconds: float | None = None) -> None:
        """Free a slot; seconds is how long the turn ran, for Retry-After."""

        if seconds is not None:
            self.turn_seconds = 0.8 * self.turn_seconds + 0.2 * seconds
        self._release_slot()

    def _release_slot(self) -> None:
        # The slot passes straight to the next waiter still waiting, so
        # nobody can jump the queue between release and wake-up.
        while self._waiters:
            waiter = self._waiters.popleft()
            if not waiter.done():
                waiter.set_result(None)
                self._report()
                return
        self.running = max(self.running - 1, 0)
        self._report()

    @asynccontextmanager
    async def slot(self) -> AsyncIterator[None]:
        if not self.max_running:
            yield
            return
        await self.acquire()
        started = time.monotonic()
        try:
            yield
        finally:
            self.release(time.monotonic() - started)

    async def take(self) -> Slot:
        """A slot held until Slot.release(), for a response that outlives
        the endpoint function (the chat stream)."""

        if self.max_running:
            await self.acquire()
        return Slot(self)


class Slot:
    def __init__(self, capacity: ModelCapacity):
        self.capacity = capacity
        self.started = time.monotonic()
        self.held = bool(capacity.max_running)

    def release(self) -> None:
        if self.held:
            self.held = False
            self.capacity.release(time.monotonic() - self.started)


model_capacity = ModelCapacity(
    max_running=settings.MODEL_MAX_CONCURRENT_TURNS,
    max_queued=settings.MODEL_QUEUE_MAX,
    max_wait_seconds=settings.MODEL_QUEUE_MAX_WAIT_SECONDS,
)


async def model_slot() -> AsyncIterator[None]:
    """Dependency for request/response endpoints that run the models."""

    async with model_capacity.slot():
        yield
