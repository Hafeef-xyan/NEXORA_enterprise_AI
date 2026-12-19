"""Branch-level access: which branches' business data a user may see.

Two independent checks decide what a user can read:

- Their ERP role gives domain permissions (app/auth/rbac.py): which
  kinds of data (sales, finance, operations, inventory, HR, documents).
- Their access level gives a branch scope (this module): which
  branches' records within those domains.

A Sales manager therefore still never sees finance data, and a CEO with
the finance role sees finance data for every branch.

Levels (NEXORA owns them; the ERP has no such concept):

    super_admin       every branch
    ceo               every branch
    regional_manager  the branches of their assigned region
    branch_manager    one branch: the assigned one, else their own
    employee          the assigned branches, else their own

A user without an access row gets a default: ERP admins are Super
Admins, everyone else is an Employee of their department's branch.

The scope is enforced where data is read: in the SQL of every business
tool (app/services/*_service.py), on both MCP servers, and in the raw
table browser. Anything that cannot prove a scope is refused (fail
closed); a missing or malformed scope never means "all branches".
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text

SUPER_ADMIN = "super_admin"
CEO = "ceo"
REGIONAL_MANAGER = "regional_manager"
BRANCH_MANAGER = "branch_manager"
EMPLOYEE = "employee"

# Highest first.
ACCESS_LEVELS: tuple[str, ...] = (
    SUPER_ADMIN,
    CEO,
    REGIONAL_MANAGER,
    BRANCH_MANAGER,
    EMPLOYEE,
)

ALL_BRANCH_LEVELS = frozenset({SUPER_ADMIN, CEO})

LEVEL_LABELS: dict[str, str] = {
    SUPER_ADMIN: "Super Admin",
    CEO: "CEO",
    REGIONAL_MANAGER: "Regional Manager",
    BRANCH_MANAGER: "Branch Manager",
    EMPLOYEE: "Employee",
}

# Every branch refusal starts with this, so the audit log can record it
# as a denial (app/mcp/policy.py is_access_denial).
DENIAL_PREFIX = "Access denied:"

# The claim value meaning every branch. Anything else must be a list of
# branch ids.
ALL_CLAIM = "all"


class BranchAccessError(ValueError):
    """A request for data outside the caller's branches.

    A ValueError, so the MCP tools turn it into a tool error the agent
    reads and explains to the user.
    """


@dataclass(frozen=True)
class BranchScope:
    """The branches whose business data a user may read."""

    all_branches: bool = False
    branch_ids: frozenset[int] = frozenset()

    @classmethod
    def all(cls) -> BranchScope:
        return cls(all_branches=True)

    @classmethod
    def only(cls, branch_ids: Iterable[int]) -> BranchScope:
        return cls(branch_ids=frozenset(int(b) for b in branch_ids))

    @classmethod
    def none(cls) -> BranchScope:
        return cls()

    @property
    def is_empty(self) -> bool:
        return not self.all_branches and not self.branch_ids

    def allows(self, branch_id: int | None) -> bool:
        if self.all_branches:
            return True
        return branch_id is not None and int(branch_id) in self.branch_ids

    def to_claim(self) -> str | list[int]:
        """Plain-data form, for graph state, tool metadata and tokens."""

        return ALL_CLAIM if self.all_branches else sorted(self.branch_ids)

    @classmethod
    def from_claim(cls, value: Any) -> BranchScope:
        """Rebuild a scope from its claim, refusing anything malformed.

        Raises ValueError for a missing or malformed value: callers
        treat that as "no access", never as "all branches".
        """

        if value == ALL_CLAIM:
            return cls.all()

        if isinstance(value, (list, tuple)) and all(
            isinstance(item, int) and not isinstance(item, bool) for item in value
        ):
            return cls.only(value)

        raise ValueError("missing or malformed branch scope")

    def sql_filter(
        self, column: str, param: str = "scope_branch_ids"
    ) -> tuple[str, dict[str, Any]]:
        """A SQL condition limiting `column` to this scope, with its params.

        Every branch: "TRUE". No branch: "FALSE", so nothing leaks.
        """

        if self.all_branches:
            return "TRUE", {}
        if not self.branch_ids:
            return "FALSE", {}
        return f"{column} = ANY(:{param})", {param: sorted(self.branch_ids)}


@dataclass(frozen=True)
class AccessProfile:
    """A user's access level and the branch scope it resolves to."""

    level: str
    scope: BranchScope
    region_id: int | None = None
    region_name: str | None = None


def default_level(role: str | None) -> str:
    """The level of a user nobody has assigned one yet."""

    return SUPER_ADMIN if (role or "").strip().lower() == "admin" else EMPLOYEE


_ACCESS_ROW = text(
    """
    SELECT a.level, a.region_id, r.name AS region_name
    FROM app_user_access AS a
    LEFT JOIN app_regions AS r ON r.id = a.region_id
    WHERE a.user_id = :user_id
    """
)

_ASSIGNED_BRANCHES = text("SELECT branch_id FROM app_user_branches WHERE user_id = :user_id")

