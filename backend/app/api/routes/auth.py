from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy import text

from app.api.deps import client_ip, get_current_user
from app.api.schemas.auth import (
    BranchAccess,
    BranchRef,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LogoutAllResponse,
    PasswordLink,
    PasswordLinkRequest,
    RefreshRequest,
    TokenResponse,
    UsePasswordLinkRequest,
    UserProfile,
)
from app.auth import links, service
from app.auth.branch_access import LEVEL_LABELS, REGIONAL_MANAGER, branch_refs, region_name
from app.auth.context import UserContext
from app.auth.throttle import login_throttle, reset_account_throttle, reset_ip_throttle
from app.core.config import settings
from app.database.connection import SessionLocal
from app.services import audit_service

router = APIRouter(prefix="/auth", tags=["Auth"])

INVALID_LOGIN = "Incorrect username or password."
TOO_MANY_ATTEMPTS = "Too many failed sign-in attempts. Please try again later."


# The refresh cookie is sent only to the auth routes, never to /chat.
REFRESH_COOKIE_PATH = "/api/v1/auth"
INVALID_REFRESH = "Your session has ended. Please sign in again."

# Clients that can't keep a cookie (scripts, CLIs, MCP clients) send
# "X-Token-Delivery: body" when signing in to get the refresh token in
# the response body too, then send it back in the body to /refresh.
# Browsers rely on the httpOnly cookie alone, so a script injected into
# the page can use the session but never read the token that renews it.
TOKEN_DELIVERY_HEADER = "x-token-delivery"  # noqa: S105 (a header name)


def _token_response(
    result: service.LoginResult, response: Response, *, in_body: bool
) -> TokenResponse:
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME,
        result.refresh_token,
        max_age=result.refresh_expires_in,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite="strict",
    )
    return TokenResponse(
        access_token=result.access_token,
        expires_in=result.expires_in,
        refresh_token=result.refresh_token if in_body else None,
        refresh_expires_in=result.refresh_expires_in,
        user=_profile(result.user),
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(
        settings.REFRESH_COOKIE_NAME,
        path=REFRESH_COOKIE_PATH,
        httponly=True,
        secure=settings.REFRESH_COOKIE_SECURE,
        samesite="strict",
    )


def _profile(user: UserContext) -> UserProfile:
    scope = user.branch_scope
    with SessionLocal() as db:
        branches = branch_refs(db, scope)
        region = (
            region_name(db, int(user.user_id)) if user.access_level == REGIONAL_MANAGER else None
        )
        home = (
            db.execute(
                text("SELECT id, name FROM branches WHERE id = :id"), {"id": user.branch_id}
            ).first()
            if user.branch_id is not None
            else None
        )

    return UserProfile(
        user_id=user.user_id,
        username=user.username,
        email=user.email,
        role=user.role,
        department=user.department,
        branch_id=user.branch_id,
        branch=BranchRef(id=int(home.id), name=home.name) if home else None,
        permissions=sorted(user.permissions),
        access=BranchAccess(
            level=user.access_level,
            level_label=LEVEL_LABELS.get(user.access_level, user.access_level),
            all_branches=scope.all_branches,
            branches=[BranchRef(id=branch_id, name=name) for branch_id, name in branches],
            region=region,
        ),
    )


@router.post("/login", response_model=TokenResponse)
def login(
    request: Request,
    response: Response,
    form: OAuth2PasswordRequestForm = Depends(),
):
    """Sign in with username (or email) and password.

    Form-encoded (OAuth2 password flow), so the /docs Authorize
    button works. Returns a short-lived bearer access token; the refresh
    token is set as an httpOnly cookie, and also returned in the body
    when the request has the header "X-Token-Delivery: body".
    """

    ip_address = client_ip(request)

    # Refuse before checking the password: a throttled client can
    # neither guess nor add failures to other users' accounts.
    retry_after = login_throttle.retry_after(ip_address)
    if retry_after:
        audit_service.record_event(
            action="login",
            status=audit_service.FAILURE,
            user=None,
            username=form.username[:255],
            detail={"reason": "too many failed logins from this IP"},
            ip_address=ip_address,
        )
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=TOO_MANY_ATTEMPTS,
            headers={"Retry-After": str(retry_after)},
        )

    try:
        result = service.authenticate(
            form.username,
            form.password,
            ip_address=ip_address,
            user_agent=request.headers.get("user-agent"),
        )
    except service.AuthenticationError as exc:
        login_throttle.record_failure(ip_address)
        if isinstance(exc, service.AccountLockedError):
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=TOO_MANY_ATTEMPTS,
            ) from exc
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=INVALID_LOGIN,
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    in_body = request.headers.get(TOKEN_DELIVERY_HEADER, "").strip().lower() == "body"
    return _token_response(result, response, in_body=in_body)


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    response: Response,
    body: RefreshRequest | None = None,
):
    """Get a new access token (and a new refresh token).

    Uses the refresh token from the body, or else the cookie. Each
    refresh token works once; reusing one ends the whole session. The
    new refresh token comes back the way the old one came: in the body
    for a token sent in the body, only as the cookie for the cookie.
    """

    body_token = body.refresh_token if body else None
    token = body_token or request.cookies.get(settings.REFRESH_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=401, detail=INVALID_REFRESH)

    try:
        result = service.refresh(token, ip_address=client_ip(request))
    except service.RefreshError:
        _clear_refresh_cookie(response)
        raise HTTPException(
            status_code=401,
            detail=INVALID_REFRESH,
            headers={"set-cookie": response.headers.get("set-cookie", "")},
        ) from None

    return _token_response(result, response, in_body=body_token is not None)


