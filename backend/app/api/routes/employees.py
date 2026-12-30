"""Employee records for HR (employees:manage): add, edit, leave, return.

Limited to the caller's branches. Someone outside them is "not found",
so the reply doesn't confirm they exist. Every change is audited.
"""

from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status

from app.api.deps import client_ip, require_permission
from app.api.schemas.auth import BranchRef
from app.api.schemas.employees import (
    AddEmployeeRequest,
    DepartmentRef,
    DepartureRequest,
    EditEmployeeRequest,
    Employee,
    EmployeeOptions,
    EmployeesPage,
)
from app.auth.context import UserContext
from app.auth.departures import today
from app.auth.rbac import EMPLOYEES_MANAGE
from app.database.connection import SessionLocal
from app.services import employee_service as service

router = APIRouter(prefix="/employees", tags=["Employees"])

manage_employees = require_permission(EMPLOYEES_MANAGE)


def _employee(found: service.Employee) -> Employee:
    return Employee(
        id=found.id,
        first_name=found.first_name,
        last_name=found.last_name,
        email=found.email,
        username=found.username,
        hire_date=found.hire_date,
        monthly_salary=float(found.salary),
        department_id=found.department_id,
        department=found.department,
        branch=BranchRef(id=found.branch_id, name=found.branch),
        status=found.status,
        last_day=found.last_day,
        access_ended=found.access_ended,
        has_sign_in=found.has_sign_in,
        is_self=found.is_self,
    )


def _answer(action: Callable[[], service.Employee]) -> Employee:
    try:
        return _employee(action())
    except LookupError:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such employee.") from None
    except service.EmployeeConflictError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc


@router.get("", response_model=EmployeesPage)
def list_employees(
    q: str | None = Query(default=None, max_length=120, description="Part of a name or email."),
    status_: Literal["current", "leaving", "left"] | None = Query(default=None, alias="status"),
    branch_id: int | None = None,
    department: str | None = Query(default=None, max_length=120),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=1_000_000),
    actor: UserContext = Depends(manage_employees),
):
    found, total = service.list_employees(
        actor,
        query=q,
        status=status_,
        branch_id=branch_id,
        department=department,
        limit=limit,
        offset=offset,
    )
    return EmployeesPage(employees=[_employee(e) for e in found], total=total)


@router.get("/options", response_model=EmployeeOptions)
def employee_options(actor: UserContext = Depends(manage_employees)):
    """Branches and departments for the form, and today's date."""

    branches, departments = service.options(actor)
    with SessionLocal() as db:
        day = today(db)
    return EmployeeOptions(
        branches=[BranchRef(id=i, name=n) for i, n in branches],
        departments=[
            DepartmentRef(id=d.id, name=d.name, branch=BranchRef(id=d.branch_id, name=d.branch))
            for d in departments
        ],
        today=day,
    )


@router.get("/{employee_id}", response_model=Employee)
def get_employee(employee_id: int, actor: UserContext = Depends(manage_employees)):
    return _answer(lambda: service.get_employee(employee_id, actor))


@router.post("", response_model=Employee, status_code=status.HTTP_201_CREATED)
def add_employee(
    body: AddEmployeeRequest, request: Request, actor: UserContext = Depends(manage_employees)
):
    """Add a new hire. They get no access until an administrator invites them."""

    return _answer(
        lambda: service.add_employee(
            actor,
            first_name=body.first_name,
            last_name=body.last_name,
            email=body.email,
            department_id=body.department_id,
            hire_date=body.hire_date,
            salary=body.monthly_salary,
            ip_address=client_ip(request),
        )
    )


@router.patch("/{employee_id}", response_model=Employee)
def edit_employee(
    employee_id: int,
    body: EditEmployeeRequest,
    request: Request,
    actor: UserContext = Depends(manage_employees),
):
    changes = body.model_dump(exclude_unset=True)
    if "monthly_salary" in changes:
        changes["salary"] = changes.pop("monthly_salary")
    return _answer(lambda: service.edit_employee(employee_id, actor, changes, client_ip(request)))


@router.post("/{employee_id}/departure", response_model=Employee)
def record_departure(
    employee_id: int,
    body: DepartureRequest,
    request: Request,
    actor: UserContext = Depends(manage_employees),
):
    """Record or correct a last working day. NEXORA access ends after it, or now."""

    return _answer(
        lambda: service.record_departure(
            employee_id,
            actor,
            last_day=body.last_day,
            end_access_now=body.end_access_now,
            ip_address=client_ip(request),
        )
    )


@router.delete("/{employee_id}/departure", response_model=Employee)
def bring_back(employee_id: int, request: Request, actor: UserContext = Depends(manage_employees)):
    """Undo a departure. Access that ended stays off until an administrator enables it."""

    return _answer(lambda: service.bring_back(employee_id, actor, client_ip(request)))
