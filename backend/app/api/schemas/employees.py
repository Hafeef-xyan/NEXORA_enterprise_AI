from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.api.schemas.auth import BranchRef

EmployeeStatus = Literal["current", "leaving", "left"]


class Employee(BaseModel):
    """An employee record, as HR sees it."""

    id: int
    first_name: str
    last_name: str
    email: str
    username: str
    hire_date: date
    monthly_salary: float
    department_id: int
    department: str
    branch: BranchRef
    # current; leaving: a last day is set and not over; left.
    status: EmployeeStatus
    last_day: date | None
    # Can no longer use NEXORA. May come before last_day.
    access_ended: bool
    # With a sign-in, only an administrator can change the email.
    has_sign_in: bool
    # The caller's own record, which someone else has to change.
    is_self: bool


class EmployeesPage(BaseModel):
    employees: list[Employee]
    total: int


class DepartmentRef(BaseModel):
    id: int
    name: str
    branch: BranchRef


class EmployeeOptions(BaseModel):
    """Where the caller may put people, and the company's current day."""

    branches: list[BranchRef]
    departments: list[DepartmentRef]
    today: date


class AddEmployeeRequest(BaseModel):
    first_name: str = Field(max_length=200)
    last_name: str = Field(max_length=200)
    email: str = Field(max_length=254)
    department_id: int
    hire_date: date
    monthly_salary: Decimal = Field(gt=0, max_digits=14, decimal_places=2)


class EditEmployeeRequest(BaseModel):
    """Only the fields to change."""

    first_name: str | None = Field(default=None, max_length=200)
    last_name: str | None = Field(default=None, max_length=200)
    email: str | None = Field(default=None, max_length=254)
    department_id: int | None = None
    hire_date: date | None = None
    monthly_salary: Decimal | None = Field(default=None, gt=0, max_digits=14, decimal_places=2)

    @field_validator("*")
    @classmethod
    def _not_null(cls, value):
        # Runs only for fields that were sent: leave one out to keep it.
        if value is None:
            raise ValueError("Leave the field out to keep it as it is.")
        return value


class DepartureRequest(BaseModel):
    last_day: date
    # Don't wait for the last day to be over.
    end_access_now: bool = False
