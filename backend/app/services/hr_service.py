"""HR data: headcount, payroll, attendance and hiring.

Every function takes the caller's branch scope (keyword-only, no
default) and limits its SQL to it (app/auth/branch_access.py). An
employee belongs to the branch of their ERP department:
employees.user_id -> users.department_id -> departments.branch_id.

Salaries and payroll are the most sensitive data NEXORA reads. Only
hr:read opens these tools (app/auth/rbac.py), and the person-level
lookup returns no contact details.
"""

from datetime import date
from typing import Any

from sqlalchemy import text

from app.auth.branch_access import (
    BranchScope,
    coverage,
    ensure_branch_allowed,
)
from app.auth.departures import STILL_HERE_SQL, tz_param
from app.database.connection import engine

# Arrivals after this time count as late in the attendance summary.
# The ERP records no shift times, so the rule is NEXORA's and every
# result states it.
LATE_AFTER = "09:30"

_EMPLOYEE_JOIN = """
    FROM employees AS e
    JOIN users AS u ON u.id = e.user_id
    JOIN departments AS d ON d.id = u.department_id
    JOIN branches AS b ON b.id = d.branch_id
"""


def _validate_range(start_date: date, end_date: date) -> None:
    if start_date > end_date:
        raise ValueError("start_date cannot be after end_date")


def _branch_filter(
    connection: Any, scope: BranchScope, branch_name: str | None
) -> tuple[str, dict[str, Any], str | None]:
    """The WHERE clause for the scope, narrowed to one named branch.

    Returns (sql, params, the branch's real name or None).
    """

    scope_sql, params = scope.sql_filter("d.branch_id")
    if branch_name is None:
        return scope_sql, params, None

    name = branch_name.strip().casefold()
    if not name:
        raise ValueError("branch_name cannot be empty")
    rows = connection.execute(text("SELECT id, name FROM branches")).mappings().all()
    exact = [row for row in rows if row["name"].casefold() == name]
    matches = exact or [row for row in rows if name in row["name"].casefold()]
    if not matches:
        available = ", ".join(row["name"] for row in rows)
        raise ValueError(f"No branch matched '{branch_name}'. Available branches: {available}")
    if len(matches) > 1:
        names = ", ".join(row["name"] for row in matches)
        raise ValueError(f"'{branch_name}' matches several branches: {names}. Use the full name.")

    branch = matches[0]
    ensure_branch_allowed(connection, scope, int(branch["id"]), branch["name"])
    params["branch_id"] = int(branch["id"])
    return f"{scope_sql} AND d.branch_id = :branch_id", params, branch["name"]


def _money(value: Any) -> float:
    return round(float(value or 0), 2)


