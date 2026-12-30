"""What Dottie keeps watch for: records that need someone's attention,
for the areas a person's role can read, in their branches.

Fixed rules, no model. Nothing is stored and nothing runs in the
background: the app asks while someone has it open, so every check is
made under that person's own permissions at that moment.

Each rule looks only at what changed lately (a bill due this week, not
every bill ever left unpaid), so an alert is news. "Today" is the last
day with records when they stop more than a week ago (the sample data).
"""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import text

from app.auth.branch_access import BranchScope, coverage
from app.auth.context import UserContext
from app.auth.rbac import domain_permission
from app.database.connection import engine
from app.services import insights_service

# Days without a sale (a long weekend) before the records count as old.
QUIET_DAYS = 7
WINDOW_DAYS = 7
PACE_DAYS = 30
SHOWN = 5

Rows = list[dict[str, Any]]


def _rows(sql: str, params: dict[str, Any]) -> Rows:
    with engine.connect() as connection:
        return [dict(row) for row in connection.execute(text(sql), params).mappings()]


def _low_stock(today: date, scope: BranchScope, units: int) -> Rows:
    """Products with fewer than `units` left in a warehouse, and how long
    that lasts at the last 30 days' sales (None when none were sold)."""

    where, params = scope.sql_filter("w.branch_id")
    rows = _rows(
        f"""
        WITH sold AS (
            SELECT product_id, warehouse_id,
                   SUM(CASE transaction_type WHEN 'sale_return' THEN -quantity
                       ELSE quantity END) AS units
            FROM inventory_transactions
            WHERE transaction_type IN ('sale_dispatch', 'sale_return')
              AND transaction_date >= :pace_from AND transaction_date < :tomorrow
            GROUP BY product_id, warehouse_id
        )
        SELECT s.id, p.name, b.name AS branch, s.quantity,
               s.quantity * :pace_days / NULLIF(GREATEST(sold.units, 0), 0) AS days_left
        FROM inventory_stocks AS s
        JOIN products AS p ON p.id = s.product_id
        JOIN warehouses AS w ON w.id = s.warehouse_id
        JOIN branches AS b ON b.id = w.branch_id
        LEFT JOIN sold
            ON sold.product_id = s.product_id AND sold.warehouse_id = s.warehouse_id
        WHERE s.quantity < :units AND {where}
        ORDER BY s.quantity, s.id
        """,
        {
            **params,
            "units": units,
            "pace_days": PACE_DAYS,
            "pace_from": today - timedelta(days=PACE_DAYS - 1),
            "tomorrow": today + timedelta(days=1),
        },
    )
    for row in rows:
        row["quantity"] = float(row["quantity"])
        row["days_left"] = None if row["days_left"] is None else int(row["days_left"])
    return rows


def _unpaid(rows: Rows) -> Rows:
    for row in rows:
        row["amount"] = float(row["amount"])
    return rows


def _invoices_overdue(today: date, scope: BranchScope) -> Rows:
    """Customers' invoices that passed their due date in the last week
    with something still to pay."""

    where, params = scope.sql_filter("so.branch_id")
    return _unpaid(
        _rows(
            f"""
            SELECT i.id, b.name AS branch, i.due_date AS day,
                   i.total_amount - COALESCE(paid.amount, 0) AS amount
            FROM invoices AS i
            JOIN sales_orders AS so ON so.id = i.sales_order_id
            JOIN branches AS b ON b.id = so.branch_id
            LEFT JOIN (
                SELECT invoice_id, SUM(amount) AS amount FROM payments GROUP BY invoice_id
            ) AS paid ON paid.invoice_id = i.id
            WHERE i.due_date >= :start AND i.due_date < :today
              AND i.status <> 'cancelled'
              AND i.total_amount - COALESCE(paid.amount, 0) > 0
              AND {where}
            ORDER BY amount DESC, i.id
            """,
            {**params, "start": today - timedelta(days=WINDOW_DAYS), "today": today},
        )
    )