_REGION_BRANCHES = text("SELECT branch_id FROM app_region_branches WHERE region_id = :region_id")


def resolve_access(
    db: Any,
    user_id: int,
    role: str | None,
    home_branch_id: int | None,
) -> AccessProfile:
    """Work out a user's level and branch scope from the database.

    `db` is a SQLAlchemy session or connection. `home_branch_id` is the
    branch of the user's ERP department.
    """

    row = db.execute(_ACCESS_ROW, {"user_id": user_id}).first()
    level = row.level if row is not None else default_level(role)
    region_id = row.region_id if row is not None else None
    region_name = row.region_name if row is not None else None

    if level in ALL_BRANCH_LEVELS:
        return AccessProfile(level, BranchScope.all(), region_id, region_name)

    if level == REGIONAL_MANAGER:
        if region_id is None:
            # A regional manager without a region sees no branch.
            return AccessProfile(level, BranchScope.none(), None, None)
        branches = db.execute(_REGION_BRANCHES, {"region_id": region_id}).scalars().all()
        return AccessProfile(level, BranchScope.only(branches), region_id, region_name)

    assigned = db.execute(_ASSIGNED_BRANCHES, {"user_id": user_id}).scalars().all()

    if level == BRANCH_MANAGER:
        # Exactly one branch. Writes enforce a single assignment; if the
        # data says otherwise, grant nothing rather than guess.
        if len(assigned) > 1:
            return AccessProfile(level, BranchScope.none())
        branch = assigned[0] if assigned else home_branch_id
        return AccessProfile(level, BranchScope.only([branch] if branch is not None else []))

    if level == EMPLOYEE:
        branches = assigned or ([home_branch_id] if home_branch_id is not None else [])
        return AccessProfile(level, BranchScope.only(branches))

    # An unknown level in the database grants nothing.
    return AccessProfile(level, BranchScope.none())


def branch_refs(db: Any, scope: BranchScope) -> list[tuple[int, str]]:
    """(id, name) of the branches in a scope, in branch order."""

    if scope.all_branches:
        rows = db.execute(text("SELECT id, name FROM branches ORDER BY id")).all()
    elif scope.branch_ids:
        rows = db.execute(
            text("SELECT id, name FROM branches WHERE id = ANY(:ids) ORDER BY id"),
            {"ids": sorted(scope.branch_ids)},
        ).all()
    else:
        rows = []
    return [(int(row.id), row.name) for row in rows]


def branch_names(db: Any, scope: BranchScope) -> list[str]:
    """Names of the branches in a scope, in branch order."""

    return [name for _, name in branch_refs(db, scope)]


def region_name(db: Any, user_id: int) -> str | None:
    """The region assigned to a user, if any."""

    row = db.execute(_ACCESS_ROW, {"user_id": user_id}).first()
    return row.region_name if row is not None else None


def coverage(db: Any, scope: BranchScope) -> str | list[str]:
    """What a result covers, for tool output: "all branches" or names."""

    return "all branches" if scope.all_branches else branch_names(db, scope)


def ensure_branch_allowed(
    db: Any, scope: BranchScope, branch_id: int, branch_name: str | None = None
) -> None:
    """Refuse a named branch outside the scope, saying what is allowed."""

    if scope.allows(branch_id):
        return

    allowed = branch_names(db, scope)
    real_name = db.execute(
        text("SELECT name FROM branches WHERE id = :id"), {"id": branch_id}
    ).scalar()
    who = real_name or branch_name or f"branch {branch_id}"
    if not allowed:
        raise BranchAccessError(
            f"{DENIAL_PREFIX} the user does not have access to {who}, or to "
            "any branch. Do not retry. Tell the user to ask an administrator."
        )
    raise BranchAccessError(
        f"{DENIAL_PREFIX} the user does not have access to {who}. The user's "
        f"branches: {', '.join(allowed)}. Do not retry with another branch "
        "the user did not ask for. Tell the user which branches they can see."
    )


def not_found_message(kind: str, record_id: Any, scope: BranchScope) -> str:
    """The same answer for a missing record and one in another branch.

    Telling them apart would reveal that a record exists elsewhere.
    """

    if scope.all_branches:
        return f"{kind} with id {record_id} not found"
    return f"{kind} with id {record_id} not found in the branches you can access"


def ensure_warehouse_allowed(db: Any, scope: BranchScope, warehouse_id: int) -> None:
    """Refuse a warehouse outside the scope, as if it did not exist."""

    if scope.all_branches:
        return
    branch_id = db.execute(
        text("SELECT branch_id FROM warehouses WHERE id = :id"),
        {"id": warehouse_id},
    ).scalar()
    if not scope.allows(branch_id):
        raise BranchAccessError(not_found_message("Warehouse", warehouse_id, scope))


def require_all_branches(scope: BranchScope, what: str) -> None:
    """Refuse company-wide data (it cannot be split by branch)."""

    if not scope.all_branches:
        raise BranchAccessError(
            f"{DENIAL_PREFIX} {what} covers every branch, so only users with "
            "access to all branches can see it. Do not retry. Tell the user."
        )
