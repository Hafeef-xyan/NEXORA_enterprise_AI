from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class UserProfile(BaseModel):
    user_id: str
    username: str
    email: str
    role: str
    department: str | None
    branch_id: int | None
    permissions: list[str]


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    # Also set as an httpOnly cookie. Browser apps should rely on the
    # cookie and ignore this field; other clients (CLI, MCP) use it.
    refresh_token: str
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
