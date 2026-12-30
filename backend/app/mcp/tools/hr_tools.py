from typing import Any

from app.mcp.scope import current_scope
from app.mcp.tools.common import (
    ToolRegistrar,
    handle_tool_validation,
    parse_date,
    validate_date_range,
)
from app.services import hr_service


def _branch(branch_name: str | None) -> str | None:
    if branch_name is not None and not branch_name.strip():
        raise ValueError("branch_name cannot be empty")
    return branch_name.strip() if branch_name else None


def register_hr_tools(mcp: ToolRegistrar) -> None:

    @mcp.tool()
    @handle_tool_validation
    def get_headcount_summary(branch_name: str | None = None) -> dict[str, Any]:
        """
        Get the current number of employees by branch and department,
        with average and total monthly salary. People who left are not counted.

        Optionally filter by branch name. Needs no date range.
        """

        return hr_service.get_headcount_summary(
            branch_name=_branch(branch_name), scope=current_scope()
        )

    @mcp.tool()
    @handle_tool_validation
    def get_payroll_summary(
        start_date: str,
        end_date: str,
        branch_name: str | None = None,
    ) -> dict[str, Any]:
        """
        Get payroll totals for payslips whose pay period ends between
        start_date and end_date (YYYY-MM-DD): gross salary, net salary,
        deductions and employees paid, overall and by branch.

        Optionally filter by branch name.
        """

        start, end = parse_date(start_date), parse_date(end_date)
        validate_date_range(start, end)
        return hr_service.get_payroll_summary(
            start, end, branch_name=_branch(branch_name), scope=current_scope()
        )

    @mcp.tool()
    @handle_tool_validation
    def get_attendance_summary(
        start_date: str,
        end_date: str,
        branch_name: str | None = None,
    ) -> dict[str, Any]:
        """
        Get attendance between start_date and end_date (YYYY-MM-DD):
        days recorded, employees, average hours worked per day and late
        arrivals (the result states the late rule), overall and by branch.

        Optionally filter by branch name.
        """

        start, end = parse_date(start_date), parse_date(end_date)
        validate_date_range(start, end)
        return hr_service.get_attendance_summary(
            start, end, branch_name=_branch(branch_name), scope=current_scope()
        )

    @mcp.tool()
    @handle_tool_validation
    def get_hiring_summary(
        start_date: str,
        end_date: str,
        branch_name: str | None = None,
    ) -> dict[str, Any]:
        """
        Get employees hired between start_date and end_date
        (YYYY-MM-DD), by month and by department.

        Optionally filter by branch name.
        """

        start, end = parse_date(start_date), parse_date(end_date)
        validate_date_range(start, end)
        return hr_service.get_hiring_summary(
            start, end, branch_name=_branch(branch_name), scope=current_scope()
        )

    @mcp.tool()
    @handle_tool_validation
    def get_employee_details(employee_name: str) -> dict[str, Any]:
        """
        Get one employee's record by name: department, branch, hire
        date, monthly salary, recent payslips and recent attendance.

        Names may be partial. If several employees match, the result
        lists them: ask the user which one they mean.
        """

        return hr_service.get_employee_details(employee_name, scope=current_scope())
