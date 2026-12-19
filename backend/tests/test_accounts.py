"""Account management: password reset, invitations, the Users API, and
the SSO seam. Real database, temporary ERP users; email is captured.
"""

from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.auth import identity, links, security, service
from app.core.config import settings
from app.database.connection import engine
from app.main import API_PREFIX, create_app
from app.services import email_service

pytestmark = pytest.mark.db

PREFIX = "pytest-acct-"
ADMIN = f"{PREFIX}admin"
MEMBER = f"{PREFIX}member"
NEWCOMER = f"{PREFIX}newcomer"
PASSWORD = "pytest-Accounts-Pass-123"
NEW_PASSWORD = "pytest-Accounts-Pass-456"
AUTH = f"{API_PREFIX}/auth"
USERS = f"{API_PREFIX}/admin/users"


@asynccontextmanager
async def no_runtime(app):
    yield


def _cleanup(conn) -> None:
    ids = [
        row.id
        for row in conn.execute(
            text("SELECT id FROM users WHERE username LIKE :p"), {"p": f"{PREFIX}%"}
        )
    ]
    for table in (
        "app_auth_links",
        "app_user_identities",
        "app_user_branches",
        "app_user_access",
        "app_auth_sessions",
        "app_user_credentials",
    ):
        conn.execute(text(f"DELETE FROM {table} WHERE user_id = ANY(:ids)"), {"ids": ids})
    conn.execute(
        text(
            "DELETE FROM app_audit_log WHERE username LIKE :p OR resource LIKE :r OR user_id = ANY(:ids)"
        ),
        {"p": f"{PREFIX}%", "r": f"user:{PREFIX}%", "ids": [str(i) for i in ids]},
    )
    conn.execute(text("DELETE FROM users WHERE id = ANY(:ids)"), {"ids": ids})


@pytest.fixture
def people():
    """An admin and a member with passwords, and a newcomer without."""

    with engine.begin() as conn:
        _cleanup(conn)
        department = conn.execute(
            text("SELECT id FROM departments ORDER BY id LIMIT 1")
        ).scalar_one()
        ids = {}
        for username, role in ((ADMIN, "admin"), (MEMBER, "sales"), (NEWCOMER, "fin")):
            ids[username] = conn.execute(
                text(
                    "INSERT INTO users (department_id, email, password_hash, role, username) "
                    "VALUES (:d, :e, '', :r, :u) RETURNING id"
                ),
                {"d": department, "e": f"{username}@example.test", "r": role, "u": username},
            ).scalar_one()
    service.set_password(ADMIN, PASSWORD)
    service.set_password(MEMBER, PASSWORD)
    yield ids
    with engine.begin() as conn:
        _cleanup(conn)


@pytest.fixture
def outbox(monkeypatch):
    sent: list[email_service.Email] = []
    monkeypatch.setattr(settings, "SMTP_HOST", "mail.test")
    monkeypatch.setattr(email_service, "send", sent.append)
    return sent


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setattr(settings, "REFRESH_COOKIE_SECURE", False)
    with TestClient(create_app(no_runtime)) as test_client:
        yield test_client


def login(client, username, password=PASSWORD):
    return client.post(f"{AUTH}/login", data={"username": username, "password": password})


def bearer(client, username=ADMIN):
    response = login(client, username)
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def token_from(message: email_service.Email) -> str:
    url = next(word for word in message.text.split() if word.startswith("http"))
    fragment = urlsplit(url).fragment
    assert fragment.startswith("token=")
    return fragment.removeprefix("token=")


def forgot(client, email):
    return client.post(f"{AUTH}/forgot-password", json={"email": email})


# --- Password reset by email -------------------------------------------------


def test_reset_reply_is_the_same_for_known_and_unknown_emails(client, people, outbox):
    known = forgot(client, f"{MEMBER}@example.test")
    unknown = forgot(client, f"{PREFIX}nobody@example.test")

    assert known.status_code == unknown.status_code == 202
    assert known.json() == unknown.json()
    assert [m.to for m in outbox] == [f"{MEMBER}@example.test"]


