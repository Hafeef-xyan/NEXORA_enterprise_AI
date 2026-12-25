"""The daily briefing: a few figures for the areas a person's role can
read, in their branches, for the month so far.

No model writes it. Like the dashboards (insights_service), every figure
comes from the functions behind the agents' tools, so a briefing and an
answer about the same days agree. The app words the figures itself.

"Today" is the last day with records: yesterday on live data, and the
end of the sample data otherwise. The month up to that day is compared
with the same days of the month before.
"""

from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.auth.branch_access import BranchScope, coverage
from app.auth.context import UserContext
from app.auth.rbac import domain_permission
from app.database.connection import engine
from app.services import (
    finance_service,
    hr_service,
    insights_service,
    inventory_service,
    operations_service,
    sales_service,
)

AREAS = ("sales", "finance", "operations", "inventory", "hr")
# Whose own area isn't the first one they can read.
LEAD_AREA = {"fin": "finance"}

Period = tuple[date, date]


def _month_end(day: date) -> date:
    return (day.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)


def periods(as_of: date) -> tuple[Period, Period]:
    """The month up to `as_of`, and the same days of the month before
    (all of it, when `as_of` ends its month)."""

    start = as_of.replace(day=1)
    last_month_end = start - timedelta(days=1)
    day = min(as_of.day, last_month_end.day)
    end = last_month_end if as_of == _month_end(as_of) else last_month_end.replace(day=day)
    return (start, as_of), (last_month_end.replace(day=1), end)


def _figure(
    area: str, key: str, unit: str, value: float, previous: float | None = None
) -> dict[str, Any]:
    return {"area": area, "key": key, "unit": unit, "value": value, "previous": previous}


def _sales(now: Period, before: Period, scope: BranchScope) -> list[dict[str, Any]]:
    this, last = (sales_service.get_sales_summary(*p, scope=scope) for p in (now, before))
    figures = [
        _figure("sales", "revenue", "inr", this["total_revenue"], last["total_revenue"]),
        _figure("sales", "orders", "count", this["order_count"], last["order_count"]),
    ]
    branches = sales_service.compare_branch_sales(*now, scope=scope)["branches"]
    if len(branches) > 1:
        best = max(branches, key=lambda branch: branch["revenue"])
        figures.append(
            {**_figure("sales", "top_branch", "inr", best["revenue"]), "name": best["branch_name"]}
        )
    products = sales_service.get_top_selling_products(*now, limit=1, scope=scope)["products"]
    if products:
        figures.append(
            {
                **_figure("sales", "top_product", "count", products[0]["units_sold"]),
                "name": products[0]["product_name"],
            }
        )
    return figures


def _finance(now: Period, before: Period, scope: BranchScope) -> list[dict[str, Any]]:
    this, last = (finance_service.get_invoice_summary(*p, scope=scope) for p in (now, before))
    return [
        _figure("finance", "invoiced", "inr", this["total_invoiced"], last["total_invoiced"]),
        # Newer invoices are always less paid, so no comparison.
        _figure("finance", "unpaid", "inr", this["outstanding_amount"]),
    ]


def _operations(now: Period, before: Period, scope: BranchScope) -> list[dict[str, Any]]:
    this, last = (
        operations_service.get_procurement_summary(*p, scope=scope) for p in (now, before)
    )
    made, made_before = (
        operations_service.get_production_summary(*p, scope=scope) for p in (now, before)
    )
    return [
        _figure(
            "operations",
            "purchases",
            "inr",
            this["total_procurement_value"],
            last["total_procurement_value"],
        ),
        _figure(
            "operations",
            "production",
            "count",
            made["production_order_count"],
            made_before["production_order_count"],
        ),
    ]


def _inventory(scope: BranchScope) -> list[dict[str, Any]]:
    # Stock is kept as it is now, not per day.
    stock = inventory_service.get_inventory_summary(scope=scope)
    return [
        _figure("inventory", "stock_units", "count", stock["total_stock_quantity"]),
        _figure("inventory", "stock_value", "inr", stock["estimated_inventory_cost"]),
    ]


def _hr(now: Period, before: Period, scope: BranchScope) -> list[dict[str, Any]]:
    """Headcount and lateness overall. No pay: a briefing is opened, and
    may be read aloud, with others around."""

    people = hr_service.get_headcount_summary(scope=scope)
    figures = [_figure("hr", "employees", "count", people["employee_count"])]
    this, last = (hr_service.get_attendance_summary(*p, scope=scope) for p in (now, before))
    # A rate of nothing recorded isn't 0%.
    if this["days_recorded"]:
        rate = last["late_arrival_rate_percent"] if last["days_recorded"] else None
        figures.append(_figure("hr", "late", "percent", this["late_arrival_rate_percent"], rate))
    return figures


def briefing(user: UserContext, *, scope: BranchScope, today: date | None = None) -> dict[str, Any]:
    yesterday = (today or datetime.now(UTC).date()) - timedelta(days=1)
    last = insights_service.data_span()["last"]
    as_of = min(yesterday, date.fromisoformat(last)) if last else yesterday
    now, before = periods(as_of)

    readers = {
        "sales": lambda: _sales(now, before, scope),
        "finance": lambda: _finance(now, before, scope),
        "operations": lambda: _operations(now, before, scope),
        "inventory": lambda: _inventory(scope),
        "hr": lambda: _hr(now, before, scope),
    }
    areas = [area for area in AREAS if user.has(domain_permission(area))]
    lead = LEAD_AREA.get(user.role.strip().lower())
    areas.sort(key=lambda area: area != lead)

    with engine.connect() as connection:
        covered = coverage(connection, scope)
    return {
        "as_of": as_of.isoformat(),
        "up_to_date": as_of == yesterday,
        "start_date": now[0].isoformat(),
        "previous_start": before[0].isoformat(),
        "previous_end": before[1].isoformat(),
        "branches_covered": covered,
        "areas": areas,
        "figures": [figure for area in areas for figure in readers[area]()],
    }
