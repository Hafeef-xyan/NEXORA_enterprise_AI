"""The admin Users screen: people, sign-in and access (users:manage).

Managing people spans every branch, so it also needs access to all
branches. Every action is audited with the administrator who made it.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.deps import client_ip, require_permission
from app.api.schemas.auth import BranchRef
from app.api.schemas.users import (
    AccessOptions,
    LinkSent,
    PeoplePage,
    Person,
    PersonAccess,
    Region,
    SessionsEnded,
    SetAccessRequest,
    SetEmailRequest,
    SetRoleRequest,
)
from app.auth import links
from app.auth.branch_access import ACCESS_LEVELS, LEVEL_LABELS
from app.auth.context import UserContext
from app.auth.rbac import ROLE_PERMISSIONS, USERS_MANAGE
from app.services import email_service
from app.services import user_admin_service as people

router = APIRouter(prefix="/admin/users", tags=["Users"])

manage_users = require_permission(USERS_MANAGE, all_branches=True)

EMAIL_NOT_SET_UP = "Email isn't set up, so no link can be sent. Set SMTP_HOST (locally: start Mailpit) and try again."
EMAIL_FAILED = "The email couldn't be sent. Check the mail server, then try again."


def _person(person: people.Person) -> Person:
    return Person(
        user_id=person.user_id,
        username=person.username,
        email=person.email,
        role=person.role,
        department=person.department,
        branch=BranchRef(id=person.branch_id, name=person.branch_name)
        if person.branch_id is not None and person.branch_name
        else None,
        status=person.status,
        last_login_at=person.last_login_at,
        password_changed_at=person.password_changed_at,
        active_sessions=person.active_sessions,
        invite_expires_at=person.invite_expires_at,
        locked_until=person.locked_until,
        access=PersonAccess(
            level=person.level,
            level_label=person.level_label,
            is_default=person.level_is_default,
            region_id=person.region_id,
            region=person.region,
            all_branches=person.all_branches,
            branches=[BranchRef(id=i, name=n) for i, n in person.branches],
        ),
        suggested_role=person.suggested_role,
    )


def _found(action):
    """Run an action, turning service errors into API errors."""

    try:
        return action()
    except LookupError:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No such user.") from None
    except links.AccountStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("", response_model=PeoplePage)
def list_people(
    q: str | None = Query(default=None, max_length=120, description="Part of a username or email."),
    role: str | None = Query(default=None, max_length=16),
    status_: Literal["active", "invited", "no_login", "locked", "disabled", "left"] | None = Query(
        default=None, alias="status"
    ),
    branch_id: int | None = Query(default=None, description="Home branch."),
    level: Literal["super_admin", "ceo", "regional_manager", "branch_manager", "employee"]
    | None = None,
    _: UserContext = Depends(manage_users),
):
    """Everyone in the ERP with their sign-in state and access, by username."""

    found = people.list_people(query=q, role=role, status=status_, branch_id=branch_id, level=level)
    return PeoplePage(people=[_person(p) for p in found], total=len(found))


@router.get("/options", response_model=AccessOptions)
def access_options(_: UserContext = Depends(manage_users)):
    """Levels, regions and branches for the access editor."""

    regions, branches = people.regions()
    return AccessOptions(
        levels=[{"id": level, "label": LEVEL_LABELS[level]} for level in ACCESS_LEVELS],
        roles=list(ROLE_PERMISSIONS),
        regions=[Region(**region) for region in regions],
        branches=[BranchRef(id=i, name=n) for i, n in branches],
    )


@router.get("/{user_id}", response_model=Person)
def get_person(user_id: int, _: UserContext = Depends(manage_users)):
    return _person(_found(lambda: people.get_person(user_id)))


def _send(send, user_id: int, actor: UserContext, request: Request, what: str) -> LinkSent:
    try:
        expires_at = _found(lambda: send(user_id, actor, client_ip(request)))
    except email_service.EmailNotConfiguredError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=EMAIL_NOT_SET_UP
        ) from None
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=EMAIL_FAILED) from None
    person = people.get_person(user_id)
    return LinkSent(detail=f"{what} sent to {person.email}.", expires_at=expires_at)


@router.post("/{user_id}/invite", response_model=LinkSent)
def invite(user_id: int, request: Request, actor: UserContext = Depends(manage_users)):
    """Email an invitation to choose a password. Sending again cancels the earlier one."""

    return _send(links.send_invite, user_id, actor, request, "Invitation")


@router.post("/{user_id}/reset-link", response_model=LinkSent)
def send_reset_link(user_id: int, request: Request, actor: UserContext = Depends(manage_users)):
    """Email a password reset link to someone who has a password."""

    return _send(links.send_reset_link, user_id, actor, request, "Reset link")


@router.post("/{user_id}/disable", response_model=Person)
def disable(user_id: int, request: Request, actor: UserContext = Depends(manage_users)):
    """Stop sign-in: ends their sessions and cancels open links."""

    return _person(_found(lambda: people.set_active(user_id, False, actor, client_ip(request))))


@router.post("/{user_id}/enable", response_model=Person)
def enable(user_id: int, request: Request, actor: UserContext = Depends(manage_users)):
    return _person(_found(lambda: people.set_active(user_id, True, actor, client_ip(request))))


@router.post("/{user_id}/unlock", response_model=Person)
def unlock(user_id: int, request: Request, actor: UserContext = Depends(manage_users)):
    """Clear a lock from too many wrong passwords."""

    return _person(_found(lambda: people.unlock(user_id, actor, client_ip(request))))


@router.post("/{user_id}/sign-out", response_model=SessionsEnded)
def sign_out_everywhere(user_id: int, request: Request, actor: UserContext = Depends(manage_users)):
    """End every session of this person on every device."""

    count = _found(lambda: people.sign_out_everywhere(user_id, actor, client_ip(request)))
    return SessionsEnded(sessions_ended=count)


@router.post("/{user_id}/email", response_model=Person)
def set_email(
    user_id: int,
    body: SetEmailRequest,
    request: Request,
    actor: UserContext = Depends(manage_users),
):
    """Change where their invitations and password resets go. Cancels open links."""

    return _person(_found(lambda: people.set_email(user_id, body.email, actor, client_ip(request))))


@router.post("/{user_id}/role", response_model=Person)
def set_role(
    user_id: int,
    body: SetRoleRequest,
    request: Request,
    actor: UserContext = Depends(manage_users),
):
    """Choose their role. Applies from their next request."""

    return _person(_found(lambda: people.set_role(user_id, body.role, actor, client_ip(request))))


@router.post("/{user_id}/access", response_model=Person)
def set_access(user_id: int, body: SetAccessRequest, actor: UserContext = Depends(manage_users)):
    """Set the access level, region and branches. Applies from their next request."""

    return _person(
        _found(
            lambda: people.set_access(
                user_id,
                body.level,
                region_id=body.region_id,
                branch_ids=body.branch_ids,
                actor=actor,
            )
        )
    )


@router.delete("/{user_id}/access", response_model=Person)
def reset_access(user_id: int, actor: UserContext = Depends(manage_users)):
    """Back to the default level for their role."""

    return _person(_found(lambda: people.reset_access(user_id, actor)))
