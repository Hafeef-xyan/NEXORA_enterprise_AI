"""Single-use links sent by email: password reset and invitations.

A link carries 256 random bits; only their SHA-256 is stored, so a
database leak gives no usable links. A link works once, until it
expires, and sending a new one for the same purpose cancels the older
one. Using either kind sets the password, unlocks the account, and
ends every session of the user.

The token travels in the URL fragment (#token=...), which browsers
never send to a server or in a Referer header, so it stays out of web
server and proxy logs.

Reset requests never reveal whether an email belongs to an account:
the API answers the same, and does the work in the background so the
timing is the same too.
"""

import logging
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, TypeGuard

from sqlalchemy import text, update

from app.auth import security
from app.auth.context import UserContext
from app.auth.departures import access_ended
from app.auth.rbac import NO_ROLE
from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models import AuthLink, AuthSession, UserCredential
from app.services import audit_service, email_service

logger = logging.getLogger(__name__)

PASSWORD_RESET = "password_reset"  # noqa: S105 (a link purpose)
INVITE = "invite"

# One message for every unusable link: unknown, used, replaced or
# expired. It reveals nothing about which.
LINK_UNUSABLE = "This link has expired or was already used. Ask for a new one."

_PAGES = {PASSWORD_RESET: "reset-password", INVITE: "welcome"}

_USER = """
    SELECT u.id, u.username, u.email, u.role
    FROM users u
"""


class LinkError(ValueError):
    """The link cannot be used (see LINK_UNUSABLE)."""


class AccountStateError(ValueError):
    """The account is not in a state this action applies to."""


@dataclass(frozen=True)
class LinkInfo:
    purpose: str
    username: str
    email: str
    expires_at: datetime


def _now() -> datetime:
    return datetime.now(UTC)


def link_url(purpose: str, token: str) -> str:
    return f"{settings.APP_PUBLIC_URL.rstrip('/')}/{_PAGES[purpose]}#token={token}"


def _ttl(purpose: str) -> timedelta:
    if purpose == PASSWORD_RESET:
        return timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES)
    return timedelta(hours=settings.INVITE_EXPIRE_HOURS)


def _user_by_id(db: Any, user_id: int, lock: bool = False) -> Any | None:
    query = _USER + " WHERE u.id = :id" + (" FOR UPDATE" if lock else "")
    return db.execute(text(query), {"id": user_id}).first()


def _user_by_email(db: Any, email: str) -> Any | None:
    rows = db.execute(
        text(_USER + " WHERE lower(u.email) = lower(:email)"),
        {"email": email.strip()},
    ).all()
    # Two users sharing an email get no link rather than a guess.
    return rows[0] if len(rows) == 1 else None


def _cancel_open_links(db: Any, user_id: int, now: datetime, purpose: str | None = None) -> None:
    query = update(AuthLink).where(AuthLink.user_id == user_id, AuthLink.used_at.is_(None))
    if purpose is not None:
        query = query.where(AuthLink.purpose == purpose)
    db.execute(query.values(used_at=now))


def _new_link(db: Any, user_id: int, purpose: str, created_by: int | None) -> tuple[str, datetime]:
    now = _now()
    _cancel_open_links(db, user_id, now, purpose)
    token, token_hash = security.new_refresh_token()
    expires_at = now + _ttl(purpose)
    db.add(
        AuthLink(
            user_id=user_id,
            purpose=purpose,
            token_hash=token_hash,
            created_at=now,
            expires_at=expires_at,
            created_by=created_by,
        )
    )
    db.flush()
    return token, expires_at


def has_password(credential: UserCredential | None) -> TypeGuard[UserCredential]:
    return credential is not None and credential.password_hash is not None


# --- Requested by the user ------------------------------------------------


def request_password_reset(email: str, ip_address: str | None = None) -> None:
    """Email a reset link if the address belongs to an active account.

    Returns nothing either way; the outcome is only in the audit log.
    Run it in the background so the reply time reveals nothing.
    """

    email = email.strip()[:255]
    reason: str | None = None

    with SessionLocal() as db:
        row = _user_by_email(db, email)
        credential = db.get(UserCredential, int(row.id)) if row is not None else None

        if row is None:
            reason = "no matching account"
        elif (
            not has_password(credential)
            or not credential.is_active
            or access_ended(db, int(row.id))
        ):
            reason = "no active login"
        elif not email_service.is_configured():
            reason = "email not configured"
        else:
            token, _ = _new_link(db, int(row.id), PASSWORD_RESET, created_by=None)
            try:
                email_service.send(
                    email_service.password_reset_email(
                        row.email,
                        row.username,
                        link_url(PASSWORD_RESET, token),
                        settings.PASSWORD_RESET_EXPIRE_MINUTES,
                    )
                )
            except Exception:
                logger.exception("Password reset email could not be sent")
                db.rollback()
                reason = "email could not be sent"
            else:
                db.commit()

    audit_service.record_event(
        action="password_reset_requested",
        status=audit_service.SUCCESS if reason is None else audit_service.FAILURE,
        user={"user_id": str(row.id), "username": row.username, "role": row.role}
        if row is not None
        else None,
        username=None if row is not None else email,
        detail={"emailed": reason is None, **({"reason": reason} if reason else {})},
        ip_address=ip_address,
    )


# --- Sent by an administrator ---------------------------------------------


