"""Employee records, for HR: add, edit, record who left, bring back.

A person is two ERP rows, users (login, email, role, department) and
employees (name, hire date, salary). NEXORA adds and edits them and
never deletes them: payroll and attendance refer to them.

Who decides what is split on purpose. HR keeps the records; an
administrator chooses the role and sends the invitation
(app/services/user_admin_service.py). So here:

- Someone HR adds has no role (rbac.NO_ROLE) and no sign-in.
- Moving department never changes the role.
- Once a person has a sign-in, their email is where a password reset
  goes, so only an administrator may change it.
- Leaving ends access (app/auth/departures.py). Coming back does not
  restore it: the sign-in stays disabled until an administrator
  enables it.

HR sees and changes only employees of the branches in their scope, and
never their own record. Someone outside the scope reads as not found.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import text, update
from sqlalchemy.exc import IntegrityError

from app.auth import links
from app.auth.branch_access import BranchScope, branch_refs
from app.auth.context import UserContext
from app.auth.departures import ACCESS_ENDED_SQL, access_ended, today, tz_param
from app.auth.rbac import NO_ROLE
from app.database.connection import SessionLocal
from app.database.models import AuthSession, EmployeeDeparture, UserCredential
from app.services import audit_service

CURRENT = "current"
LEAVING = "leaving"
LEFT = "left"

# How far ahead a start or a last day may be recorded: catches typing
# 2072 for 2027.
MAX_DAYS_AHEAD = 366
_EARLIEST_HIRE = date(1950, 1, 1)
_MAX_SALARY = Decimal("100000000")
_EMAIL_NAME = re.compile(r"[^\s<>,;:\"()\[\]\\]+")
_DOMAIN_LABEL = re.compile(r"[A-Za-z0-9-]+")
# One at a time, so two requests can't each take away the other's last
# administrator.
_ADMINISTRATORS_LOCK = 7_014_001


class EmployeeConflictError(ValueError):
    """The change clashes with the record as it is now."""


_SELECT = f"""
    SELECT e.id, e.user_id, e.first_name, e.last_name, e.hire_date, e.salary,
           u.username, u.email, u.role,
           d.id AS department_id, d.name AS department, b.id AS branch_id, b.name AS branch,
           dep.last_day, {ACCESS_ENDED_SQL} AS access_ended,
           COALESCE((now() AT TIME ZONE :business_tz)::date > dep.last_day, FALSE) AS has_left,
           EXISTS (SELECT 1 FROM app_user_credentials c WHERE c.user_id = u.id) AS has_sign_in
    FROM employees e
    JOIN users u ON u.id = e.user_id
    JOIN departments d ON d.id = u.department_id
    JOIN branches b ON b.id = d.branch_id
    LEFT JOIN app_employee_departures dep ON dep.user_id = u.id
