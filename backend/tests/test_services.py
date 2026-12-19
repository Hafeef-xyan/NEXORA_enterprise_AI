"""Business services against the seeded database.

These are the numbers the agents report, so each service is checked
two ways: against SQL written independently here, and against
invariants that must hold across services (branch revenues add up to
the total; every journal entry balances; stock per warehouse adds up
to the stock summary).
"""

from datetime import date
from functools import partial
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.auth.branch_access import BranchScope
from app.database.connection import engine
from app.services import finance_service as _finance
from app.services import inventory_service as _inventory
from app.services import operations_service as _operations
from app.services import sales_service as _sales


def _unscoped(module):
    """The service with every branch in scope: these tests check the
    numbers themselves (branch scoping: test_branch_access.py)."""

    return SimpleNamespace(
        **{
            name: partial(fn, scope=BranchScope.all())
            for name, fn in vars(module).items()
            if callable(fn)
            and not name.startswith("_")
            and getattr(fn, "__module__", None) == module.__name__
        }
    )


finance_service = _unscoped(_finance)
inventory_service = _unscoped(_inventory)
operations_service = _unscoped(_operations)
sales_service = _unscoped(_sales)


pytestmark = pytest.mark.db

JAN_START, JAN_END = date(2017, 1, 1), date(2017, 1, 31)
ALL_START, ALL_END = date(2016, 8, 1), date(2018, 8, 31)


def scalar_row(sql: str, **params):
    with engine.connect() as conn:
        return conn.execute(text(sql), params).mappings().one()


def approx(value):
    return pytest.approx(float(value), rel=1e-9, abs=0.01)


# --- Sales -------------------------------------------------------------------


def test_sales_summary_matches_sql():
    expected = scalar_row(
        """
        SELECT count(*) AS orders, coalesce(sum(total_amount), 0) AS revenue,
               count(*) FILTER (WHERE status = 'completed') AS completed
        FROM sales_orders
        WHERE status IN ('completed', 'shipped')
          AND order_date BETWEEN :start AND :end
        """,
        start=JAN_START,
        end=JAN_END,
    )
    summary = sales_service.get_sales_summary(JAN_START, JAN_END)

    assert summary["order_count"] == expected["orders"]
    assert summary["total_revenue"] == approx(expected["revenue"])
    assert summary["completed_orders"] == expected["completed"]
    assert summary["completed_orders"] + summary["shipped_orders"] == summary["order_count"]


def test_branch_revenues_add_up_to_total():
    summary = sales_service.get_sales_summary(JAN_START, JAN_END)
    branches = sales_service.compare_branch_sales(JAN_START, JAN_END)["branches"]

    assert sum(b["revenue"] for b in branches) == approx(summary["total_revenue"])
    assert sum(b["order_count"] for b in branches) == summary["order_count"]
    # Sorted best first.
    revenues = [b["revenue"] for b in branches]
    assert revenues == sorted(revenues, reverse=True)


def test_branch_revenue_by_name_matches_comparison():
    kochi = sales_service.get_branch_revenue(JAN_START, JAN_END, branch_name="Kochi")
    compared = {
        b["branch_id"]: b
        for b in sales_service.compare_branch_sales(JAN_START, JAN_END)["branches"]
    }

    assert kochi["branch_name"] == "Kochi Main Branch"
    assert kochi["revenue"] == approx(compared[kochi["branch_id"]]["revenue"])


def test_top_products_units_match_sql():
    top = sales_service.get_top_selling_products(JAN_START, JAN_END, limit=5)["products"]
    units = [product["units_sold"] for product in top]
    assert units == sorted(units, reverse=True)

    best = top[0]
    expected = scalar_row(
        """
        SELECT coalesce(sum(i.quantity), 0) AS units
        FROM sales_order_items i
        JOIN sales_orders o ON o.id = i.sales_order_id
        WHERE i.product_id = :product
          AND o.status IN ('completed', 'shipped')
          AND o.order_date BETWEEN :start AND :end
        """,
        product=best["product_id"],
        start=JAN_START,
        end=JAN_END,
    )
    assert best["units_sold"] == approx(expected["units"])


def test_order_details_include_items():
    order = sales_service.get_order_details(1)
    assert order["order_id"] == 1
    assert order["items"]


@pytest.mark.parametrize(
    "call",
    [
        lambda: sales_service.get_branch_revenue(JAN_END, JAN_START, branch_id=1),
        lambda: sales_service.get_branch_revenue(
            JAN_START, JAN_END, branch_id=1, branch_name="Kochi"
        ),
        lambda: sales_service.get_branch_revenue(JAN_START, JAN_END, branch_name="Atlantis"),
        lambda: sales_service.get_sales_summary(start_date=JAN_START),
    ],
)
def test_sales_input_validation(call):
    with pytest.raises(ValueError):
        call()


# --- Finance -----------------------------------------------------------------


