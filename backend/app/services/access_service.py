"""Assigning access levels, regions and branches to users.

Used by the command line now (app/cli/manage_access.py) and by the
admin Users screen (app/services/user_admin_service.py). Every change is validated, applied in one
transaction and written to the audit log. Who may *see* what is worked
out in app/auth/branch_access.py; this module only changes it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import delete, text

from app.auth.branch_access import (
    ACCESS_LEVELS,
    ALL_BRANCH_LEVELS,
    BRANCH_MANAGER,
    LEVEL_LABELS,
    REGIONAL_MANAGER,
    AccessProfile,
    branch_names,
    resolve_access,
)
from app.auth.context import UserContext
from app.database.connection import SessionLocal
from app.database.models import UserAccess, UserBranch
from app.services import audit_service

_FIND_USER = text(
    """
    SELECT u.id, u.username, u.role, d.branch_id
    FROM users u
    LEFT JOIN departments d ON d.id = u.department_id
    WHERE lower(u.username) = lower(:login) OR lower(u.email) = lower(:login)
    """
)


@dataclass(frozen=True)
class AccessSummary:
    username: str
    role: str
    level: str
    region: str | None
    branches: list[str]
    all_branches: bool
    explicit: bool


def _find_user(db: Any, login: str) -> Any:
    rows = db.execute(_FIND_USER, {"login": login.strip()}).all()
    if len(rows) != 1:
        raise LookupError(f"No unique ERP user matches {login!r}.")
    return rows[0]


def _branch_id(db: Any, name: str) -> int:
    """A branch by exact name, or by a unique partial name."""

    rows = db.execute(text("SELECT id, name FROM branches ORDER BY id")).all()
    wanted = name.strip().casefold()
    exact = [row for row in rows if row.name.casefold() == wanted]
    matches = exact or [row for row in rows if wanted in row.name.casefold()]
    if len(matches) != 1:
        names = ", ".join(row.name for row in rows)
        raise ValueError(f"{name!r} does not name one branch. Branches: {names}")
    return int(matches[0].id)


def _region_id(db: Any, name: str) -> int:
    row = db.execute(
        text("SELECT id FROM app_regions WHERE lower(name) = lower(:name)"),
        {"name": name.strip()},
    ).first()
    if row is None:
        regions = ", ".join(
            db.execute(text("SELECT name FROM app_regions ORDER BY name")).scalars()
        )
        raise ValueError(f"No region named {name!r}. Regions: {regions or 'none'}")
    return int(row.id)


def _summary(db: Any, user: Any) -> AccessSummary:
    profile: AccessProfile = resolve_access(db, int(user.id), user.role, user.branch_id)
    explicit = db.get(UserAccess, int(user.id)) is not None
    return AccessSummary(
        username=user.username,
        role=user.role,
        level=profile.level,
        region=profile.region_name,
        branches=branch_names(db, profile.scope),
        all_branches=profile.scope.all_branches,
        explicit=explicit,
    )


def get_access(login: str) -> AccessSummary:
    with SessionLocal() as db:
        return _summary(db, _find_user(db, login))


def set_access(
    login: str,
    level: str,
    *,
    region: str | None = None,
    branches: list[str] | None = None,
    changed_by: int | None = None,
    source: str = "cli",
    actor: UserContext | None = None,
) -> AccessSummary:
    """Give a user an access level, replacing their earlier one.

    - super_admin, ceo: no region or branches.
    - regional_manager: a region, no branches.
    - branch_manager: at most one branch (none: their own branch).
    - employee: any branches (none: their own branch).
    """

    if level not in ACCESS_LEVELS:
        raise ValueError(f"Unknown level {level!r}. Levels: {', '.join(ACCESS_LEVELS)}")

    branches = branches or []
    if level in ALL_BRANCH_LEVELS and (region or branches):
        raise ValueError(f"{LEVEL_LABELS[level]} covers every branch: give no region or branches.")
    if level == REGIONAL_MANAGER and (not region or branches):
        raise ValueError("A Regional Manager needs a region (--region) and no branches.")
    if level not in (REGIONAL_MANAGER,) and region:
        raise ValueError("Only a Regional Manager has a region.")
    if level == BRANCH_MANAGER and len(branches) > 1:
        raise ValueError("A Branch Manager has one branch.")

    with SessionLocal() as db:
        user = _find_user(db, login)
        before = _summary(db, user)
        region_id = _region_id(db, region) if region else None
        branch_ids = sorted({_branch_id(db, name) for name in branches})

        access = db.get(UserAccess, int(user.id), with_for_update=True)
        if access is None:
            access = UserAccess(user_id=int(user.id))
            db.add(access)
        access.level = level
        access.region_id = region_id
        access.updated_at = datetime.now(timezone.utc)
        access.updated_by = changed_by

        db.execute(delete(UserBranch).where(UserBranch.user_id == int(user.id)))
        db.add_all(UserBranch(user_id=int(user.id), branch_id=b) for b in branch_ids)
        db.flush()
        after = _summary(db, user)
        db.commit()

    _audit(user, before, after, changed_by, source, actor)
    return after


def reset_access(
    login: str,
    *,
    changed_by: int | None = None,
    source: str = "cli",
    actor: UserContext | None = None,
) -> AccessSummary:
    """Remove a user's level and branches: back to the default."""

    with SessionLocal() as db:
        user = _find_user(db, login)
        before = _summary(db, user)
        db.execute(delete(UserBranch).where(UserBranch.user_id == int(user.id)))
        db.execute(delete(UserAccess).where(UserAccess.user_id == int(user.id)))
        db.flush()
        after = _summary(db, user)
        db.commit()

    _audit(user, before, after, changed_by, source, actor)
    return after


def list_access(only_with_login: bool = True) -> list[AccessSummary]:
    query = (
        "SELECT u.id, u.username, u.role, d.branch_id FROM users u "
        "LEFT JOIN departments d ON d.id = u.department_id "
        + ("JOIN app_user_credentials c ON c.user_id = u.id " if only_with_login else "")
        + "ORDER BY u.id"
    )
    with SessionLocal() as db:
        return [_summary(db, row) for row in db.execute(text(query)).all()]


def _audit(
    user: Any,
    before: AccessSummary,
    after: AccessSummary,
    changed_by: int | None,
    source: str,
    actor: UserContext | None = None,
) -> None:
    def describe(summary: AccessSummary) -> dict[str, Any]:
        return {
            "level": summary.level,
            "region": summary.region,
            "branches": "all" if summary.all_branches else summary.branches,
        }

    audit_service.record_event(
        action="access_changed",
        status=audit_service.SUCCESS,
        user=actor
        if actor is not None
        else ({"user_id": str(changed_by)} if changed_by is not None else None),
        username=None if changed_by is not None else f"{source}",
        resource=f"user:{user.username}",
        detail={"source": source, "before": describe(before), "after": describe(after)},
    )