def get_headcount_summary(
    branch_name: str | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:
    """Current employees by branch and department, with average salary and
    tenure. People who left, or have not started yet, are not counted."""

    with engine.connect() as connection:
        where, params, branch = _branch_filter(connection, scope, branch_name)
        where += f" AND {STILL_HERE_SQL} AND e.hire_date <= (now() AT TIME ZONE :business_tz)::date"
        params.update(tz_param())
        rows = (
            connection.execute(
                text(f"""
                SELECT b.name AS branch_name, d.name AS department_name,
                       COUNT(*) AS employees,
                       AVG(e.salary) AS average_salary,
                       MIN(e.hire_date) AS earliest_hire,
                       MAX(e.hire_date) AS latest_hire
                {_EMPLOYEE_JOIN}
                WHERE {where}
                GROUP BY b.name, d.name
                ORDER BY b.name, d.name
            """),
                params,
            )
            .mappings()
            .all()
        )
        totals = (
            connection.execute(
                text(
                    f"SELECT COUNT(*) AS n, AVG(e.salary) AS avg, SUM(e.salary) AS total "
                    f"{_EMPLOYEE_JOIN} WHERE {where}"
                ),
                params,
            )
            .mappings()
            .one()
        )
        covered = coverage(connection, scope) if branch is None else [branch]

    by_branch: dict[str, int] = {}
    for row in rows:
        by_branch[row["branch_name"]] = by_branch.get(row["branch_name"], 0) + int(row["employees"])

    return {
        "employee_count": int(totals["n"]),
        "average_monthly_salary": _money(totals["avg"]),
        "total_monthly_salary": _money(totals["total"]),
        "branches_covered": covered,
        "by_branch": [{"branch_name": name, "employees": n} for name, n in by_branch.items()],
        "by_department": [
            {
                "branch_name": row["branch_name"],
                "department_name": row["department_name"],
                "employees": int(row["employees"]),
                "average_monthly_salary": _money(row["average_salary"]),
            }
            for row in rows
        ],
    }


def get_payroll_summary(
    start_date: date,
    end_date: date,
    branch_name: str | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:
    """Payroll whose pay period ends in the range: gross, net, deductions."""

    _validate_range(start_date, end_date)
    with engine.connect() as connection:
        where, params, branch = _branch_filter(connection, scope, branch_name)
        params.update({"start": start_date, "end": end_date})
        rows = (
            connection.execute(
                text(f"""
                SELECT b.name AS branch_name,
                       COUNT(p.id) AS payslips,
                       COUNT(DISTINCT p.employee_id) AS employees_paid,
                       SUM(p.gross_salary) AS gross,
                       SUM(p.net_salary) AS net
                FROM payrolls AS p
                JOIN employees AS e ON e.id = p.employee_id
                JOIN users AS u ON u.id = e.user_id
                JOIN departments AS d ON d.id = u.department_id
                JOIN branches AS b ON b.id = d.branch_id
                WHERE {where} AND p.period_end BETWEEN :start AND :end
                GROUP BY b.name
                ORDER BY b.name
            """),
                params,
            )
            .mappings()
            .all()
        )
        covered = coverage(connection, scope) if branch is None else [branch]

    gross = sum(float(row["gross"] or 0) for row in rows)
    net = sum(float(row["net"] or 0) for row in rows)
    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "period_rule": "payslips whose pay period ends in the range",
        "branches_covered": covered,
        "payslip_count": sum(int(row["payslips"]) for row in rows),
        "employees_paid": sum(int(row["employees_paid"]) for row in rows),
        "total_gross_salary": _money(gross),
        "total_net_salary": _money(net),
        "total_deductions": _money(gross - net),
        "by_branch": [
            {
                "branch_name": row["branch_name"],
                "payslips": int(row["payslips"]),
                "employees_paid": int(row["employees_paid"]),
                "gross_salary": _money(row["gross"]),
                "net_salary": _money(row["net"]),
                "deductions": _money(float(row["gross"] or 0) - float(row["net"] or 0)),
            }
            for row in rows
        ],
    }


def get_attendance_summary(
    start_date: date,
    end_date: date,
    branch_name: str | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:
    """Attendance in the range: days recorded, hours worked, late arrivals."""

    _validate_range(start_date, end_date)
    with engine.connect() as connection:
        where, params, branch = _branch_filter(connection, scope, branch_name)
        params.update({"start": start_date, "end": end_date, "late": LATE_AFTER})
        rows = (
            connection.execute(
                text(f"""
                SELECT b.name AS branch_name,
                       COUNT(a.id) AS days_recorded,
                       COUNT(DISTINCT a.employee_id) AS employees,
                       AVG(EXTRACT(EPOCH FROM (a.check_out - a.check_in)) / 3600) AS avg_hours,
                       SUM(CASE WHEN CAST(a.check_in AS time) > CAST(:late AS time)
                                THEN 1 ELSE 0 END) AS late_arrivals
                FROM attendance AS a
                JOIN employees AS e ON e.id = a.employee_id
                JOIN users AS u ON u.id = e.user_id
                JOIN departments AS d ON d.id = u.department_id
                JOIN branches AS b ON b.id = d.branch_id
                WHERE {where} AND a.work_date BETWEEN :start AND :end
                GROUP BY b.name
                ORDER BY b.name
            """),
                params,
            )
            .mappings()
            .all()
        )
        covered = coverage(connection, scope) if branch is None else [branch]

    days = sum(int(row["days_recorded"]) for row in rows)
    late = sum(int(row["late_arrivals"]) for row in rows)
    hours = sum(float(row["avg_hours"] or 0) * int(row["days_recorded"]) for row in rows)
    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "late_rule": f"check-in after {LATE_AFTER}",
        "branches_covered": covered,
        "days_recorded": days,
        "employees": sum(int(row["employees"]) for row in rows),
        "average_hours_per_day": round(hours / days, 2) if days else 0.0,
        "late_arrivals": late,
        "late_arrival_rate_percent": round(100 * late / days, 1) if days else 0.0,
        "by_branch": [
            {
                "branch_name": row["branch_name"],
                "days_recorded": int(row["days_recorded"]),
                "employees": int(row["employees"]),
                "average_hours_per_day": round(float(row["avg_hours"] or 0), 2),
                "late_arrivals": int(row["late_arrivals"]),
            }
            for row in rows
        ],
    }


def get_hiring_summary(
    start_date: date,
    end_date: date,
    branch_name: str | None = None,
    *,
    scope: BranchScope,
) -> dict[str, Any]:
    """Employees hired in the range, by month and by department."""

    _validate_range(start_date, end_date)
    with engine.connect() as connection:
        where, params, branch = _branch_filter(connection, scope, branch_name)
        params.update({"start": start_date, "end": end_date})
        rows = (
            connection.execute(
                text(f"""
                SELECT TO_CHAR(e.hire_date, 'YYYY-MM') AS month,
                       b.name AS branch_name, d.name AS department_name,
                       COUNT(*) AS hires
                {_EMPLOYEE_JOIN}
                WHERE {where} AND e.hire_date BETWEEN :start AND :end
                GROUP BY 1, 2, 3
                ORDER BY 1, 2, 3
            """),
                params,
            )
            .mappings()
            .all()
        )
        covered = coverage(connection, scope) if branch is None else [branch]

    by_month: dict[str, int] = {}
    by_department: dict[str, int] = {}
    for row in rows:
        by_month[row["month"]] = by_month.get(row["month"], 0) + int(row["hires"])
        by_department[row["department_name"]] = by_department.get(row["department_name"], 0) + int(
            row["hires"]
        )
    return {
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "branches_covered": covered,
        "total_hires": sum(by_month.values()),
        "by_month": [{"month": m, "hires": n} for m, n in by_month.items()],
        "by_department": [
            {"department_name": k, "hires": n} for k, n in sorted(by_department.items())
        ],
    }


def get_employee_details(
    employee_name: str,
    *,
    scope: BranchScope,
) -> dict[str, Any]:
    """One employee's record: department, branch, hire date, salary,
    recent payslips and attendance. Several matches return a list to
    choose from; none in the scope reads as not found."""

    name = (employee_name or "").strip()
    if len(name) < 3:
        raise ValueError("Provide at least 3 characters of the employee's name")

    with engine.connect() as connection:
        where, params, _ = _branch_filter(connection, scope, None)
        params["name"] = f"%{name.replace('%', '').replace('_', '')}%"
        matches = (
            connection.execute(
                text(f"""
                SELECT e.id, e.first_name, e.last_name, e.hire_date, e.salary,
                       d.name AS department_name, b.name AS branch_name, dep.last_day
                {_EMPLOYEE_JOIN}
                LEFT JOIN app_employee_departures AS dep ON dep.user_id = u.id
                WHERE {where}
                  AND (e.first_name || ' ' || e.last_name) ILIKE :name
                ORDER BY e.last_name, e.first_name
                LIMIT 11
            """),
                params,
            )
            .mappings()
            .all()
        )

        if not matches:
            where_text = "" if scope.all_branches else " in the branches you can access"
            raise ValueError(f"No employee matched '{name}'{where_text}")
        if len(matches) > 1:
            return {
                "matched": len(matches) if len(matches) <= 10 else "more than 10",
                "message": "Several employees match. Ask which one is meant.",
                "candidates": [
                    {
                        "name": f"{row['first_name']} {row['last_name']}",
                        "department_name": row["department_name"],
                        "branch_name": row["branch_name"],
                    }
                    for row in matches[:10]
                ],
            }

        employee = matches[0]
        payslips = (
            connection.execute(
                text("""
                SELECT period_start, period_end, gross_salary, net_salary
                FROM payrolls WHERE employee_id = :id
                ORDER BY period_end DESC LIMIT 3
            """),
                {"id": employee["id"]},
            )
            .mappings()
            .all()
        )
        attendance = (
            connection.execute(
                text("""
                SELECT MAX(work_date) AS last_day, COUNT(*) AS days,
                       AVG(EXTRACT(EPOCH FROM (check_out - check_in)) / 3600) AS avg_hours
                FROM attendance
                WHERE employee_id = :id
                  AND work_date > (SELECT MAX(work_date) FROM attendance WHERE employee_id = :id)
                                  - INTERVAL '30 days'
            """),
                {"id": employee["id"]},
            )
            .mappings()
            .one()
        )

    return {
        "name": f"{employee['first_name']} {employee['last_name']}",
        "department_name": employee["department_name"],
        "branch_name": employee["branch_name"],
        "hire_date": employee["hire_date"].isoformat(),
        # Null while no departure is recorded.
        "last_working_day": employee["last_day"].isoformat() if employee["last_day"] else None,
        "monthly_salary": _money(employee["salary"]),
        "recent_payslips": [
            {
                "period_start": row["period_start"].isoformat(),
                "period_end": row["period_end"].isoformat(),
                "gross_salary": _money(row["gross_salary"]),
                "net_salary": _money(row["net_salary"]),
            }
            for row in payslips
        ],
        "attendance_last_30_days": {
            "up_to": attendance["last_day"].isoformat() if attendance["last_day"] else None,
            "days_recorded": int(attendance["days"]),
            "average_hours_per_day": round(float(attendance["avg_hours"] or 0), 2),
        },
    }