def test_reset_link_is_single_use_hashed_and_in_the_fragment(client, people, outbox):
    forgot(client, f"{MEMBER}@example.test".upper())
    token = token_from(outbox[0])

    url = next(w for w in outbox[0].text.split() if w.startswith("http"))
    assert url.startswith(f"{settings.APP_PUBLIC_URL}/reset-password#token=")
    with engine.connect() as conn:
        stored = conn.execute(
            text("SELECT token_hash FROM app_auth_links WHERE user_id = :i"), {"i": people[MEMBER]}
        ).scalar_one()
    assert stored == security.hash_refresh_token(token)
    assert token not in stored

    inspected = client.post(f"{AUTH}/password-link", json={"token": token})
    assert inspected.status_code == 200
    assert inspected.json()["purpose"] == "password_reset"
    assert inspected.json()["username"] == MEMBER

    session = bearer(client, MEMBER)
    used = client.post(
        f"{AUTH}/password-link/use", json={"token": token, "new_password": NEW_PASSWORD}
    )
    assert used.status_code == 204

    assert client.get(f"{AUTH}/me", headers=session).status_code == 401  # sessions ended
    assert login(client, MEMBER).status_code == 401
    assert login(client, MEMBER, NEW_PASSWORD).status_code == 200
    again = client.post(
        f"{AUTH}/password-link/use", json={"token": token, "new_password": PASSWORD + "x"}
    )
    assert again.status_code == 410
    assert client.post(f"{AUTH}/password-link", json={"token": token}).status_code == 410


def test_reset_link_expires(client, people, outbox):
    forgot(client, f"{MEMBER}@example.test")
    token = token_from(outbox[0])
    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE app_auth_links SET expires_at = now() - interval '1 second' WHERE user_id = :i"
            ),
            {"i": people[MEMBER]},
        )
    response = client.post(
        f"{AUTH}/password-link/use", json={"token": token, "new_password": NEW_PASSWORD}
    )
    assert response.status_code == 410
    assert response.json()["error"]["message"] == links.LINK_UNUSABLE


def test_a_new_link_cancels_the_older_one(client, people, outbox):
    forgot(client, f"{MEMBER}@example.test")
    forgot(client, f"{MEMBER}@example.test")
    first, second = (token_from(m) for m in outbox)

    assert client.post(f"{AUTH}/password-link", json={"token": first}).status_code == 410
    assert client.post(f"{AUTH}/password-link", json={"token": second}).status_code == 200


def test_a_weak_password_does_not_spend_the_link(client, people, outbox):
    forgot(client, f"{MEMBER}@example.test")
    token = token_from(outbox[0])

    weak = client.post(f"{AUTH}/password-link/use", json={"token": token, "new_password": "short"})
    assert weak.status_code == 400
    assert client.post(f"{AUTH}/password-link", json={"token": token}).status_code == 200


def test_reset_requests_are_rate_limited_per_email(client, people, outbox, monkeypatch):
    for _ in range(settings.PASSWORD_RESET_MAX_PER_ACCOUNT + 2):
        assert forgot(client, f"{MEMBER}@example.test").status_code == 202
    assert len(outbox) == settings.PASSWORD_RESET_MAX_PER_ACCOUNT

    with engine.connect() as conn:
        denied = conn.execute(
            text(
                "SELECT count(*) FROM app_audit_log WHERE action = 'password_reset_requested'"
                " AND status = 'denied' AND username = :u"
            ),
            {"u": f"{MEMBER}@example.test"},
        ).scalar_one()
    assert denied == 2


def test_a_disabled_account_gets_no_reset_link(client, people, outbox):
    service.set_active(MEMBER, False)
    assert forgot(client, f"{MEMBER}@example.test").status_code == 202
    assert outbox == []


def test_a_disabled_account_cannot_use_an_earlier_link(client, people, outbox):
    forgot(client, f"{MEMBER}@example.test")
    token = token_from(outbox[0])
    service.set_active(MEMBER, False)

    response = client.post(
        f"{AUTH}/password-link/use", json={"token": token, "new_password": NEW_PASSWORD}
    )
    assert response.status_code == 410


