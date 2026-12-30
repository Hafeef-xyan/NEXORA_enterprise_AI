"""The admin Users screen: people, their sign-in state and access.

People come from the ERP users table; HR adds them and records who left
(app/services/employee_service.py). For each, NEXORA keeps a sign-in (app_user_credentials), open
email links (app/auth/links.py), sessions, and an access level
(app/services/access_service.py). Every change here is audited with
the administrator who made it.

Administrators cannot disable their own account or change their own
access, so nobody locks themselves out by mistake.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text, update
from sqlalchemy.exc import IntegrityError

from app.auth import links
from app.auth.branch_access import (
    ACCESS_LEVELS,
    LEVEL_LABELS,
    AccessProfile,
    branch_refs,
    resolve_access,
)
from app.auth.context import UserContext
from app.auth.departures import ACCESS_ENDED_SQL, access_ended, tz_param
from app.auth.rbac import DEPARTMENT_ROLES, NO_ROLE, ROLE_PERMISSIONS
from app.database.connection import SessionLocal
from app.database.models import AuthSession, UserAccess, UserCredential
from app.services import access_service, audit_service, email_service, employee_service

logger = logging.getLogger(__name__)

NO_LOGIN = "no_login"
INVITED = "invited"
ACTIVE = "active"
LOCKED = "locked"
DISABLED = "disabled"
# Left the company: HR recorded it, and only HR can undo it.
LEFT = "left"
STATUSES = (ACTIVE, INVITED, NO_LOGIN, LOCKED, DISABLED, LEFT)

_PEOPLE = f"""
    SELECT
        u.id, u.username, u.email, u.role,
        d.name AS department, d.branch_id, b.name AS branch_name,
        c.user_id IS NOT NULL AS has_credential,
        c.password_hash IS NOT NULL AS has_password,
        c.is_active, c.locked_until, c.last_login_at, c.password_changed_at,
        c.failed_login_count,
        (SELECT count(*) FROM app_auth_sessions s
          WHERE s.user_id = u.id AND s.revoked_at IS NULL AND s.expires_at > now()) AS sessions,
        (SELECT max(l.expires_at) FROM app_auth_links l
          WHERE l.user_id = u.id AND l.purpose = 'invite'
            AND l.used_at IS NULL AND l.expires_at > now()) AS invite_expires_at,
        {ACCESS_ENDED_SQL} AS has_left
    FROM users u
    LEFT JOIN departments d ON d.id = u.department_id
    LEFT JOIN branches b ON b.id = d.branch_id
    LEFT JOIN app_user_credentials c ON c.user_id = u.id
    LEFT JOIN app_employee_departures dep ON dep.user_id = u.id