"""


@dataclass(frozen=True)
class Employee:
    id: int
    user_id: int
    first_name: str
    last_name: str
    email: str
    username: str
    hire_date: date
    salary: Decimal
    department_id: int
    department: str
    branch_id: int
    branch: str
    status: str
    last_day: date | None
    # Can no longer use NEXORA. True before last_day if HR ended it early.
    access_ended: bool
    has_sign_in: bool
    # The caller's own record: shown, but another person has to edit it.
    is_self: bool


@dataclass(frozen=True)
class Department:
    id: int
    name: str
    branch_id: int
    branch: str


def _employee(row: Any, actor: UserContext) -> Employee:
    status = CURRENT if row.last_day is None else LEFT if row.has_left else LEAVING
    return Employee(
        id=int(row.id),
        user_id=int(row.user_id),
        first_name=row.first_name,
        last_name=row.last_name,
        email=row.email,
        username=row.username,
        hire_date=row.hire_date,
        salary=row.salary,
        department_id=int(row.department_id),
        department=row.department,
        branch_id=int(row.branch_id),
        branch=row.branch,
        status=status,
        last_day=row.last_day,
        access_ended=bool(row.access_ended),
        has_sign_in=bool(row.has_sign_in),
        is_self=str(row.user_id) == str(actor.user_id),
    )


# --- Reading ----------------------------------------------------------------


def list_employees(
    actor: UserContext,
    *,
    query: str | None = None,
    status: str | None = None,
    branch_id: int | None = None,
    department: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Employee], int]:
    """(one page of the employees the caller may see, how many match)."""

    scope_sql, params = actor.branch_scope.sql_filter("b.id")
    where = [scope_sql]
    params.update(tz_param())
    if query and query.strip():
        where.append(
            "(e.first_name || ' ' || e.last_name ILIKE :q ESCAPE '\\'"
            " OR u.email ILIKE :q ESCAPE '\\')"
        )
        escaped = re.sub(r"([\\%_])", r"\\\1", query.strip())
        params["q"] = f"%{escaped}%"
    if branch_id is not None:
        where.append("b.id = :branch_id")
        params["branch_id"] = branch_id
    if department:
        where.append("d.name = :department")
        params["department"] = department
    if status == CURRENT:
        where.append("dep.user_id IS NULL")
    elif status == LEAVING:
        where.append("dep.last_day >= (now() AT TIME ZONE :business_tz)::date")
    elif status == LEFT:
        where.append("dep.last_day < (now() AT TIME ZONE :business_tz)::date")

    filtered = _SELECT + " WHERE " + " AND ".join(where)
    with SessionLocal() as db:
        total = db.execute(text(f"SELECT count(*) FROM ({filtered}) AS found"), params).scalar()
        rows = db.execute(
            text(
                filtered + " ORDER BY e.first_name, e.last_name, e.id LIMIT :limit OFFSET :offset"
            ),
            {**params, "limit": limit, "offset": offset},
        ).all()
    return [_employee(row, actor) for row in rows], int(total or 0)


def options(actor: UserContext) -> tuple[list[tuple[int, str]], list[Department]]:
    """(branches, departments) the caller may put people in."""

    scope_sql, params = actor.branch_scope.sql_filter("b.id")
    with SessionLocal() as db:
        rows = db.execute(
            text(
                "SELECT d.id, d.name, b.id AS branch_id, b.name AS branch"
                " FROM departments d JOIN branches b ON b.id = d.branch_id"
                f" WHERE {scope_sql} ORDER BY b.id, d.name"
            ),
            params,
        ).all()
        branches = branch_refs(db, actor.branch_scope)
    return branches, [Department(int(r.id), r.name, int(r.branch_id), r.branch) for r in rows]


def _read(db: Any, employee_id: int, actor: UserContext) -> Employee:
    scope_sql, params = actor.branch_scope.sql_filter("b.id")
    row = db.execute(
        text(f"{_SELECT} WHERE e.id = :id AND {scope_sql}"),
        {**params, **tz_param(), "id": employee_id},
    ).first()
    if row is None:
        raise LookupError("No such employee.")
    return _employee(row, actor)


def get_employee(employee_id: int, actor: UserContext) -> Employee:
    with SessionLocal() as db:
        return _read(db, employee_id, actor)


# --- Checks -----------------------------------------------------------------


def _name(value: str, what: str) -> str:
    name = " ".join(value.split())
    if not name:
        raise ValueError(f"Enter a {what}.")
    if len(name) > 60:
        raise ValueError(f"The {what} can be at most 60 characters.")
    if not all(
        ch.isalpha() or unicodedata.category(ch)[0] == "M" or ch in " .'\u2019-" for ch in name
    ):
        raise ValueError(
            f"The {what} can only have letters, spaces, dots, hyphens and apostrophes."
        )
    return name


def clean_email(value: str) -> str:
    """The address as stored, or ValueError. Also used by the Users screen."""

    email = value.strip()
    if len(email) > 120:
        raise ValueError("The email can be at most 120 characters.")
    name, _, domain = email.partition("@")
    labels = domain.split(".")
    if (
        not _EMAIL_NAME.fullmatch(name)
        or len(labels) < 2
        or not all(_DOMAIN_LABEL.fullmatch(label) for label in labels)
    ):
        raise ValueError("Enter a valid email address, like name@company.com.")
    return email


def _salary(value: Decimal) -> Decimal:
    if not value.is_finite() or value <= 0:
        raise ValueError("The monthly salary must be more than 0.")
    if value >= _MAX_SALARY:
        raise ValueError("That monthly salary is too large. Check the number.")
    return value.quantize(Decimal("0.01"))


def _hire_date(db: Any, value: date) -> date:
    if value < _EARLIEST_HIRE or value > today(db) + timedelta(days=MAX_DAYS_AHEAD):
        raise ValueError("Check the start date: it must be 1950 or later, and within a year.")
    return value


def _department(db: Any, department_id: int, scope: BranchScope) -> None:
    branch_id = db.execute(
        text("SELECT branch_id FROM departments WHERE id = :id"), {"id": department_id}
    ).scalar()
    if branch_id is None or not scope.allows(branch_id):
        raise ValueError("Choose a department in a branch you can access.")


def email_taken(db: Any, email: str, except_user_id: int | None = None) -> bool:
    return bool(
        db.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM users WHERE lower(email) = lower(:email)"
                " AND id IS DISTINCT FROM CAST(:id AS integer))"
            ),
            {"email": email, "id": except_user_id},
        ).scalar()
    )


EMAIL_TAKEN = "Someone else already has this email."


def _username(first_name: str, last_name: str, user_id: int) -> str:
    """first.last.<id>, like the ERP's own; the id keeps it unique."""

    def plain(name: str) -> str:
        ascii_name = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
        return re.sub(r"[^a-z0-9]", "", ascii_name.lower())

    parts = [part for part in (plain(first_name), plain(last_name)) if part] or ["user"]
    suffix = f".{user_id}"
    return ".".join(parts)[: 36 - len(suffix)].rstrip(".") + suffix


