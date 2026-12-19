"""Rate limits and the login throttle shared through Redis.

Needs a Redis server: set TEST_REDIS_URL (CI runs one). Skipped
otherwise. Two limiter objects stand in for two API processes: they
share nothing but Redis.
"""

import asyncio
import os
import uuid

import pytest

from app.api.rate_limit import RateLimitExceeded, RedisRateLimiter
from app.auth.throttle import RedisFailedLoginThrottle
from app.core import shared_store
from app.core.config import settings

REDIS_URL = os.environ.get("TEST_REDIS_URL", "")

pytestmark = pytest.mark.skipif(not REDIS_URL, reason="TEST_REDIS_URL not set")


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "REDIS_KEY_PREFIX", f"nexora-test-{uuid.uuid4().hex[:8]}:")
    client = shared_store.make_client(REDIS_URL)
    yield client
    for key in client.scan_iter(match=settings.REDIS_KEY_PREFIX + "*"):
        client.delete(key)


def two_processes(client, **limits):
    return (
        RedisRateLimiter(client, "chat", **limits),
        RedisRateLimiter(client, "chat", **limits),
    )


def test_per_minute_limit_is_shared_across_processes(client):
    first, second = two_processes(client, per_minute=3, max_concurrent=10)

    async def scenario():
        await first.acquire("u1")
        await second.acquire("u1")
        await first.acquire("u1")
        with pytest.raises(RateLimitExceeded) as exc:
            await second.acquire("u1")
        assert exc.value.status_code == 429
        assert 1 <= int(exc.value.headers["Retry-After"]) <= 60
        # Other users are not affected.
        await second.acquire("u2")

    asyncio.run(scenario())


def test_concurrent_limit_is_shared_and_released(client):
    first, second = two_processes(client, per_minute=100, max_concurrent=1)

    async def scenario():
        async with first.slot("u1"):
            with pytest.raises(RateLimitExceeded) as exc:
                await second.acquire("u1")
            assert "in progress" in exc.value.detail
        # Released by the first process: the second may run now.
        async with second.slot("u1"):
            pass

    asyncio.run(scenario())


def test_window_slides(client):
    limiter = RedisRateLimiter(client, "chat", per_minute=1, max_concurrent=5, window_seconds=0.5)

    async def scenario():
        await limiter.acquire("u1")
        with pytest.raises(RateLimitExceeded):
            await limiter.acquire("u1")
        await asyncio.sleep(0.7)
        await limiter.acquire("u1")

    asyncio.run(scenario())


def test_slot_of_a_crashed_process_expires(client):
    limiter = RedisRateLimiter(
        client, "chat", per_minute=100, max_concurrent=1, running_ttl_seconds=1
    )

    async def scenario():
        await limiter.acquire("u1")  # never released: the process "died"
        with pytest.raises(RateLimitExceeded):
            await limiter.acquire("u1")
        await asyncio.sleep(1.3)
        await limiter.acquire("u1")

    asyncio.run(scenario())


def test_login_failures_are_counted_across_processes(client):
    first = RedisFailedLoginThrottle(client, max_failures=3, window_seconds=60)
    second = RedisFailedLoginThrottle(client, max_failures=3, window_seconds=60)

    first.record_failure("10.0.0.1")
    second.record_failure("10.0.0.1")
    assert first.retry_after("10.0.0.1") == 0
    first.record_failure("10.0.0.1")

    assert 1 <= second.retry_after("10.0.0.1") <= 60
    assert second.retry_after("10.0.0.2") == 0


def test_redis_outage_lets_requests_through(monkeypatch):
    dead = shared_store.make_client("redis://127.0.0.1:1/0")
    limiter = RedisRateLimiter(dead, "chat", per_minute=1, max_concurrent=1)
    throttle = RedisFailedLoginThrottle(dead, max_failures=1, window_seconds=60)

    async def scenario():
        async with limiter.slot("u1"):
            pass

    asyncio.run(scenario())
    throttle.record_failure("10.0.0.1")
    assert throttle.retry_after("10.0.0.1") == 0


def test_startup_refuses_unreachable_redis(monkeypatch):
    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:1/0")
    shared_store.get_redis.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="not reachable"):
            shared_store.check_shared_store()
    finally:
        shared_store.get_redis.cache_clear()


def test_api_uses_redis_when_configured(monkeypatch, client):
    """With REDIS_URL set, two app instances share one user's chat limit."""

    from app.api import rate_limit

    monkeypatch.setattr(settings, "REDIS_URL", REDIS_URL)
    shared_store.get_redis.cache_clear()
    try:
        limiter = rate_limit.build_rate_limiter("chat", per_minute=1, max_concurrent=1)
        assert isinstance(limiter, RedisRateLimiter)
    finally:
        shared_store.get_redis.cache_clear()