"""


@dataclass
class Person:
    user_id: int
    username: str
    email: str
    role: str
    department: str | None
    branch_id: int | None
    branch_name: str | None
    status: str
    last_login_at: datetime | None
    password_changed_at: datetime | None
    active_sessions: int
    invite_expires_at: datetime | None
    locked_until: datetime | None
    level: str
    level_label: str
    level_is_default: bool
    region_id: int | None
    region: str | None
    all_branches: bool
    branches: list[tuple[int, str]] = field(default_factory=list)
    # Offered first when they have no role yet; None when there is no usual one.
    suggested_role: str | None = None


def _status(row: Any, now: datetime) -> str:
    if row.has_left:
        return LEFT
    if row.has_credential and not row.is_active:
        return DISABLED
    if row.has_password:
        if row.locked_until is not None and row.locked_until > now:
            return LOCKED
        return ACTIVE
    if row.invite_expires_at is not None:
        return INVITED
    return NO_LOGIN


def _person(db: Any, row: Any, now: datetime) -> Person:
    profile: AccessProfile = resolve_access(db, int(row.id), row.role, row.branch_id)
    return Person(
        user_id=int(row.id),
        username=row.username,
        email=row.email,
        role=row.role,
        department=row.department,
        branch_id=row.branch_id,
        branch_name=row.branch_name,
        status=_status(row, now),
        last_login_at=row.last_login_at,
        password_changed_at=row.password_changed_at,
        active_sessions=int(row.sessions or 0),
        invite_expires_at=row.invite_expires_at,
        locked_until=row.locked_until if row.has_password else None,
        level=profile.level,
        level_label=LEVEL_LABELS.get(profile.level, profile.level),
        level_is_default=db.get(UserAccess, int(row.id)) is None,
        region_id=profile.region_id,
        region=profile.region_name,
        all_branches=profile.scope.all_branches,
        branches=branch_refs(db, profile.scope),
        suggested_role=DEPARTMENT_ROLES.get(row.department or "") if row.role == NO_ROLE else None,
    )


def list_people(
    *,
    query: str | None = None,
    role: str | None = None,
    status: str | None = None,
    branch_id: int | None = None,
    level: str | None = None,
) -> list[Person]:
    """Everyone in the ERP, filtered, by username."""

    where = ["TRUE"]
    params: dict[str, Any] = {**tz_param()}
    if query and query.strip():
        where.append("(u.username ILIKE :q OR u.email ILIKE :q)")
        params["q"] = f"%{query.strip()}%"
    if role:
        where.append("u.role = :role")
        params["role"] = role
    if branch_id is not None:
        where.append("d.branch_id = :branch_id")
        params["branch_id"] = branch_id

    now = datetime.now(UTC)
    with SessionLocal() as db:
        rows = db.execute(
            text(_PEOPLE + " WHERE " + " AND ".join(where) + " ORDER BY u.username"), params
        ).all()
        people = [_person(db, row, now) for row in rows]

    if status:
        people = [person for person in people if person.status == status]
    if level:
        people = [person for person in people if person.level == level]
    return people


def get_person(user_id: int) -> Person:
    now = datetime.now(UTC)
    with SessionLocal() as db:
        row = db.execute(text(_PEOPLE + " WHERE u.id = :id"), {"id": user_id, **tz_param()}).first()
        if row is None:
            raise LookupError("No such user.")
        return _person(db, row, now)


def regions() -> tuple[list[dict[str, Any]], list[tuple[int, str]]]:
    """(regions with their branch ids, every branch), for the access editor."""

    with SessionLocal() as db:
        branches = [
            (int(r.id), r.name)
            for r in db.execute(text("SELECT id, name FROM branches ORDER BY id"))
        ]
        rows = db.execute(
            text(
                "SELECT r.id, r.name, coalesce(array_agg(rb.branch_id ORDER BY rb.branch_id)"
                " FILTER (WHERE rb.branch_id IS NOT NULL), '{}') AS branch_ids"
                " FROM app_regions r LEFT JOIN app_region_branches rb ON rb.region_id = r.id"
                " GROUP BY r.id, r.name ORDER BY r.name"
            )
        ).all()
    return [
        {"id": int(r.id), "name": r.name, "branch_ids": list(r.branch_ids)} for r in rows
    ], branches


# --- Actions ----------------------------------------------------------------


def _not_self(user_id: int, actor: UserContext, what: str) -> None:
    if str(user_id) == str(actor.user_id):
        raise links.AccountStateError(
            f"You can't {what} your own account. Ask another administrator."
        )


def _audit(
    action: str, actor: UserContext, person: Person, ip_address: str | None, **detail: Any
) -> None:
    audit_service.record_event(
        action=action,
        status=audit_service.SUCCESS,
        user=actor,
        resource=f"user:{person.username}",
        detail=detail or None,
        ip_address=ip_address,
    )


def _revoke(db: Any, user_id: int, reason: str) -> int:
    result = db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC), revoke_reason=reason)
    )
    return result.rowcount or 0


def _credential(db: Any, user_id: int) -> UserCredential:
    credential = db.get(UserCredential, user_id, with_for_update=True)
    if credential is None:
        raise links.AccountStateError("This person has no sign-in yet. Send an invitation instead.")
    return credential


def set_active(
    user_id: int, active: bool, actor: UserContext, ip_address: str | None = None
) -> Person:
    """Disable (ends sessions, cancels open links) or enable sign-in."""

    if not active:
        _not_self(user_id, actor, "disable")
    person = get_person(user_id)
    with SessionLocal() as db:
        credential = _credential(db, user_id)
        if active and access_ended(db, user_id):
            raise links.AccountStateError(
                f"{person.username} has left the company. HR has to bring them back first."
            )
        credential.is_active = active
        if not active:
            _revoke(db, user_id, "account_disabled")
            links._cancel_open_links(db, user_id, datetime.now(UTC))
        db.commit()
    _audit("account_enabled" if active else "account_disabled", actor, person, ip_address)
    return get_person(user_id)


def unlock(user_id: int, actor: UserContext, ip_address: str | None = None) -> Person:
    person = get_person(user_id)
    with SessionLocal() as db:
        credential = _credential(db, user_id)
        credential.locked_until = None
        credential.failed_login_count = 0
        db.commit()
    _audit("account_unlocked", actor, person, ip_address)
    return get_person(user_id)


def sign_out_everywhere(user_id: int, actor: UserContext, ip_address: str | None = None) -> int:
    person = get_person(user_id)
    with SessionLocal() as db:
        count = _revoke(db, user_id, "admin_sign_out")
        db.commit()
    _audit("sessions_revoked", actor, person, ip_address, sessions=count)
    return count


def _lock_person(db: Any, user_id: int) -> Any:
    """The person's row, locked. Refuses someone who left."""

    row = db.execute(
        text("SELECT id, username, email, role FROM users WHERE id = :id FOR UPDATE"),
        {"id": user_id},
    ).first()
    if row is None:
        raise LookupError("No such user.")
    if access_ended(db, user_id):
        raise links.AccountStateError(
            f"{row.username} has left the company. HR has to bring them back first."
        )
    return row