def _send_admin_link(
    user_id: int, purpose: str, actor: UserContext, ip_address: str | None
) -> datetime:
    if not email_service.is_configured():
        raise email_service.EmailNotConfiguredError("Email is not set up, so no link can be sent.")

    with SessionLocal() as db:
        # Locked, so the address can't change while the email goes out.
        row = _user_by_id(db, user_id, lock=True)
        if row is None:
            raise LookupError("No such user.")
        if access_ended(db, user_id):
            raise AccountStateError(f"{row.username} has left the company.")
        if purpose == INVITE and row.role == NO_ROLE:
            raise AccountStateError(f"Choose a role for {row.username} before inviting them.")
        credential = db.get(UserCredential, user_id, with_for_update=True)

        if purpose == INVITE and has_password(credential):
            raise AccountStateError(
                f"{row.username} already has a password. Send a reset link instead."
            )
        if purpose == PASSWORD_RESET and not has_password(credential):
            raise AccountStateError(
                f"{row.username} has no password yet. Send an invitation instead."
            )
        if credential is not None and not credential.is_active:
            raise AccountStateError(f"{row.username}'s account is disabled. Enable it first.")

        token, expires_at = _new_link(db, user_id, purpose, created_by=int(actor.user_id))
        url = link_url(purpose, token)
        if purpose == INVITE:
            message = email_service.invite_email(
                row.email, row.username, url, settings.INVITE_EXPIRE_HOURS, actor.username
            )
        else:
            message = email_service.password_reset_email(
                row.email, row.username, url, settings.PASSWORD_RESET_EXPIRE_MINUTES
            )
        # Commit only once the email is out: if sending fails, the
        # earlier link still works.
        email_service.send(message)
        db.commit()

    audit_service.record_event(
        action="invite_sent" if purpose == INVITE else "password_reset_sent",
        status=audit_service.SUCCESS,
        user=actor,
        resource=f"user:{row.username}",
        detail={"to": row.email, "expires_at": expires_at.isoformat()},
        ip_address=ip_address,
    )
    return expires_at


def send_invite(user_id: int, actor: UserContext, ip_address: str | None = None) -> datetime:
    """Email an invitation to choose a password. Returns its expiry."""

    return _send_admin_link(user_id, INVITE, actor, ip_address)


def send_reset_link(user_id: int, actor: UserContext, ip_address: str | None = None) -> datetime:
    """Email a password reset link to a user who has a password."""

    return _send_admin_link(user_id, PASSWORD_RESET, actor, ip_address)


def open_invite(user_id: int) -> datetime | None:
    """When the user's unused, unexpired invitation expires, if any."""

    with SessionLocal() as db:
        return db.execute(
            text(
                "SELECT max(expires_at) FROM app_auth_links"
                " WHERE user_id = :id AND purpose = 'invite'"
                " AND used_at IS NULL AND expires_at > now()"
            ),
            {"id": user_id},
        ).scalar()


# --- Following a link -----------------------------------------------------


def _find_link(db: Any, token: str, lock: bool = False) -> AuthLink:
    query = db.query(AuthLink).filter(AuthLink.token_hash == security.hash_refresh_token(token))
    if lock:
        query = query.with_for_update()
    link = query.one_or_none()
    if link is None or link.used_at is not None or link.expires_at <= _now():
        raise LinkError(LINK_UNUSABLE)
    return link


def inspect(token: str) -> LinkInfo:
    """What a link is for, so the page can greet the person. Raises LinkError."""

    with SessionLocal() as db:
        link = _find_link(db, token)
        row = _user_by_id(db, link.user_id)
        if row is None or access_ended(db, link.user_id):
            raise LinkError(LINK_UNUSABLE)
        return LinkInfo(link.purpose, row.username, row.email, link.expires_at)


def use(token: str, new_password: str, ip_address: str | None = None) -> LinkInfo:
    """Set the password through a link. Spends it and every other open link.

    A weak password is refused (ValueError) before the link is spent.
    """

    security.validate_new_password(new_password)

    with SessionLocal() as db:
        link = _find_link(db, token, lock=True)
        row = _user_by_id(db, link.user_id)
        credential = db.get(UserCredential, link.user_id, with_for_update=True)

        usable = row is not None and (
            (link.purpose == INVITE and (credential is None or credential.is_active))
            or (link.purpose == PASSWORD_RESET and credential is not None and credential.is_active)
        )
        if row is None or not usable or access_ended(db, link.user_id):
            raise LinkError(LINK_UNUSABLE)

        if credential is not None and security.verify_password(
            new_password, credential.password_hash
        ):
            raise ValueError("The new password must differ from the current one.")

        now = _now()
        if credential is None:
            credential = UserCredential(user_id=link.user_id, is_active=True)
            db.add(credential)
        credential.password_hash = security.hash_password(new_password)
        credential.password_changed_at = now
        credential.failed_login_count = 0
        credential.locked_until = None

        _cancel_open_links(db, link.user_id, now)
        db.execute(
            update(AuthSession)
            .where(AuthSession.user_id == link.user_id, AuthSession.revoked_at.is_(None))
            .values(revoked_at=now, revoke_reason="password_reset")
        )
        info = LinkInfo(link.purpose, row.username, row.email, link.expires_at)
        user_id = link.user_id
        db.commit()

    audit_service.record_event(
        action="invite_accepted" if info.purpose == INVITE else "password_reset",
        status=audit_service.SUCCESS,
        user={"user_id": str(user_id), "username": row.username, "role": row.role},
        ip_address=ip_address,
    )
    return info
