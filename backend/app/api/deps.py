"""Shared FastAPI dependencies: authentication, permissions, services."""

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer

from app.auth.context import UserContext
from app.auth.security import TokenError
from app.auth.service import resolve_token
from app.services import audit_service
from app.services.chat_service import ChatService

# tokenUrl lets the "Authorize" button in /docs sign in.
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/v1/auth/login",
    auto_error=False,
)

_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Not authenticated.",
    headers={"WWW-Authenticate": "Bearer"},
)


def client_ip(request: Request) -> str | None:
    """The caller's address, for the audit log.

    Uses the direct connection address. Behind a reverse proxy, run
    uvicorn with --proxy-headers so this is the real client.
    """

    return request.client.host if request.client else None


def get_current_user(
    token: str | None = Depends(oauth2_scheme),
) -> UserContext:
    """Return the authenticated caller or answer 401.

    A sync dependency, so FastAPI runs the token's database check in
    its thread pool instead of blocking the event loop.
    """

    if not token:
        raise _UNAUTHORIZED

    try:
        return resolve_token(token)
    except TokenError:
        raise _UNAUTHORIZED from None


def get_optional_user(
    token: str | None = Depends(oauth2_scheme),
) -> UserContext | None:
    """The caller if a valid token came with the request, else None.

    For routes open to everyone that show more to some (readiness).
    """

    if not token:
        return None

    try:
        return resolve_token(token)
    except TokenError:
        return None


def require_permission(
    permission: str,
    *,
    or_permission: str | None = None,
    all_branches: bool = False,
) -> Callable[..., UserContext]:
    """Dependency factory: the caller must hold `permission` (or `or_permission`).

    With all_branches, the caller must also see every branch: for data
    that cannot be limited to some branches (the raw table browser).
    Denials are written to the audit log.
    """

    def dependency(
        request: Request,
        user: UserContext = Depends(get_current_user),
    ) -> UserContext:
        if not (user.has(permission) or (or_permission and user.has(or_permission))):
            audit_service.record_event(
                action="access_denied",
                status=audit_service.DENIED,
                user=user,
                resource=f"{request.method} {request.url.path}",
                detail={"required_permission": permission},
                ip_address=client_ip(request),
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have permission to access this resource.",
            )

        if all_branches and not user.branch_scope.all_branches:
            audit_service.record_event(
                action="access_denied",
                status=audit_service.DENIED,
                user=user,
                resource=f"{request.method} {request.url.path}",
                detail={"required_permission": permission, "required_scope": "all branches"},
                ip_address=client_ip(request),
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This shows every branch's data, so it needs access to all branches.",
            )

        return user

    return dependency


def get_chat_service(request: Request) -> ChatService:
    """Return the chat service built at startup."""

    service = getattr(request.app.state, "chat_service", None)

    if service is None:
        raise HTTPException(
            status_code=503,
            detail="The chat service is not available.",
        )

    return service
