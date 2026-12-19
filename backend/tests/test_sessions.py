"""Sign-in sessions: refresh rotation, reuse detection and logout.

Uses the real database with a temporary ERP user that the fixture
creates and removes.
"""

from contextlib import asynccontextmanager
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.auth import service
from app.core.config import settings
from app.database.connection import SessionLocal, engine
from app.database.models import AuthSession
from app.main import API_PREFIX, create_app

pytestmark = pytest.mark.db

USERNAME = "pytest-session-user"
PASSWORD = "pytest-Session-Pass-123"
NEW_PASSWORD = "pytest-Session-Pass-456"
AUTH = f"{API_PREFIX}/auth"


@asynccontextmanager
async def no_runtime(app):
    yield


@pytest.fixture
def account():
    """A temporary ERP user with NEXORA credentials."""

    with engine.begin() as conn:
        department_id = conn.execute(
            text("SELECT id FROM departments ORDER BY id LIMIT 1")
        ).scalar_one()
        user_id = conn.execute(
            text(
                "INSERT INTO users (department_id, email, password_hash, role, username) "
                "VALUES (:d, :e, '', 'sales', :u) RETURNING id"
            ),
            {"d": department_id, "e": f"{USERNAME}@example.test", "u": USERNAME},
        ).scalar_one()

    service.set_password(USERNAME, PASSWORD)
    yield user_id

    with engine.begin() as conn:
        conn.execute(text("DELETE FROM app_auth_sessions WHERE user_id = :i"), {"i": user_id})
        conn.execute(text("DELETE FROM app_user_credentials WHERE user_id = :i"), {"i": user_id})
        conn.execute(
            text("DELETE FROM app_audit_log WHERE user_id = :s OR username = :u"),
            {"s": str(user_id), "u": USERNAME},
        )
        conn.execute(text("DELETE FROM users WHERE id = :i"), {"i": user_id})


@pytest.fixture
def client(monkeypatch):
    # TestClient talks plain http; let the refresh cookie through.
    monkeypatch.setattr(settings, "REFRESH_COOKIE_SECURE", False)
    with TestClient(create_app(no_runtime)) as test_client:
        yield test_client


def login(client, *, in_body=True):
    # Most tests act as a non-browser client, which asks for the
    # refresh token in the body; in_body=False is a browser.
    headers = {"X-Token-Delivery": "body"} if in_body else {}
    response = client.post(
        f"{AUTH}/login", data={"username": USERNAME, "password": PASSWORD}, headers=headers
    )
    assert response.status_code == 200
    return response.json()


def me(client, access_token):
    return client.get(f"{AUTH}/me", headers={"Authorization": f"Bearer {access_token}"})


def test_login_returns_short_access_and_refresh_token(client, account):
    tokens = login(client)

    assert tokens["expires_in"] == settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    assert tokens["refresh_token"]
    assert me(client, tokens["access_token"]).status_code == 200

    cookie = client.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert cookie == tokens["refresh_token"]


def test_refresh_rotates_the_refresh_token(client, account):
    first = login(client)

    response = client.post(f"{AUTH}/refresh", json={"refresh_token": first["refresh_token"]})
    second = response.json()

    assert response.status_code == 200
    assert second["refresh_token"] != first["refresh_token"]
    assert me(client, second["access_token"]).status_code == 200


def test_refresh_from_cookie(client, account):
    login(client)

    response = client.post(f"{AUTH}/refresh")

    assert response.status_code == 200
    assert me(client, response.json()["access_token"]).status_code == 200


def test_a_browser_never_sees_its_refresh_token(client, account):
    # Without X-Token-Delivery the token is only in the httpOnly cookie,
    # so a script injected into the page can't read it from a response.
    tokens = login(client, in_body=False)
    first_cookie = client.cookies.get(settings.REFRESH_COOKIE_NAME)
    assert tokens["refresh_token"] is None
    assert first_cookie

    # Renewed from the cookie: the new token goes to the cookie only,
    # even if the request asks for the body.
    response = client.post(f"{AUTH}/refresh", headers={"X-Token-Delivery": "body"})
    assert response.status_code == 200
    assert response.json()["refresh_token"] is None
    assert client.cookies.get(settings.REFRESH_COOKIE_NAME) not in (None, first_cookie)


def test_reused_refresh_token_ends_the_session(client, account):
    first = login(client)
    second = client.post(f"{AUTH}/refresh", json={"refresh_token": first["refresh_token"]}).json()

    # The old token again: a copy is in someone else's hands.
    replay = client.post(f"{AUTH}/refresh", json={"refresh_token": first["refresh_token"]})
    assert replay.status_code == 401

    # Both the attacker's and the real user's tokens are now dead.
    assert me(client, second["access_token"]).status_code == 401
    assert (
        client.post(f"{AUTH}/refresh", json={"refresh_token": second["refresh_token"]}).status_code
        == 401
    )


def test_logout_ends_access_and_refresh_immediately(client, account):
    tokens = login(client)
    headers = {"Authorization": f"Bearer {tokens['access_token']}"}

    assert client.post(f"{AUTH}/logout", headers=headers).status_code == 204

    assert me(client, tokens["access_token"]).status_code == 401
    assert (
        client.post(f"{AUTH}/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )


def test_logout_all_ends_every_device(client, account):
    laptop = login(client)
    phone = login(client)

    response = client.post(
        f"{AUTH}/logout-all",
        headers={"Authorization": f"Bearer {laptop['access_token']}"},
    )

    assert response.json()["sessions_revoked"] == 2
    assert me(client, laptop["access_token"]).status_code == 401
    assert me(client, phone["access_token"]).status_code == 401


def test_password_change_ends_sessions(client, account):
    tokens = login(client)

    response = client.post(
        f"{AUTH}/change-password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
        headers={"Authorization": f"Bearer {tokens['access_token']}"},
    )

    assert response.status_code == 204
    assert (
        client.post(f"{AUTH}/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code
        == 401
    )


def test_expired_session_cannot_refresh(client, account):
    tokens = login(client)

    with SessionLocal() as db:
        session = db.query(AuthSession).filter_by(user_id=account).one()
        session.expires_at = session.created_at - timedelta(seconds=1)
        db.commit()

    response = client.post(f"{AUTH}/refresh", json={"refresh_token": tokens["refresh_token"]})

    assert response.status_code == 401
    assert me(client, tokens["access_token"]).status_code == 401


def test_unknown_refresh_token_rejected(client, account):
    response = client.post(f"{AUTH}/refresh", json={"refresh_token": "not-a-real-token"})

    assert response.status_code == 401
