"""Sign-in through an outside identity provider (future SSO).

Not used yet: no provider is configured. This is the seam a provider
plugs into, so adding Microsoft Entra ID or Google Workspace later is
one module, not a rework:

1. Implement IdentityProvider (an OpenID Connect client: the
   authorization URL, then exchange the returned code for a verified
   identity) and add it to PROVIDERS.
2. Add two routes: one redirects to authorization_url, the callback
   calls provider.exchange() and then sign_in().

sign_in() only accepts an identity an administrator has linked to a
person (app_user_identities), or, when auto_link is True, one whose
verified email matches exactly one ERP user. Either way it needs an
active NEXORA account, and it ends in the same session, tokens and
audit row as a password sign-in (service._finish_login).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy import text

from app.auth import service
from app.auth.departures import access_ended
from app.database.connection import SessionLocal
from app.database.models import UserCredential, UserIdentity
from app.services import audit_service


@dataclass(frozen=True)
class ExternalIdentity:
    """A person as an identity provider vouches for them."""

    provider: str
    # The provider's stable, never-reused id (OIDC "sub", or Entra "oid").
    subject: str
    email: str | None = None
    email_verified: bool = False


class IdentityProvider(Protocol):
    name: str
    # Link a first-time identity to the ERP user with the same verified
    # email. Off unless the organisation trusts the provider's emails.
    auto_link: bool

    def authorization_url(self, state: str, redirect_uri: str) -> str: ...

    def exchange(self, code: str, redirect_uri: str) -> ExternalIdentity: ...


# Configured providers by name. Empty: password sign-in only.
PROVIDERS: dict[str, IdentityProvider] = {}


class IdentityNotLinked(service.AuthenticationError):
    """No active NEXORA account belongs to this identity."""


def _linked_user_id(db, identity: ExternalIdentity, auto_link: bool) -> int | None:
    found = (
        db.query(UserIdentity)
        .filter(
            UserIdentity.provider == identity.provider, UserIdentity.subject == identity.subject
        )
        .one_or_none()
    )
    now = datetime.now(UTC)
    if found is not None:
        found.last_used_at = now
        return found.user_id

    if not (auto_link and identity.email and identity.email_verified):
        return None
    rows = db.execute(
        text("SELECT id FROM users WHERE lower(email) = lower(:email)"),
        {"email": identity.email},
    ).all()
    if len(rows) != 1:
        return None
    db.add(
        UserIdentity(
            user_id=int(rows[0].id),
            provider=identity.provider,
            subject=identity.subject,
            email=identity.email,
            created_at=now,
            last_used_at=now,
        )
    )
    return int(rows[0].id)


def sign_in(
    identity: ExternalIdentity,
    *,
    auto_link: bool = False,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> service.LoginResult:
    """Start a session for a verified outside identity."""

    with SessionLocal() as db:
        user_id = _linked_user_id(db, identity, auto_link)
        row = (
            db.execute(service._FIND_BY_ID, {"user_id": user_id}).first()
            if user_id is not None
            else None
        )
        credential = (
            db.get(UserCredential, user_id, with_for_update=True) if user_id is not None else None
        )

        if (
            row is None
            or credential is None
            or not credential.is_active
            or access_ended(db, row.id)
        ):
            db.rollback()
            audit_service.record_event(
                action="login",
                status=audit_service.FAILURE,
                username=(identity.email or identity.subject)[:255],
                detail={
                    "method": identity.provider,
                    "reason": "identity not linked to an active account",
                },
                ip_address=ip_address,
            )
            raise IdentityNotLinked("identity not linked to an active account")

        return service._finish_login(
            db,
            row,
            credential,
            datetime.now(UTC),
            ip_address,
            user_agent,
            method=identity.provider,
        )