def test_invoice_summary_matches_sql():
    expected = scalar_row(
        """
        SELECT count(*) AS invoices, coalesce(sum(total_amount), 0) AS total
        FROM invoices WHERE invoice_date BETWEEN :start AND :end
        """,
        start=JAN_START,
        end=JAN_END,
    )
    summary = finance_service.get_invoice_summary(JAN_START, JAN_END)

    assert summary["invoice_count"] == expected["invoices"]
    assert summary["total_invoiced"] == approx(expected["total"])
    assert summary["outstanding_amount"] == approx(
        summary["total_invoiced"] - summary["total_received"]
    )


def test_bill_summary_matches_sql():
    expected = scalar_row(
        """
        SELECT count(*) AS bills, coalesce(sum(total_amount), 0) AS total
        FROM bills WHERE bill_date BETWEEN :start AND :end
        """,
        start=JAN_START,
        end=JAN_END,
    )
    summary = finance_service.get_bill_summary(JAN_START, JAN_END)

    assert summary["bill_count"] == expected["bills"]
    assert summary["total_billed"] == approx(expected["total"])
    assert summary["outstanding_amount"] == approx(summary["total_billed"] - summary["total_paid"])


def test_payment_summary_is_consistent():
    summary = finance_service.get_payment_summary(JAN_START, JAN_END)
    assert summary["net_payment_movement"] == approx(
        summary["incoming_payments"] - summary["outgoing_payments"]
    )


def test_ledger_balances():
    """Double entry: total debits equal total credits."""

    accounts = finance_service.get_account_activity(ALL_START, ALL_END)
    debits = sum(account["total_debit"] for account in accounts)
    credits = sum(account["total_credit"] for account in accounts)
    assert debits == approx(credits)


@pytest.mark.parametrize("entry_id", [1, 2, 100, 5000])
def test_journal_entry_balances(entry_id):
    entry = finance_service.get_journal_entry_details(entry_id)
    debit = sum(item["debit"] for item in entry["items"])
    credit = sum(item["credit"] for item in entry["items"])
    assert debit == approx(credit)
    assert debit > 0


def test_finance_rejects_reversed_dates():
    with pytest.raises(ValueError):
        finance_service.get_invoice_summary(JAN_END, JAN_START)


# --- Inventory ---------------------------------------------------------------


def test_warehouse_stock_adds_up_to_summary():
    summary = inventory_service.get_inventory_summary()

    with engine.connect() as conn:
        warehouse_ids = [row[0] for row in conn.execute(text("SELECT id FROM warehouses"))]

    total = 0.0
    for warehouse_id in warehouse_ids:
        stock = inventory_service.get_warehouse_stock(warehouse_id=warehouse_id, limit=1000)
        total += sum(product["quantity"] for product in stock["products"])

    assert len(warehouse_ids) == summary["warehouse_count"]
    assert total == approx(summary["total_stock_quantity"])


def test_product_stock_adds_up_over_warehouses():
    product = inventory_service.get_product_stock(product_id=1)
    assert sum(w["quantity"] for w in product["warehouses"]) == approx(
        product["total_stock_quantity"]
    )


def test_movement_summary_matches_sql():
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                """
                SELECT transaction_type, count(*) AS n
                FROM inventory_transactions
                WHERE transaction_date >= :start AND transaction_date < :end_exclusive
                GROUP BY transaction_type
                """
            ),
            {"start": JAN_START, "end_exclusive": date(2017, 2, 1)},
        ).all()
    expected = {row.transaction_type: row.n for row in rows}

    summary = inventory_service.get_inventory_movement_summary(JAN_START, JAN_END)
    assert {row["transaction_type"]: row["transaction_count"] for row in summary} == expected


# --- Operations --------------------------------------------------------------


def test_procurement_summary_matches_sql():
    expected = scalar_row(
        """
        SELECT count(*) AS orders, coalesce(sum(total_amount), 0) AS total
        FROM purchase_orders WHERE order_date BETWEEN :start AND :end
        """,
        start=JAN_START,
        end=JAN_END,
    )
    summary = operations_service.get_procurement_summary(JAN_START, JAN_END)

    assert summary["purchase_order_count"] == expected["orders"]
    assert summary["total_procurement_value"] == approx(expected["total"])


def test_vendor_summary_adds_up_to_procurement():
    summary = operations_service.get_procurement_summary(JAN_START, JAN_END)
    vendors = operations_service.get_vendor_procurement_summary(JAN_START, JAN_END)

    assert sum(v["purchase_order_count"] for v in vendors) == summary["purchase_order_count"]
    assert sum(v["total_procurement_value"] for v in vendors) == approx(
        summary["total_procurement_value"]
    )


def test_production_summary_matches_sql():
    expected = scalar_row("SELECT count(*) AS orders, sum(quantity) AS qty FROM production_orders")
    summary = operations_service.get_production_summary(ALL_START, ALL_END)

    assert summary["production_order_count"] == expected["orders"]
    assert summary["total_planned_quantity"] == approx(expected["qty"])
    assert sum(s["order_count"] for s in summary["status_breakdown"]) == expected["orders"]


def test_purchase_order_details():
    order = operations_service.get_purchase_order_details(1)
    assert order["purchase_order_id"] == 1
    assert order["items"]
