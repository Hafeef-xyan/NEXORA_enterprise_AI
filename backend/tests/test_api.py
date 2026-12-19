"""API shell: routes, error shape, request IDs, CORS, health, limits."""

import asyncio
from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient

from app.api.deps import get_current_user, get_optional_user
from app.api.rate_limit import RateLimiter, RateLimitExceeded
from app.api.routes import health
from app.auth import service as auth_service
from app.auth.throttle import FailedLoginThrottle, login_throttle
from app.main import API_PREFIX, create_app
from app.services import audit_service
from tests.conftest import make_user


@asynccontextmanager
async def no_runtime(app):
    yield


@pytest.fixture
def client():
    app = create_app(no_runtime)
    with TestClient(app, raise_server_exceptions=False) as test_client:
        test_client.app = app
        yield test_client


def test_every_api_route_is_versioned():
    app = create_app(no_runtime)
    paths = set(app.openapi()["paths"])
    unversioned = {path for path in paths if not path.startswith(API_PREFIX)}
    assert not unversioned
    assert f"{API_PREFIX}/health" in paths
    assert f"{API_PREFIX}/data/tables" in paths


def test_liveness(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_request_id_generated_or_kept(client):
    generated = client.get("/api/v1/health").headers["x-request-id"]
    assert len(generated) == 32

    kept = client.get("/api/v1/health", headers={"X-Request-ID": "trace-42"})
    assert kept.headers["x-request-id"] == "trace-42"

    # Unsafe values are replaced, not echoed.
    replaced = client.get("/api/v1/health", headers={"X-Request-ID": "<script>"})
    assert replaced.headers["x-request-id"] != "<script>"


def test_not_found_shape(client):
    response = client.get("/api/v1/does-not-exist")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["request_id"] == response.headers["x-request-id"]


def test_unauthenticated_shape(client):
    response = client.get("/api/v1/conversations")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
    assert response.headers["www-authenticate"] == "Bearer"


def test_unexpected_error_hides_details(client):
    @client.app.get("/api/v1/_explode")
    def explode():
        raise RuntimeError("password=hunter2 at db-host")

    response = client.get("/api/v1/_explode")
    assert response.status_code == 500
    assert "hunter2" not in response.text
    assert response.json()["error"]["code"] == "internal_error"
    assert response.headers["x-request-id"]


def test_cors_allows_frontend_only(client):
    preflight = {"Access-Control-Request-Method": "POST"}

    allowed = client.options(
        "/api/v1/chat", headers={"Origin": "http://localhost:5173", **preflight}
    )
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:5173"

    blocked = client.options(
        "/api/v1/chat", headers={"Origin": "https://evil.example", **preflight}
    )
    assert "access-control-allow-origin" not in blocked.headers


def test_cors_lets_the_frontend_send_the_refresh_cookie(client):
    response = client.options(
        "/api/v1/auth/refresh",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
        },
    )

    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
    assert response.headers["access-control-allow-credentials"] == "true"


def _as(client, role):
    client.app.dependency_overrides[get_optional_user] = lambda: make_user(role)


def test_readiness_reports_each_component(client, monkeypatch):
    _as(client, "admin")

    async def ok():
        return {}

    async def down():
        raise RuntimeError("models not installed: qwen3:8b")

    monkeypatch.setattr(health, "_check_database", dict)
    monkeypatch.setattr(health, "_check_pgvector", lambda: {"chunks": 1})
    monkeypatch.setattr(health, "_check_ollama", down)
    monkeypatch.setattr(health, "_check_mcp", lambda request: ok())
    monkeypatch.setattr(health, "_check_rag", lambda request: ok())

    response = client.get("/api/v1/health/ready")
    body = response.json()

    assert response.status_code == 503
    assert body["status"] == "unavailable"
    assert body["components"]["database"]["status"] == "ok"
    assert body["components"]["ollama"] == {
        "status": "error",
        "reason": "models not installed: qwen3:8b",
        "latency_ms": body["components"]["ollama"]["latency_ms"],
    }