def test_reset_without_email_set_up_still_answers_the_same(client, people, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    assert forgot(client, f"{MEMBER}@example.test").status_code == 202


# --- Invitations -------------------------------------------------------------


def test_an_invitation_sets_up_the_account(client, people, outbox):
    admin = bearer(client)
    newcomer = people[NEWCOMER]
    assert client.get(f"{USERS}/{newcomer}", headers=admin).json()["status"] == "no_login"

    sent = client.post(f"{USERS}/{newcomer}/invite", headers=admin)
    assert sent.status_code == 200, sent.text
    assert outbox[0].to == f"{NEWCOMER}@example.test"
    assert ADMIN in outbox[0].text
    assert NEWCOMER in outbox[0].text
    assert "/welcome#token=" in outbox[0].text
    assert client.get(f"{USERS}/{newcomer}", headers=admin).json()["status"] == "invited"

    token = token_from(outbox[0])
    assert client.post(f"{AUTH}/password-link", json={"token": token}).json()["purpose"] == "invite"
    assert (
        client.post(
            f"{AUTH}/password-link/use", json={"token": token, "new_password": NEW_PASSWORD}
        ).status_code
        == 204
    )

    assert login(client, NEWCOMER, NEW_PASSWORD).status_code == 200
    assert client.get(f"{USERS}/{newcomer}", headers=admin).json()["status"] == "active"


def test_invite_and_reset_link_fit_the_account(client, people, outbox):
    admin = bearer(client)
    assert client.post(f"{USERS}/{people[MEMBER]}/invite", headers=admin).status_code == 409
    assert client.post(f"{USERS}/{people[NEWCOMER]}/reset-link", headers=admin).status_code == 409
    assert client.post(f"{USERS}/{people[MEMBER]}/reset-link", headers=admin).status_code == 200
    assert "/reset-password#token=" in outbox[0].text


def test_inviting_without_email_set_up_says_so(client, people, monkeypatch):
    monkeypatch.setattr(settings, "SMTP_HOST", "")
    response = client.post(f"{USERS}/{people[NEWCOMER]}/invite", headers=bearer(client))
    assert response.status_code == 503
    assert "Email isn't set up" in response.json()["error"]["message"]


def test_a_failed_email_keeps_the_earlier_invitation(client, people, outbox, monkeypatch):
    admin = bearer(client)
    client.post(f"{USERS}/{people[NEWCOMER]}/invite", headers=admin)
    first = token_from(outbox[0])

    def broken(message):
        raise OSError("mail server down")

    monkeypatch.setattr(email_service, "send", broken)
    assert client.post(f"{USERS}/{people[NEWCOMER]}/invite", headers=admin).status_code == 502
    assert client.post(f"{AUTH}/password-link", json={"token": first}).status_code == 200


# --- The Users API -----------------------------------------------------------


def test_only_admins_with_every_branch_manage_users(client, people):
    assert client.get(USERS, headers=bearer(client, MEMBER)).status_code == 403

    from app.services import access_service

    access_service.set_access(ADMIN, "branch_manager", branches=[])
    assert client.get(USERS, headers=bearer(client)).status_code == 403


def test_list_filters_people(client, people, outbox):
    admin = bearer(client)
    client.post(f"{USERS}/{people[NEWCOMER]}/invite", headers=admin)

    found = client.get(USERS, params={"q": PREFIX}, headers=admin).json()
    assert {p["username"]: p["status"] for p in found["people"]} == {
        ADMIN: "active",
        MEMBER: "active",
        NEWCOMER: "invited",
    }
    invited = client.get(USERS, params={"q": PREFIX, "status": "invited"}, headers=admin).json()
    assert [p["username"] for p in invited["people"]] == [NEWCOMER]
    assert invited["people"][0]["invite_expires_at"] is not None


def test_disable_ends_sessions_and_sign_in(client, people):
    admin = bearer(client)
    member_session = bearer(client, MEMBER)

    disabled = client.post(f"{USERS}/{people[MEMBER]}/disable", headers=admin)
    assert disabled.status_code == 200
    assert disabled.json()["status"] == "disabled"
    assert client.get(f"{AUTH}/me", headers=member_session).status_code == 401
    assert login(client, MEMBER).status_code == 401

    assert (
        client.post(f"{USERS}/{people[MEMBER]}/enable", headers=admin).json()["status"] == "active"
    )
    assert login(client, MEMBER).status_code == 200


def test_admins_cannot_disable_or_rescope_themselves(client, people):
    admin = bearer(client)
    assert client.post(f"{USERS}/{people[ADMIN]}/disable", headers=admin).status_code == 409
    response = client.post(
        f"{USERS}/{people[ADMIN]}/access", json={"level": "employee"}, headers=admin
    )
    assert response.status_code == 409


def test_unlock_clears_a_lock(client, people):
    admin = bearer(client)
    for _ in range(settings.AUTH_MAX_FAILED_LOGINS):
        login(client, MEMBER, "wrong-password-123")
    assert client.get(f"{USERS}/{people[MEMBER]}", headers=admin).json()["status"] == "locked"

    assert (
        client.post(f"{USERS}/{people[MEMBER]}/unlock", headers=admin).json()["status"] == "active"
    )
    assert login(client, MEMBER).status_code == 200


def test_sign_out_everywhere(client, people):
    admin = bearer(client)
    session = bearer(client, MEMBER)
    ended = client.post(f"{USERS}/{people[MEMBER]}/sign-out", headers=admin)
    assert ended.json() == {"sessions_ended": 1}
    assert client.get(f"{AUTH}/me", headers=session).status_code == 401


def test_set_access_changes_what_the_person_sees(client, people):
    admin = bearer(client)
    options = client.get(f"{USERS}/options", headers=admin).json()
    kerala = next(r for r in options["regions"] if r["name"] == "Kerala")

    changed = client.post(
        f"{USERS}/{people[MEMBER]}/access",
        json={"level": "regional_manager", "region_id": kerala["id"]},
        headers=admin,
    ).json()
    assert changed["access"]["level"] == "regional_manager"
    assert changed["access"]["is_default"] is False
    assert sorted(b["id"] for b in changed["access"]["branches"]) == sorted(kerala["branch_ids"])

    me = client.get(f"{AUTH}/me", headers=bearer(client, MEMBER)).json()
    assert me["access"]["region"] == "Kerala"

    bad = client.post(
        f"{USERS}/{people[MEMBER]}/access", json={"level": "regional_manager"}, headers=admin
    )
    assert bad.status_code == 400
    two = client.post(
        f"{USERS}/{people[MEMBER]}/access",
        json={"level": "branch_manager", "branch_ids": options["branches"][0:2] and [1, 2]},
        headers=admin,
    )
    assert two.status_code == 400

    reset = client.delete(f"{USERS}/{people[MEMBER]}/access", headers=admin).json()
    assert reset["access"]["is_default"] is True
    assert reset["access"]["level"] == "employee"


def test_admin_actions_are_audited_with_the_admin(client, people, outbox):
    admin = bearer(client)
    client.post(f"{USERS}/{people[NEWCOMER]}/invite", headers=admin)
    client.post(f"{USERS}/{people[MEMBER]}/disable", headers=admin)

    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT action, username FROM app_audit_log WHERE resource LIKE :r"
                " AND action IN ('invite_sent', 'account_disabled') ORDER BY id"
            ),
            {"r": f"user:{PREFIX}%"},
        ).all()
    assert [(r.action, r.username) for r in rows] == [
        ("invite_sent", ADMIN),
        ("account_disabled", ADMIN),
    ]


