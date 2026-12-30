"""Login, token-to-user resolution and password management.

Identity (username, email, role, department) comes from the ERP users
table. Credentials come from app_user_credentials. All functions are
blocking database code; FastAPI runs sync dependencies and routes in
a thread pool.
"""

import logging
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text, update

from app.auth import security
from app.auth.branch_access import resolve_access
from app.auth.context import UserContext
from app.auth.departures import access_ended
from app.auth.rbac import permissions_for_role
from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models import AuthSession, RefreshToken, UserCredential
from app.services import audit_service

logger = logging.getLogger(__name__)

_USER_COLUMNS = """
    SELECT
        u.id,
        u.username,
        u.email,
        u.role,
        d.name AS department,
        d.branch_id
    FROM users u
    LEFT JOIN departments d ON d.id = u.department_id
"""

_FIND_BY_LOGIN = text(
    _USER_COLUMNS
    + " WHERE lower(u.username) = lower(:login)"
    + " OR lower(u.email) = lower(:login)"
)

_FIND_BY_ID = text(_USER_COLUMNS + " WHERE u.id = :user_id")


class AuthenticationError(Exception):
    """Wrong username or password, or the account cannot sign in."""


class AccountLockedError(AuthenticationError):
    """Too many failed attempts; the account is locked for a while."""


class RefreshError(Exception):
    """The refresh token is unknown, expired, used or its session ended."""


@dataclass(frozen=True)
class LoginResult:
    user: UserContext
    access_token: str
    expires_in: int
    refresh_token: str
    refresh_expires_in: int


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _to_context(db: Any, row: Any) -> UserContext:
    """The signed-in user, with their access level and branch scope.

    Resolved from the database on every request, so a level or branch
    change applies from the next request.
    """

    access = resolve_access(db, int(row.id), row.role, row.branch_id)
    return UserContext(
        user_id=str(row.id),
        username=row.username or "",
        email=row.email or "",
        role=row.role or "",
        permissions=permissions_for_role(row.role),
        department=row.department,
        branch_id=row.branch_id,
        access_level=access.level,
        branch_scope=access.scope,
    )


def _find_user(db: Any, login: str) -> Any | None:
    rows = db.execute(_FIND_BY_LOGIN, {"login": login.strip()}).all()

    # A login that matches more than one user is refused rather than
    # guessed.
    return rows[0] if len(rows) == 1 else None


def _start_session(
    db: Any,
    user_id: int,
    now: datetime,
    ip_address: str | None,
    user_agent: str | None,
) -> AuthSession:
    session = AuthSession(
        user_id=user_id,
        created_at=now,
        last_used_at=now,
        expires_at=now + timedelta(days=settings.SESSION_MAX_DAYS),
        ip_address=ip_address,
        user_agent=(user_agent or "")[:255] or None,
    )
    db.add(session)
    db.flush()
    return session


def _issue_refresh_token(
    db: Any,
    session: AuthSession,
    now: datetime,
) -> tuple[str, int]:
    """Store a new refresh token for the session; return (token, seconds).

    It never outlives the session itself.
    """

    token, token_hash = security.new_refresh_token()
    expires_at = min(
        now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        session.expires_at,
    )
    db.add(
        RefreshToken(
            token_hash=token_hash,
            session_id=session.id,
            created_at=now,
            expires_at=expires_at,
        )
    )
    return token, int((expires_at - now).total_seconds())


def _revoke_user_sessions(db: Any, user_id: int, reason: str) -> int:
    """Revoke every active session of a user. Caller commits."""

    result = db.execute(
        update(AuthSession)
        .where(
            AuthSession.user_id == user_id,
            AuthSession.revoked_at.is_(None),
        )
        .values(revoked_at=_utcnow(), revoke_reason=reason)
    )
    return result.rowcount or 0