def _bills_due(today: date, scope: BranchScope) -> Rows:
    """The company's own bills due from today to a week from now, with
    something still to pay."""

    where, params = scope.sql_filter("po.branch_id")
    return _unpaid(
        _rows(
            f"""
            SELECT bl.id, b.name AS branch, bl.due_date AS day,
                   bl.total_amount - COALESCE(paid.amount, 0) AS amount
            FROM bills AS bl
            JOIN purchase_orders AS po ON po.id = bl.purchase_order_id
            JOIN branches AS b ON b.id = po.branch_id
            LEFT JOIN (
                SELECT bill_id, SUM(amount) AS amount FROM bill_payments GROUP BY bill_id
            ) AS paid ON paid.bill_id = bl.id
            WHERE bl.due_date >= :today AND bl.due_date <= :until
              AND bl.total_amount - COALESCE(paid.amount, 0) > 0
              AND {where}
            ORDER BY bl.due_date, bl.id
            """,
            {**params, "today": today, "until": today + timedelta(days=WINDOW_DAYS)},
        )
    )


def _orders_waiting(today: date, scope: BranchScope) -> Rows:
    """Sales orders placed one to two weeks ago and still pending."""

    where, params = scope.sql_filter("so.branch_id")
    return _unpaid(
        _rows(
            f"""
            SELECT so.id, b.name AS branch, so.order_date AS day, so.total_amount AS amount
            FROM sales_orders AS so
            JOIN branches AS b ON b.id = so.branch_id
            WHERE so.status = 'pending'
              AND so.order_date >= :start AND so.order_date < :end AND {where}
            ORDER BY so.order_date, so.id
            """,
            {
                **params,
                "start": today - timedelta(days=2 * WINDOW_DAYS),
                "end": today - timedelta(days=WINDOW_DAYS),
            },
        )
    )


def _production_late(today: date, scope: BranchScope) -> Rows:
    """Production orders past their end date and not finished."""

    where, params = scope.sql_filter("w.branch_id")
    rows = _rows(
        f"""
        SELECT o.id, p.name, b.name AS branch, o.end_date AS day, o.quantity
        FROM production_orders AS o
        JOIN products AS p ON p.id = o.product_id
        JOIN warehouses AS w ON w.id = o.warehouse_id
        JOIN branches AS b ON b.id = w.branch_id
        WHERE o.end_date < :today AND o.status NOT IN ('completed', 'cancelled') AND {where}
        ORDER BY o.end_date, o.id
        """,
        {**params, "today": today},
    )
    for row in rows:
        row["quantity"] = float(row["quantity"])
    return rows


# In the order they are shown: what stops work first.
RULE_AREAS: dict[str, str] = {
    "low_stock": "inventory",
    "production_late": "operations",
    "orders_waiting": "sales",
    "invoices_overdue": "finance",
    "bills_due": "finance",
}


def rules_for(user: UserContext) -> list[str]:
    return [rule for rule, area in RULE_AREAS.items() if user.has(domain_permission(area))]


def _today(last: str | None, now: date) -> date:
    if last is None:
        return now
    last_day = date.fromisoformat(last)
    return now if now - last_day <= timedelta(days=QUIET_DAYS) else last_day


def alerts(
    user: UserContext, *, scope: BranchScope, low_stock_units: int, today: date | None = None
) -> dict[str, Any]:
    now = today or datetime.now(UTC).date()
    day = _today(insights_service.data_span()["last"], now)
    checks: dict[str, Callable[[], Rows]] = {
        "low_stock": lambda: _low_stock(day, scope, low_stock_units),
        "invoices_overdue": lambda: _invoices_overdue(day, scope),
        "bills_due": lambda: _bills_due(day, scope),
        "orders_waiting": lambda: _orders_waiting(day, scope),
        "production_late": lambda: _production_late(day, scope),
    }
    rules = rules_for(user)
    found = []
    for rule in rules:
        rows = checks[rule]()
        if not rows:
            continue
        found.append(
            {
                "rule": rule,
                "area": RULE_AREAS[rule],
                "count": len(rows),
                "amount": sum(row["amount"] for row in rows) if "amount" in rows[0] else None,
                # Every record, so the app can tell a new one from those
                # the person has already seen.
                "ids": [row["id"] for row in rows],
                "records": rows[:SHOWN],
            }
        )
    with engine.connect() as connection:
        covered = coverage(connection, scope)
    return {
        "as_of": day,
        "up_to_date": day == now,
        "branches_covered": covered,
        "low_stock_units": low_stock_units,
        "rules": rules,
        "alerts": found,
    }
