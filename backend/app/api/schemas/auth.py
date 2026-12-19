from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class BranchRef(BaseModel):
    id: int
    name: str


class BranchAccess(BaseModel):
    """Which branches' business data the user may read."""

    # super_admin, ceo, regional_manager, branch_manager or employee
    level: str
    # The level's display name, e.g. "Regional Manager".
    level_label: str
    # True for every branch; `branches` then lists them all.
    all_branches: bool
    branches: list[BranchRef]
    # Only for a Regional Manager.
    region: str | None = None


class UserProfile(BaseModel):
    user_id: str
    username: str
    email: str
    role: str
    department: str | None
    # Branch of the user's ERP department.
    branch_id: int | None
    # The same branch with its name, which may lie outside `access`.
    branch: BranchRef | None = None
    permissions: list[str]
    access: BranchAccess


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105 (the OAuth2 token type)
    expires_in: int
    # Always set as an httpOnly cookie. In the body only for clients
    # that ask for it (see TOKEN_DELIVERY_HEADER in routes/auth.py):
    # page scripts never see a browser's refresh token.
    refresh_token: str | None = None
    refresh_expires_in: int
    user: UserProfile


class RefreshRequest(BaseModel):
    # Omit to use the refresh cookie.
    refresh_token: str | None = Field(default=None, max_length=256)


class LogoutAllResponse(BaseModel):
    sessions_revoked: int


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class ForgotPasswordRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)


class ForgotPasswordResponse(BaseModel):
    detail: str


class PasswordLinkRequest(BaseModel):
    # From the link's #token=... fragment.
    token: str = Field(min_length=16, max_length=256)


class PasswordLink(BaseModel):
    """What a valid link is for, so the page can greet the person."""

    # password_reset or invite
    purpose: str
    username: str
    email: str
    expires_at: datetime


class UsePasswordLinkRequest(PasswordLinkRequest):
    new_password: str = Field(min_length=1, max_length=256)


class AuditActor(BaseModel):
    """Someone who appears in the audit log."""

    user_id: str
    username: str | None
    last_seen: datetime


class AuditEvent(BaseModel):
    id: int
    created_at: datetime
    user_id: str | None
    username: str | None
    role: str | None
    action: str
    resource: str | None
    status: str
    ip_address: str | None
    detail: dict[str, Any]
