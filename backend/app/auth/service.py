"""Login, token-to-user resolution and password management.

Identity (username, email, role, department) comes from the ERP users
table. Credentials come from app_user_credentials. All functions are
blocking database code; FastAPI runs sync dependencies and routes in
a thread pool.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import text

from app.auth import security
from app.auth.context import UserContext
from app.auth.rbac import permissions_for_role
from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models import UserCredential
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


@dataclass(frozen=True)
class LoginResult:
    user: UserContext
    access_token: str
    expires_in: int


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _to_context(row: Any) -> UserContext:
    return UserContext(
        user_id=str(row.id),
        username=row.username or "",
        email=row.email or "",
        role=row.role or "",
        permissions=permissions_for_role(row.role),
        department=row.department,
        branch_id=row.branch_id,
    )


def _find_user(db: Any, login: str) -> Any | None:
    rows = db.execute(_FIND_BY_LOGIN, {"login": login.strip()}).all()

    # A login that matches more than one user is refused rather than
    # guessed.
    return rows[0] if len(rows) == 1 else None


def authenticate(
    login: str,
    password: str,
    ip_address: str | None = None,
) -> LoginResult:
    """Check a username (or email) and password and issue a token.

    Every outcome is written to the audit log. The error message never
    says whether the username exists.
    """

    with SessionLocal() as db:
        row = _find_user(db, login)
        credential = (
            db.get(UserCredential, row.id, with_for_update=True)
            if row is not None
            else None
        )

        def fail(reason: str, error: type[AuthenticationError]):
            audit_service.record_event(
                action="login",
                status=audit_service.FAILURE,
                user=_to_context(row) if row is not None else None,
                username=login[:255],
                detail={"reason": reason},
                ip_address=ip_address,
            )
            return error(reason)

        if credential is None or not credential.is_active:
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
                credential.locked_until = now + timedelta(
                    minutes=settings.AUTH_LOCKOUT_MINUTES
                )
                credential.failed_login_count = 0

            db.commit()
            raise fail("wrong password", AuthenticationError)

        if security.needs_rehash(credential.password_hash):
            credential.password_hash = security.hash_password(password)

        credential.failed_login_count = 0
        credential.locked_until = None
        credential.last_login_at = now
        password_changed_at = credential.password_changed_at
        db.commit()

    user = _to_context(row)
    token, expires_in = security.create_access_token(
        user.user_id,
        password_changed_at,
    )

    audit_service.record_event(
        action="login",
        status=audit_service.SUCCESS,
        user=user,
        ip_address=ip_address,
    )

    return LoginResult(user=user, access_token=token, expires_in=expires_in)


def resolve_token(token: str) -> UserContext:
    """Turn a bearer token into the current user, or raise.

    Checked on every request: signature and expiry, that the account
    still exists and is active, and that the password has not changed
    since the token was issued.
    """

    claims = security.decode_access_token(token)

    try:
        user_id = int(claims["sub"])
    except (TypeError, ValueError) as exc:
        raise security.TokenError("invalid subject") from exc

    with SessionLocal() as db:
        row = db.execute(_FIND_BY_ID, {"user_id": user_id}).first()
        credential = db.get(UserCredential, user_id)

    if row is None or credential is None or not credential.is_active:
        raise security.TokenError("account not found or disabled")

    if claims["pwv"] != int(credential.password_changed_at.timestamp()):
        raise security.TokenError("token issued before a password change")

    return _to_context(row)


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
        db.commit()

    user = _to_context(row)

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

        credential = db.get(UserCredential, row.id, with_for_update=True)

        if credential is None:
            raise LookupError(f"{login!r} has no credentials yet.")

        credential.is_active = active
        db.commit()

    user = _to_context(row)

    audit_service.record_event(
        action="account_enabled" if active else "account_disabled",
        status=audit_service.SUCCESS,
        user=user,
        detail={"by": "admin cli"},
    )

    return user