def authenticate(
    login: str,
    password: str,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> LoginResult:
    """Check a username (or email) and password and issue a token.

    Every outcome is written to the audit log. The error message never
    says whether the username exists.
    """

    with SessionLocal() as db:
        row = _find_user(db, login)
        credential = (
            db.get(UserCredential, row.id, with_for_update=True) if row is not None else None
        )

        def fail(reason: str, error: type[AuthenticationError]):
            audit_service.record_event(
                action="login",
                status=audit_service.FAILURE,
                user=_to_context(db, row) if row is not None else None,
                username=login[:255],
                detail={"reason": reason},
                ip_address=ip_address,
            )
            return error(reason)

        if (
            row is None
            or credential is None
            or not credential.is_active
            or credential.password_hash is None
            or access_ended(db, row.id)
        ):
            # Same hashing work as a real check, so timing does not
            # reveal which usernames exist.
            security.verify_password(password, None)
            db.rollback()
            raise fail("unknown user or no active credentials", AuthenticationError)

        now = _utcnow()

        if credential.locked_until and credential.locked_until > now:
            db.rollback()
            raise fail("account locked", AccountLockedError)

        if not security.verify_password(password, credential.password_hash):
            credential.failed_login_count += 1

            if credential.failed_login_count >= settings.AUTH_MAX_FAILED_LOGINS:
                credential.locked_until = now + timedelta(minutes=settings.AUTH_LOCKOUT_MINUTES)
                credential.failed_login_count = 0

            db.commit()
            raise fail("wrong password", AuthenticationError)

        if security.needs_rehash(credential.password_hash):
            credential.password_hash = security.hash_password(password)

        credential.failed_login_count = 0
        credential.locked_until = None
        return _finish_login(db, row, credential, now, ip_address, user_agent, method="password")


def _finish_login(
    db: Any,
    row: Any,
    credential: UserCredential,
    now: datetime,
    ip_address: str | None,
    user_agent: str | None,
    method: str,
) -> LoginResult:
    """Start a session for a verified user; commits and audits.

    Every way of signing in ends here (password now, an outside
    identity provider later: app/auth/identity.py), so sessions,
    tokens and the audit row are the same whichever was used.
    """

    credential.last_login_at = now
    password_changed_at = credential.password_changed_at

    session = _start_session(db, row.id, now, ip_address, user_agent)
    session_id = session.id
    refresh_token, refresh_expires_in = _issue_refresh_token(db, session, now)
    db.commit()
    user = replace(_to_context(db, row), session_id=session_id)

    token, expires_in = security.create_access_token(
        user.user_id,
        password_changed_at,
        session_id,
    )

    audit_service.record_event(
        action="login",
        status=audit_service.SUCCESS,
        user=user,
        detail=None if method == "password" else {"method": method},
        ip_address=ip_address,
    )

    return LoginResult(
        user=user,
        access_token=token,
        expires_in=expires_in,
        refresh_token=refresh_token,
        refresh_expires_in=refresh_expires_in,
    )


def refresh(
    refresh_token: str,
    ip_address: str | None = None,
) -> LoginResult:
    """Swap a refresh token for a new access token and refresh token.

    Each refresh token works once. If a used one comes back, someone
    holds a copy (stolen, or replayed), so the whole session is revoked:
    the thief and the real user both have to sign in again.
    """

    token_hash = security.hash_refresh_token(refresh_token)
    now = _utcnow()

    with SessionLocal() as db:
        stored = db.get(RefreshToken, token_hash, with_for_update=True)
        session = (
            db.get(AuthSession, stored.session_id, with_for_update=True)
            if stored is not None
            else None
        )

        if stored is None or session is None:
            db.rollback()
            raise RefreshError("unknown refresh token")

        user_id = session.user_id

        if stored.used_at is not None:
            reused = session.revoked_at is None
            if reused:
                session.revoked_at = now
                session.revoke_reason = "token_reuse"
            db.commit()
            if reused:
                logger.warning("Refresh token reuse; revoked session %s", session.id)
                audit_service.record_event(
                    action="token_reuse",
                    status=audit_service.DENIED,
                    user={"user_id": str(user_id)},
                    resource=session.id,
                    detail={"reason": "used refresh token presented again"},
                    ip_address=ip_address,
                )
            raise RefreshError("refresh token already used")

        if session.revoked_at is not None or session.expires_at <= now or stored.expires_at <= now:
            db.rollback()
            raise RefreshError("session ended or token expired")

        row = db.execute(_FIND_BY_ID, {"user_id": user_id}).first()
        credential = db.get(UserCredential, user_id)

        if (
            row is None
            or credential is None
            or not credential.is_active
            or access_ended(db, user_id)
        ):
            db.rollback()
            raise RefreshError("account not found or disabled")

        stored.used_at = now
        session.last_used_at = now
        new_refresh, refresh_expires_in = _issue_refresh_token(db, session, now)
        session_id = session.id
        password_changed_at = credential.password_changed_at
        db.commit()
        user = replace(_to_context(db, row), session_id=session_id)

    token, expires_in = security.create_access_token(
        user.user_id,
        password_changed_at,
        session_id,
    )

    return LoginResult(
        user=user,
        access_token=token,
        expires_in=expires_in,
        refresh_token=new_refresh,
        refresh_expires_in=refresh_expires_in,
    )


def logout(user: UserContext, ip_address: str | None = None) -> None:
    """End the caller's current session (this device only)."""

    with SessionLocal() as db:
        db.execute(
            update(AuthSession)
            .where(
                AuthSession.id == user.session_id,
                AuthSession.revoked_at.is_(None),
            )
            .values(revoked_at=_utcnow(), revoke_reason="logout")
        )
        db.commit()

    audit_service.record_event(
        action="logout",
        status=audit_service.SUCCESS,
        user=user,
        resource=user.session_id,
        ip_address=ip_address,
    )


def logout_all(user: UserContext, ip_address: str | None = None) -> int:
    """End every session of the caller (all devices)."""

    with SessionLocal() as db:
        count = _revoke_user_sessions(db, int(user.user_id), "logout_all")
        db.commit()

    audit_service.record_event(
        action="logout_all",
        status=audit_service.SUCCESS,
        user=user,
        detail={"sessions_revoked": count},
        ip_address=ip_address,
    )
    return count


def resolve_token(token: str) -> UserContext:
    """Turn a bearer token into the current user, or raise.

    Checked on every request: signature and expiry, that the account
    still exists and is active, that the person has not left, that the
    password has not changed since the token was issued, and that its session was not ended
    (logout, password change, account disabled, token reuse).
    """

    claims = security.decode_access_token(token)

    try:
        user_id = int(claims["sub"])
    except (TypeError, ValueError) as exc:
        raise security.TokenError("invalid subject") from exc

    with SessionLocal() as db:
        row = db.execute(_FIND_BY_ID, {"user_id": user_id}).first()
        credential = db.get(UserCredential, user_id)
        session = db.get(AuthSession, str(claims["sid"]))
        user = _to_context(db, row) if row is not None else None
        left = access_ended(db, user_id)

    if row is None or user is None or credential is None or not credential.is_active or left:
        raise security.TokenError("account not found or disabled")

    if claims["pwv"] != int(credential.password_changed_at.timestamp()):
        raise security.TokenError("token issued before a password change")

    if (
        session is None
        or session.user_id != user_id
        or session.revoked_at is not None
        or session.expires_at <= _utcnow()
    ):
        raise security.TokenError("session ended")

    return replace(user, session_id=session.id)


def change_password(
    user: UserContext,
    current_password: str,
    new_password: str,
    ip_address: str | None = None,
) -> None:
    """Change the caller's own password. Old tokens stop working."""

    security.validate_new_password(new_password)

    with SessionLocal() as db:
        credential = db.get(
            UserCredential,
            int(user.user_id),
            with_for_update=True,
        )

        if credential is None or not security.verify_password(
            current_password,
            credential.password_hash,
        ):
            db.rollback()
            audit_service.record_event(
                action="password_change",
                status=audit_service.FAILURE,
                user=user,
                detail={"reason": "wrong current password"},
                ip_address=ip_address,
            )
            raise AuthenticationError("wrong current password")

        if security.verify_password(new_password, credential.password_hash):
            db.rollback()
            raise ValueError("The new password must differ from the current one.")

        credential.password_hash = security.hash_password(new_password)
        credential.password_changed_at = _utcnow()
        # Every device signs in again with the new password.
        _revoke_user_sessions(db, int(user.user_id), "password_change")
        db.commit()

    audit_service.record_event(
        action="password_change",
        status=audit_service.SUCCESS,
        user=user,
        ip_address=ip_address,
    )


def set_password(login: str, new_password: str) -> UserContext:
    """Administrator action: create or reset a user's credentials.

    Also unlocks and re-activates the account.
    """

    security.validate_new_password(new_password)

    with SessionLocal() as db:
        row = _find_user(db, login)

        if row is None:
            raise LookupError(f"No unique ERP user matches {login!r}.")
        if access_ended(db, row.id):
            raise LookupError(f"{login!r} has left the company, so they can't have a sign-in.")

        credential = db.get(UserCredential, row.id, with_for_update=True)
        now = _utcnow()

        if credential is None:
            credential = UserCredential(user_id=row.id, password_hash="")
            db.add(credential)

        credential.password_hash = security.hash_password(new_password)
        credential.password_changed_at = now
        credential.is_active = True
        credential.failed_login_count = 0
        credential.locked_until = None
        _revoke_user_sessions(db, row.id, "password_change")
        db.commit()
        user = _to_context(db, row)

    audit_service.record_event(
        action="password_set",
        status=audit_service.SUCCESS,
        user=user,
        detail={"by": "admin cli"},
    )

    return user


def set_active(login: str, active: bool) -> UserContext:
    """Administrator action: enable or disable sign-in for a user."""

    with SessionLocal() as db:
        row = _find_user(db, login)

        if row is None:
            raise LookupError(f"No unique ERP user matches {login!r}.")
        if active and access_ended(db, row.id):
            raise LookupError(f"{login!r} has left the company, so they can't have a sign-in.")

        credential = db.get(UserCredential, row.id, with_for_update=True)

        if credential is None:
            raise LookupError(f"{login!r} has no credentials yet.")

        credential.is_active = active
        if not active:
            _revoke_user_sessions(db, row.id, "account_disabled")
        db.commit()
        user = _to_context(db, row)

    audit_service.record_event(
        action="account_enabled" if active else "account_disabled",
        status=audit_service.SUCCESS,
        user=user,
        detail={"by": "admin cli"},
    )

    return user