def set_email(
    user_id: int, email: str, actor: UserContext, ip_address: str | None = None
) -> Person:
    """Change where someone's invitations and password resets go.

    Links already sent stop working. Someone with a password is told at
    their old address, so a change they didn't expect gets noticed.
    """

    _not_self(user_id, actor, "change the email of")
    email = employee_service.clean_email(email)
    with SessionLocal() as db:
        row = _lock_person(db, user_id)
        if email == row.email:
            return get_person(user_id)
        if employee_service.email_taken(db, email, user_id):
            raise links.AccountStateError(employee_service.EMAIL_TAKEN)
        try:
            db.execute(
                text("UPDATE users SET email = :email WHERE id = :id"),
                {"email": email, "id": user_id},
            )
        except IntegrityError as exc:
            raise links.AccountStateError(employee_service.EMAIL_TAKEN) from exc
        links._cancel_open_links(db, user_id, datetime.now(UTC))
        tell = links.has_password(db.get(UserCredential, user_id))
        db.commit()

    if tell and email_service.is_configured():
        try:
            email_service.send(email_service.email_changed_email(row.email, row.username))
        except Exception:
            # The change stands: an old address that no longer works is
            # often the reason for it.
            logger.exception("Could not tell the old address about an email change")
    person = get_person(user_id)
    _audit("email_changed", actor, person, ip_address, **{"from": row.email, "to": email})
    return person


def set_role(user_id: int, role: str, actor: UserContext, ip_address: str | None = None) -> Person:
    """Choose what someone's job lets them do. Applies from their next request."""

    _not_self(user_id, actor, "change the role of")
    if role not in ROLE_PERMISSIONS:
        raise ValueError("No such role.")
    with SessionLocal() as db:
        employee_service.lock_administrators(db)
        row = _lock_person(db, user_id)
        if role == row.role:
            return get_person(user_id)
        if row.role.lower() == "admin" and not employee_service.other_administrators(db, user_id):
            raise links.AccountStateError(
                "This is the last administrator who can sign in. Give someone else "
                "administrator access first."
            )
        db.execute(
            text("UPDATE users SET role = :role WHERE id = :id"), {"role": role, "id": user_id}
        )
        db.commit()
    person = get_person(user_id)
    _audit("role_changed", actor, person, ip_address, **{"from": row.role, "to": role})
    return person


def set_access(
    user_id: int,
    level: str,
    *,
    region_id: int | None,
    branch_ids: list[int],
    actor: UserContext,
) -> Person:
    """Change a person's access level, region and branches (validated by
    access_service). Signed-in sessions pick it up on their next request."""

    _not_self(user_id, actor, "change the access of")
    if level not in ACCESS_LEVELS:
        raise ValueError(f"Unknown level {level!r}.")
    person = get_person(user_id)
    region_list, branches = regions()
    region_names = {region["id"]: region["name"] for region in region_list}
    branch_names = dict(branches)
    if region_id is not None and region_id not in region_names:
        raise ValueError("No such region.")
    unknown = [branch for branch in branch_ids if branch not in branch_names]
    if unknown:
        raise ValueError("No such branch.")

    access_service.set_access(
        person.username,
        level,
        region=region_names.get(region_id) if region_id is not None else None,
        branches=[branch_names[branch] for branch in branch_ids],
        changed_by=int(actor.user_id),
        source="admin",
        actor=actor,
    )
    return get_person(user_id)


def reset_access(user_id: int, actor: UserContext) -> Person:
    """Back to the default level for the person's role."""

    _not_self(user_id, actor, "change the access of")
    person = get_person(user_id)
    access_service.reset_access(
        person.username, changed_by=int(actor.user_id), source="admin", actor=actor
    )
    return get_person(user_id)