def _audit(
    action: str, actor: UserContext, employee: Employee, ip_address: str | None, **detail: Any
) -> None:
    audit_service.record_event(
        action=action,
        status=audit_service.SUCCESS,
        user=actor,
        resource=f"user:{employee.username}",
        detail=detail or None,
        ip_address=ip_address,
    )


# --- Changing ---------------------------------------------------------------


def add_employee(
    actor: UserContext,
    *,
    first_name: str,
    last_name: str,
    email: str,
    department_id: int,
    hire_date: date,
    salary: Decimal,
    ip_address: str | None = None,
) -> Employee:
    """Add a new hire: no role and no sign-in until an administrator acts."""

    first_name, last_name = _name(first_name, "first name"), _name(last_name, "last name")
    email, salary = clean_email(email), _salary(salary)
    with SessionLocal() as db:
        _department(db, department_id, actor.branch_scope)
        _hire_date(db, hire_date)
        if email_taken(db, email):
            raise EmployeeConflictError(EMAIL_TAKEN)
        user_id = db.execute(
            text("SELECT nextval(pg_get_serial_sequence('users', 'id'))")
        ).scalar_one()
        try:
            db.execute(
                text(
                    # password_hash is the old ERP's column; NEXORA never reads it.
                    "INSERT INTO users (id, department_id, email, password_hash, role, username)"
                    " VALUES (:id, :department_id, :email, '', :role, :username)"
                ),
                {
                    "id": user_id,
                    "department_id": department_id,
                    "email": email,
                    "role": NO_ROLE,
                    "username": _username(first_name, last_name, user_id),
                },
            )
        except IntegrityError as exc:
            # Added by someone else a moment ago.
            raise EmployeeConflictError(EMAIL_TAKEN) from exc
        employee_id = db.execute(
            text(
                "INSERT INTO employees (first_name, last_name, hire_date, salary, user_id)"
                " VALUES (:first_name, :last_name, :hire_date, :salary, :user_id) RETURNING id"
            ),
            {
                "first_name": first_name,
                "last_name": last_name,
                "hire_date": hire_date,
                "salary": salary,
                "user_id": user_id,
            },
        ).scalar_one()
        db.commit()
        employee = _read(db, employee_id, actor)
    _audit(
        "employee_added",
        actor,
        employee,
        ip_address,
        department=employee.department,
        branch=employee.branch,
    )
    return employee