# --- Room for SSO --------------------------------------------------------------


def test_an_unlinked_identity_cannot_sign_in(people):
    with pytest.raises(identity.IdentityNotLinked):
        identity.sign_in(
            identity.ExternalIdentity("entra", f"{PREFIX}subject", f"{MEMBER}@example.test", True)
        )


def test_a_linked_identity_signs_in_like_a_password(people):
    found = identity.ExternalIdentity("entra", f"{PREFIX}subject", f"{MEMBER}@example.test", True)

    result = identity.sign_in(found, auto_link=True)
    assert result.user.username == MEMBER
    assert result.access_token
    # Linked now: works without auto-linking.
    assert identity.sign_in(found).user.username == MEMBER

    service.set_active(MEMBER, False)
    with pytest.raises(identity.IdentityNotLinked):
        identity.sign_in(found)


def test_an_unverified_email_is_never_auto_linked(people):
    with pytest.raises(identity.IdentityNotLinked):
        identity.sign_in(
            identity.ExternalIdentity("entra", f"{PREFIX}other", f"{MEMBER}@example.test", False),
            auto_link=True,
        )


def test_an_account_without_a_password_refuses_password_sign_in(client, people):
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE app_user_credentials SET password_hash = NULL WHERE user_id = :i"),
            {"i": people[MEMBER]},
        )
    assert login(client, MEMBER).status_code == 401
    with engine.connect() as conn:
        count = conn.execute(
            text("SELECT failed_login_count FROM app_user_credentials WHERE user_id = :i"),
            {"i": people[MEMBER]},
        ).scalar_one()
    assert count == 0


def test_the_email_reads_well():
    message = email_service.invite_email(
        "a@example.test", "asha.k.1", "http://x/welcome#token=t", 72, "nikhil.nair.7"
    )
    assert message.subject == "You're invited to NEXORA"
    assert "nikhil.nair.7 invited you" in message.text
    assert "asha.k.1" in message.text
    assert "http://x/welcome#token=t" in message.html
    reset = email_service.password_reset_email(
        "a@example.test", "asha.k.1", "http://x/r#token=t", 30
    )
    assert "30 minutes" in reset.text
    assert "ignore this email" in reset.text
