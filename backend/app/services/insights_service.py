"""Business dashboards: one period's figures for each area a user can read.

Every number comes from the same service functions the agents' MCP
tools use, so a dashboard and a chat answer about the same period agree:
same status rules, same branch scope in the SQL. This module adds no
query of its own over business data except the sample data's date span.
"""

from datetime import date, timedelta
from typing import Any

from sqlalchemy import text

from app.auth.branch_access import BranchScope, coverage
from app.auth.context import UserContext
from app.auth.rbac import domain_permission
from app.database.connection import engine
from app.services import (
    finance_service,
    hr_service,
    inventory_service,
    operations_service,
    sales_service,
)

# Monthly series are one query per month: keep a period to two years.
MAX_MONTHS = 24
TOP_N = 5


def _months(start: date, end: date) -> list[tuple[str, date, date]]:
    """("2017-01", first day, last day) for each month the range touches,
    clipped to the range."""

    out = []
    cursor = start.replace(day=1)
    while cursor <= end:
        following = (cursor.replace(day=28) + timedelta(days=4)).replace(day=1)
        out.append(
            (cursor.strftime("%Y-%m"), max(cursor, start), min(following - timedelta(days=1), end))
        )
        cursor = following
    return out


def validate_period(start: date, end: date) -> None:
    if start > end:
        raise ValueError("start_date cannot be after end_date")
    if len(_months(start, end)) > MAX_MONTHS:
        raise ValueError(f"Choose a period of at most {MAX_MONTHS} months")


def data_span() -> dict[str, str | None]:
    """First and last day with sales orders: where the sample data lives.

    Cancelled sales and refunds don't count: neither is business done that day.
    """

    with engine.connect() as connection:
        first, last = connection.execute(
            text(
                "SELECT MIN(order_date), MAX(order_date) FROM sales_orders"
                " WHERE status NOT IN ('cancelled', 'returned')"
            )
        ).one()
    return {
        "first": first.date().isoformat()
        if hasattr(first, "date")
        else (first.isoformat() if first else None),
        "last": last.date().isoformat()
        if hasattr(last, "date")
        else (last.isoformat() if last else None),
    }


def _sales(start: date, end: date, scope: BranchScope) -> dict[str, Any]:
    summary = sales_service.get_sales_summary(start, end, scope=scope)
    branches = sales_service.compare_branch_sales(start, end, scope=scope)["branches"]
    top = sales_service.get_top_selling_products(start, end, limit=TOP_N, scope=scope)["products"]
    by_month = []
    for label, first, last in _months(start, end):
        month = sales_service.get_sales_summary(first, last, scope=scope)
        by_month.append(
            {"month": label, "revenue": month["total_revenue"], "order_count": month["order_count"]}
        )
    return {
        "total_revenue": summary["total_revenue"],
        "order_count": summary["order_count"],
        "average_order_value": round(float(summary["average_order_value"] or 0), 2),
        "included_statuses": list(summary["included_statuses"]),
        "by_branch": [
            {
                "branch_name": b["branch_name"],
                "revenue": b["revenue"],
                "order_count": b["order_count"],
            }
            for b in sorted(branches, key=lambda b: -b["revenue"])
        ],
        "by_month": by_month,
        "top_products": [
            {
                "product_name": p["product_name"],
                "units_sold": p["units_sold"],
                "gross_sales": p["gross_sales_before_discount"],
            }
            for p in top
        ],
    }


def _finance(start: date, end: date, scope: BranchScope) -> dict[str, Any]:
    invoices = finance_service.get_invoice_summary(start, end, scope=scope)
    bills = finance_service.get_bill_summary(start, end, scope=scope)
    payments = finance_service.get_payment_summary(start, end, scope=scope)
    return {
        "total_invoiced": invoices["total_invoiced"],
        "total_received": invoices["total_received"],
        "receivables_outstanding": invoices["outstanding_amount"],
        "invoice_count": invoices["invoice_count"],
        "total_billed": bills["total_billed"],
        "total_paid": bills["total_paid"],
        "payables_outstanding": bills["outstanding_amount"],
        "bill_count": bills["bill_count"],
        "incoming_payments": payments["incoming_payments"],
        "outgoing_payments": payments["outgoing_payments"],
    }


def _operations(start: date, end: date, scope: BranchScope) -> dict[str, Any]:
    procurement = operations_service.get_procurement_summary(start, end, scope=scope)
    production = operations_service.get_production_summary(start, end, scope=scope)
    vendors = operations_service.get_vendor_procurement_summary(start, end, scope=scope)
    return {
        "purchase_order_count": procurement["purchase_order_count"],
        "total_procurement_value": procurement["total_procurement_value"],
        "production_order_count": production["production_order_count"],
        "total_planned_quantity": production["total_planned_quantity"],
        "production_rule": "production orders that start in the period",
        "top_vendors": [
            {
                "vendor_name": v["vendor_name"],
                "purchase_order_count": v["purchase_order_count"],
                "total_procurement_value": v["total_procurement_value"],
            }
            for v in sorted(vendors, key=lambda v: -v["total_procurement_value"])[:TOP_N]
        ],
    }


def _inventory(scope: BranchScope) -> dict[str, Any]:
    stock = inventory_service.get_inventory_summary(scope=scope)
    return {
        "as_of": "current",
        "product_count": stock["product_count"],
        "warehouse_count": stock["warehouse_count"],
        "total_stock_quantity": stock["total_stock_quantity"],
        "estimated_inventory_cost": stock["estimated_inventory_cost"],
    }


def _hr(start: date, end: date, scope: BranchScope) -> dict[str, Any]:
    headcount = hr_service.get_headcount_summary(scope=scope)
    payroll = hr_service.get_payroll_summary(start, end, scope=scope)
    attendance = hr_service.get_attendance_summary(start, end, scope=scope)
    by_month = []
    for label, first, last in _months(start, end):
        month = hr_service.get_payroll_summary(first, last, scope=scope)
        by_month.append({"month": label, "gross_salary": month["total_gross_salary"]})
    return {
        "employee_count": headcount["employee_count"],
        "total_monthly_salary": headcount["total_monthly_salary"],
        "payroll_gross": payroll["total_gross_salary"],
        "payroll_net": payroll["total_net_salary"],
        "payroll_rule": payroll["period_rule"],
        "late_arrival_rate_percent": attendance["late_arrival_rate_percent"],
        "late_rule": attendance["late_rule"],
        "by_month": by_month,
    }


def overview(user: UserContext, start: date, end: date, *, scope: BranchScope) -> dict[str, Any]:
    """Every section the user's role can read, in their branch scope.
    A section they can't read is None, never an empty set of figures."""

    validate_period(start, end)
    can = lambda domain: user.has(domain_permission(domain))  # noqa: E731
    with engine.connect() as connection:
        covered = coverage(connection, scope)
    return {
        "start_date": start.isoformat(),
        "end_date": end.isoformat(),
        "branches_covered": covered,
        "data_span": data_span(),
        "sales": _sales(start, end, scope) if can("sales") else None,
        "finance": _finance(start, end, scope) if can("finance") else None,
        "operations": _operations(start, end, scope) if can("operations") else None,
        "inventory": _inventory(scope) if can("inventory") else None,
        "hr": _hr(start, end, scope) if can("hr") else None,
    }