def _lock_for_change(db: Any, employee_id: int, actor: UserContext) -> Employee:
    """The employee, with both rows locked. Refuses the caller's own record."""

    employee = _read(db, employee_id, actor)
    if employee.is_self:
        raise EmployeeConflictError("You can't change your own record. Ask a colleague in HR.")
    db.execute(text("SELECT 1 FROM users WHERE id = :id FOR UPDATE"), {"id": employee.user_id})
    db.execute(text("SELECT 1 FROM employees WHERE id = :id FOR UPDATE"), {"id": employee.id})
    # Read again: it may have changed while waiting for the locks.
    return _read(db, employee_id, actor)


def edit_employee(
    employee_id: int,
    actor: UserContext,
    changes: dict[str, Any],
    ip_address: str | None = None,
) -> Employee:
    """Change the given fields: first_name, last_name, email, department_id,
    hire_date, salary. Fields already at that value are left alone."""

    with SessionLocal() as db:
        before = _lock_for_change(db, employee_id, actor)
        new: dict[str, Any] = {}
        if "first_name" in changes:
            new["first_name"] = _name(changes["first_name"], "first name")
        if "last_name" in changes:
            new["last_name"] = _name(changes["last_name"], "last name")
        if "email" in changes:
            new["email"] = clean_email(changes["email"])
        if "department_id" in changes:
            new["department_id"] = changes["department_id"]
        if "hire_date" in changes:
            new["hire_date"] = changes["hire_date"]
        if "salary" in changes:
            new["salary"] = _salary(changes["salary"])
        new = {key: value for key, value in new.items() if value != getattr(before, key)}
        if not new:
            return before

        if "department_id" in new:
            _department(db, new["department_id"], actor.branch_scope)
        if "hire_date" in new:
            _hire_date(db, new["hire_date"])
            if before.last_day is not None and new["hire_date"] > before.last_day:
                raise ValueError("The start date can't be after the last working day.")
        if "email" in new:
            # First the links: this waits for an invitation being accepted
            # right now, so the check below sees the sign-in it made.
            links._cancel_open_links(db, before.user_id, datetime.now(UTC))
            if db.get(UserCredential, before.user_id) is not None:
                raise EmployeeConflictError(
                    "This person already has a sign-in, so only an administrator can change "
                    "their email."
                )
            if email_taken(db, new["email"], before.user_id):
                raise EmployeeConflictError(EMAIL_TAKEN)

        user_columns = {"email", "department_id"} & new.keys()
        employee_columns = {"first_name", "last_name", "hire_date", "salary"} & new.keys()
        try:
            for table, columns, row_id in (
                ("users", user_columns, before.user_id),
                ("employees", employee_columns, before.id),
            ):
                if columns:
                    assignments = ", ".join(f"{column} = :{column}" for column in sorted(columns))
                    db.execute(
                        text(f"UPDATE {table} SET {assignments} WHERE id = :id"),
                        {**{column: new[column] for column in columns}, "id": row_id},
                    )
        except IntegrityError as exc:
            raise EmployeeConflictError(EMAIL_TAKEN) from exc
        after = _read(db, employee_id, actor)
        db.commit()

    # Which fields, never the salary itself: administrators read this log.
    detail: dict[str, Any] = {
        "changed": sorted("department" if key == "department_id" else key for key in new)
    }
    if "department_id" in new:
        detail["from"] = f"{before.department}, {before.branch}"
        detail["to"] = f"{after.department}, {after.branch}"
    _audit("employee_updated", actor, after, ip_address, **detail)
    return after


