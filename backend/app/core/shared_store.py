"""Redis, the store shared by every API process (optional).

Rate limits and the failed-login throttle must count across all API
processes: with two workers and in-memory counters, each worker would
allow the full limit. When REDIS_URL is set, both use Redis; without
it they fall back to process memory, which is correct for a single
process (local development).

When REDIS_URL is set Redis is required: the API refuses to start if
it cannot reach it (check_shared_store), because silently falling
back would quietly multiply the limits. If Redis fails later, the
limiters let requests through and log an error (fail open), so a
Redis outage does not take the whole API down; /health/ready reports
it.

One synchronous client (thread-safe connection pool) serves both the
sync login route and the async chat limiter (through a thread), so no
connection is tied to one event loop.
"""

from __future__ import annotations

import logging
from functools import lru_cache

from app.core.config import settings

logger = logging.getLogger(__name__)

SOCKET_TIMEOUT_SECONDS = 2.0


def make_client(url: str):
    """A Redis client that gives up quickly.

    No retries with backoff: during an outage the limiters fail open,
    and every request should pay at most one short timeout for that,
    not several seconds of retries.
    """

    import redis
    from redis.backoff import NoBackoff
    from redis.retry import Retry

    return redis.Redis.from_url(
        url,
        socket_timeout=SOCKET_TIMEOUT_SECONDS,
        socket_connect_timeout=SOCKET_TIMEOUT_SECONDS,
        retry=Retry(NoBackoff(), 0),
        decode_responses=True,
    )


@lru_cache(maxsize=1)
def get_redis():
    """The shared Redis client, or None when REDIS_URL is not set."""

    if not settings.REDIS_URL:
        return None
    return make_client(settings.REDIS_URL)


def key(*parts: str) -> str:
    return settings.REDIS_KEY_PREFIX + ":".join(parts)


def check_shared_store() -> None:
    """Fail startup when REDIS_URL is set but Redis cannot be reached."""

    client = get_redis()
    if client is None:
        logger.warning(
            "REDIS_URL is not set: rate limits and the login throttle are "
            "per process. Set REDIS_URL when running more than one API process."
        )
        return

    try:
        client.ping()
    except Exception as exc:
        raise RuntimeError(
            f"REDIS_URL is set but Redis is not reachable: {type(exc).__name__}: {exc}"
        ) from exc