@router.post("/logout", status_code=204)
def logout(
    request: Request,
    user: UserContext = Depends(get_current_user),
):
    """Sign out this device: its access and refresh tokens stop working now."""

    service.logout(user, ip_address=client_ip(request))
    response = Response(status_code=204)
    _clear_refresh_cookie(response)
    return response


@router.post("/logout-all", response_model=LogoutAllResponse)
def logout_all(
    request: Request,
    response: Response,
    user: UserContext = Depends(get_current_user),
):
    """Sign out every device of the caller."""

    count = service.logout_all(user, ip_address=client_ip(request))
    _clear_refresh_cookie(response)
    return LogoutAllResponse(sessions_revoked=count)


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
        ) from None
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return Response(status_code=204)


RESET_REQUEST_REPLY = (
    "If that email belongs to a NEXORA account, a link to reset the password is on its way. "
    "It works once, for {minutes} minutes."
)


@router.post("/forgot-password", status_code=202, response_model=ForgotPasswordResponse)
def forgot_password(body: ForgotPasswordRequest, request: Request, background: BackgroundTasks):
    """Email a single-use password reset link.

    The reply is the same whether or not the email belongs to an
    account, and the work happens after the reply, so neither the
    answer nor its timing reveals which emails exist. Requests over the
    per-IP or per-email limit are dropped (still answered the same) and
    audited.
    """

    ip_address = client_ip(request)
    email = body.email.strip().lower()
    reply = ForgotPasswordResponse(
        detail=RESET_REQUEST_REPLY.format(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES)
    )

    if reset_ip_throttle.retry_after(ip_address) or reset_account_throttle.retry_after(email):
        audit_service.record_event(
            action="password_reset_requested",
            status=audit_service.DENIED,
            username=email[:255],
            detail={"emailed": False, "reason": "too many reset requests"},
            ip_address=ip_address,
        )
        return reply

    reset_ip_throttle.record_failure(ip_address)
    reset_account_throttle.record_failure(email)
    background.add_task(links.request_password_reset, email, ip_address)
    return reply


@router.post(
    "/password-link",
    response_model=PasswordLink,
    responses={410: {"description": "The link has expired, was used, or never existed."}},
)
def inspect_password_link(body: PasswordLinkRequest):
    """What a reset or invitation link is for, before choosing a password."""

    try:
        info = links.inspect(body.token)
    except links.LinkError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc
    return PasswordLink(
        purpose=info.purpose,
        username=info.username,
        email=info.email,
        expires_at=info.expires_at,
    )


@router.post(
    "/password-link/use",
    status_code=204,
    responses={410: {"description": "The link has expired, was used, or never existed."}},
)
def use_password_link(body: UsePasswordLinkRequest, request: Request):
    """Choose a password through a reset or invitation link.

    Spends the link (and any other open link of the account), unlocks
    the account, and ends every session. Then sign in with the new
    password.
    """

    try:
        links.use(body.token, body.new_password, ip_address=client_ip(request))
    except links.LinkError as exc:
        raise HTTPException(status_code=status.HTTP_410_GONE, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
    return Response(status_code=204)