def lock_administrators(db: Any) -> None:
    """Take turns, until commit, with other changes that may remove one."""

    db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _ADMINISTRATORS_LOCK})


def other_administrators(db: Any, user_id: int) -> int:
    """Administrators who can sign in and aren't leaving, besides this one."""

    return int(
        db.execute(
            text(
                "SELECT count(*) FROM users u JOIN app_user_credentials c ON c.user_id = u.id"
                " WHERE lower(u.role) = 'admin' AND u.id <> :id"
                " AND c.is_active AND c.password_hash IS NOT NULL"
                " AND NOT EXISTS (SELECT 1 FROM app_employee_departures dep"
                "                 WHERE dep.user_id = u.id)"
            ),
            {"id": user_id},
        ).scalar()
        or 0
    )


def _end_access(db: Any, user_id: int, reason: str) -> None:
    now = datetime.now(UTC)
    db.execute(
        update(AuthSession)
        .where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now, revoke_reason=reason)
    )
    links._cancel_open_links(db, user_id, now)


def record_departure(
    employee_id: int,
    actor: UserContext,
    *,
    last_day: date,
    end_access_now: bool = False,
    ip_address: str | None = None,
) -> Employee:
    """Record, or correct, someone's last working day.

    Access ends after that day, or at once with end_access_now. Access
    that has ended stays ended, whatever the corrected day: only
    bring_back undoes it.
    """

    with SessionLocal() as db:
        lock_administrators(db)
        employee = _lock_for_change(db, employee_id, actor)
        if last_day < employee.hire_date:
            raise ValueError("The last working day can't be before the start date.")
        if last_day > today(db) + timedelta(days=MAX_DAYS_AHEAD):
            raise ValueError("The last working day must be within a year.")
        role = db.execute(
            text("SELECT lower(role) FROM users WHERE id = :id"), {"id": employee.user_id}
        ).scalar()
        if role == "admin" and other_administrators(db, employee.user_id) == 0:
            raise EmployeeConflictError(
                "This is the last administrator who can sign in. Give someone else "
                "administrator access first."
            )

        now = datetime.now(UTC)
        departure = db.get(EmployeeDeparture, employee.user_id)
        if departure is None:
            departure = EmployeeDeparture(user_id=employee.user_id, employee_id=employee.id)
            db.add(departure)
        if departure.access_ended_at is None and (end_access_now or employee.access_ended):
            departure.access_ended_at = now
        departure.last_day = last_day
        departure.recorded_by = int(actor.user_id)
        departure.recorded_at = now
        db.flush()
        if access_ended(db, employee.user_id):
            _end_access(db, employee.user_id, "left_company")
        after = _read(db, employee_id, actor)
        db.commit()
    _audit(
        "employee_leaving",
        actor,
        after,
        ip_address,
        last_day=last_day.isoformat(),
        access_ended=after.access_ended,
    )
    return after


def bring_back(employee_id: int, actor: UserContext, ip_address: str | None = None) -> Employee:
    """Undo a departure: a mistake, a change of plan, or a return.

    If access had ended, the sign-in is left disabled for an
    administrator to enable; a last day still ahead just goes away.
    """

    with SessionLocal() as db:
        employee = _lock_for_change(db, employee_id, actor)
        departure = db.get(EmployeeDeparture, employee.user_id)
        if departure is None:
            raise EmployeeConflictError("This person hasn't left.")
        if employee.access_ended:
            _end_access(db, employee.user_id, "left_company")
            credential = db.get(UserCredential, employee.user_id, with_for_update=True)
            if credential is not None:
                credential.is_active = False
        db.delete(departure)
        db.flush()
        after = _read(db, employee_id, actor)
        db.commit()
    _audit("employee_returned", actor, after, ip_address, needs_enabling=employee.access_ended)
    return after