def test_readiness_without_runtime_is_unavailable(client):
    _as(client, "admin")
    body = client.get("/api/v1/health/ready").json()
    assert body["components"]["mcp"]["status"] == "error"
    assert body["components"]["rag"]["status"] == "error"


@pytest.mark.parametrize("role", [None, "sales"])
def test_readiness_details_need_audit_read(client, role):
    # Probes and load balancers see only the overall status: model
    # names, versions and document counts are for administrators.
    if role:
        _as(client, role)
    response = client.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}


def test_api_responses_are_not_cached(client):
    response = client.get("/api/v1/health")
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.db
def test_raw_data_requires_data_permission(client, cleanup_test_rows):
    client.app.dependency_overrides[get_current_user] = lambda: make_user("hr")
    denied = client.get("/api/v1/data/tables")
    assert denied.status_code == 403
    assert denied.json()["error"]["code"] == "forbidden"

    client.app.dependency_overrides[get_current_user] = lambda: make_user("admin")
    allowed = client.get("/api/v1/data/tables")
    assert allowed.status_code == 200
    assert allowed.json()["count"] > 0


# --- Rate limiter unit tests -------------------------------------------------


def test_rate_limiter_window_and_concurrency():
    async def scenario():
        limiter = RateLimiter(per_minute=2, max_concurrent=1)

        async with limiter.slot("alice"):
            # Concurrency: a second request while the first runs.
            with pytest.raises(RateLimitExceeded):
                await limiter.acquire("alice")
            # Other users are independent.
            async with limiter.slot("bob"):
                pass

        async with limiter.slot("alice"):
            pass

        # Window: two requests used, the third is refused.
        with pytest.raises(RateLimitExceeded) as refused:
            await limiter.acquire("alice")
        assert refused.value.status_code == 429
        assert int(refused.value.headers["Retry-After"]) >= 1

    asyncio.run(scenario())


def test_rate_limiter_window_expires():
    async def scenario():
        limiter = RateLimiter(per_minute=1, max_concurrent=1, window_seconds=0.05)
        async with limiter.slot("alice"):
            pass
        # Generous margin: Windows timers are ~15 ms coarse.
        await asyncio.sleep(0.2)
        async with limiter.slot("alice"):
            pass

    asyncio.run(scenario())


# --- Failed-login throttle per IP ---------------------------------------------


def test_login_throttle_counts_failures_per_ip():
    throttle = FailedLoginThrottle(max_failures=2, window_seconds=60)

    throttle.record_failure("1.1.1.1")
    assert throttle.retry_after("1.1.1.1") == 0
    throttle.record_failure("1.1.1.1")
    assert throttle.retry_after("1.1.1.1") >= 1
    # Other clients are unaffected.
    assert throttle.retry_after("2.2.2.2") == 0


def test_login_throttle_window_expires():
    import time

    throttle = FailedLoginThrottle(max_failures=1, window_seconds=0.05)
    throttle.record_failure("1.1.1.1")
    assert throttle.retry_after("1.1.1.1") >= 1
    time.sleep(0.2)  # generous margin: coarse Windows timers
    assert throttle.retry_after("1.1.1.1") == 0


def test_login_refused_per_ip_before_password_check(client, monkeypatch):
    checked = []

    def wrong_password(login, password, **kwargs):
        checked.append(login)
        raise auth_service.AuthenticationError("wrong password")

    monkeypatch.setattr(auth_service, "authenticate", wrong_password)
    monkeypatch.setattr(audit_service, "record_event", lambda **kwargs: None)
    monkeypatch.setattr(login_throttle, "max_failures", 3)

    # One client guessing across different usernames.
    for name in ("alice", "bob", "carol"):
        response = client.post(
            f"{API_PREFIX}/auth/login",
            data={"username": name, "password": "nope"},
        )
        assert response.status_code == 401

    response = client.post(
        f"{API_PREFIX}/auth/login",
        data={"username": "dave", "password": "nope"},
    )

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) >= 1
    # dave's password was never checked, so his account gains no failure.
    assert checked == ["alice", "bob", "carol"]
