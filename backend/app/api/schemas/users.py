from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.api.schemas.auth import BranchRef

Status = Literal["active", "invited", "no_login", "locked", "disabled", "left"]
Level = Literal["super_admin", "ceo", "regional_manager", "branch_manager", "employee"]


class PersonAccess(BaseModel):
    level: Level
    level_label: str
    # True when no level was set: the default for the person's role.
    is_default: bool
    region_id: int | None
    region: str | None
    all_branches: bool
    branches: list[BranchRef]


class Person(BaseModel):
    """Someone in the ERP, with their NEXORA sign-in and access."""

    user_id: int
    username: str
    email: str
    role: str
    department: str | None
    # The branch of their ERP department.
    branch: BranchRef | None
    # active: can sign in; invited: an invitation is open; no_login:
    # never set up; locked: too many wrong passwords; disabled;
    # left: HR recorded that they left the company.
    status: Status
    last_login_at: datetime | None
    password_changed_at: datetime | None
    active_sessions: int
    invite_expires_at: datetime | None
    locked_until: datetime | None
    access: PersonAccess
    # For someone with no role yet: the usual one for their department.
    suggested_role: str | None


class PeoplePage(BaseModel):
    people: list[Person]
    total: int


class Region(BaseModel):
    id: int
    name: str
    branch_ids: list[int]


class AccessOptions(BaseModel):
    """What the access editor offers."""

    levels: list[dict[str, str]]
    # Role codes an administrator can give.
    roles: list[str]
    regions: list[Region]
    branches: list[BranchRef]


class SetAccessRequest(BaseModel):
    level: Level
    # Only for regional_manager.
    region_id: int | None = None
    # branch_manager: at most one; employee: any (none: their own branch).
    branch_ids: list[int] = Field(default_factory=list, max_length=100)


class SetEmailRequest(BaseModel):
    email: str = Field(max_length=254)


class SetRoleRequest(BaseModel):
    role: str = Field(max_length=16)


class LinkSent(BaseModel):
    detail: str
    expires_at: datetime


class SessionsEnded(BaseModel):
    sessions_ended: int
