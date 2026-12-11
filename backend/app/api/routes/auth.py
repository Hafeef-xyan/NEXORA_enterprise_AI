from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm

from app.api.deps import client_ip, get_current_user
from app.api.schemas.auth import (
    ChangePasswordRequest,
    TokenResponse,
    UserProfile,
)
from app.auth import service
from app.auth.context import UserContext


router = APIRouter(prefix="/auth", tags=["Auth"])

INVALID_LOGIN = "Incorrect username or password."


def _profile(user: UserContext) -> UserProfile:
    return UserProfile(
        user_id=user.user_id,
        username=user.username,
        email=user.email,
        role=user.role,
        department=user.department,
        branch_id=user.branch_id,
        permissions=sorted(user.permissions),
    )


@router.post("/login", response_model=TokenResponse)
def login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
):
    """Sign in with username (or email) and password.

    Form-encoded (OAuth2 password flow), so the /docs Authorize
    button works. Returns a bearer access token.
    """

    try:
        result = service.authenticate(
            form.username,
            form.password,
            ip_address=client_ip(request),
        )
    except service.AccountLockedError:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                "Too many failed sign-in attempts. "
                "Please try again later."
            ),
        )
    except service.AuthenticationError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=INVALID_LOGIN,
            headers={"WWW-Authenticate": "Bearer"},
        )

    return TokenResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        user=_profile(result.user),
    )


@router.get("/me", response_model=UserProfile)
def me(user: UserContext = Depends(get_current_user)):
    """The signed-in user and their permissions."""

    return _profile(user)


@router.post("/change-password", status_code=204)
def change_password(
    body: ChangePasswordRequest,
    request: Request,
    user: UserContext = Depends(get_current_user),
):
    """Change your own password. Signs out every existing session."""

    try:
        service.change_password(
            user,
            body.current_password,
            body.new_password,
            ip_address=client_ip(request),
        )
    except service.AuthenticationError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The current password is incorrect.",
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    return Response(status_code=204)
