"""The trusted identity of the caller."""

from dataclasses import dataclass, field
from typing import Any

from app.auth.branch_access import EMPLOYEE, BranchScope


@dataclass(frozen=True)
class UserContext:
    """Who is calling, as established by authentication.

    Built only from a verified token and the database, never from the
    request body or from model output. It travels through the graph
    state and the tool config so every layer can check permissions.
    """

    user_id: str
    role: str
    permissions: frozenset[str] = field(default_factory=frozenset)
    username: str = ""
    email: str = ""
    department: str | None = None
    # Branch of the user's ERP department.
    branch_id: int | None = None
    # Access level and the branches whose business data the user may
    # read (app/auth/branch_access.py). The default grants no branch:
    # a context built without resolving access sees nothing.
    access_level: str = EMPLOYEE
    branch_scope: BranchScope = field(default_factory=BranchScope.none)
    # The sign-in session the access token belongs to (for logout).
    session_id: str | None = None

    def has(self, permission: str) -> bool:
        return permission in self.permissions

    def to_claims(self) -> dict[str, Any]:
        """Plain-data form, for graph state and tool config."""

        return {
            "user_id": self.user_id,
            "username": self.username,
            "role": self.role,
            "permissions": sorted(self.permissions),
            "access_level": self.access_level,
            "branch_scope": self.branch_scope.to_claim(),
        }
