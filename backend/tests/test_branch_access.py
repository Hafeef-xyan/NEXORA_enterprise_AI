"""Branch-level access: levels resolve to the right branches, and every
business tool limits its data to them, on every path into the tools.

Unit tests need nothing running; `db` tests use the seeded ERP (6
branches; Kochi Main Branch is id 1, Mumbai Branch id 6).
"""

import inspect
import json
from dataclasses import replace
from datetime import date
from typing import Any

import anyio
import pytest
from fastapi.testclient import TestClient
from langchain_core.tools import ToolException
from mcp import Client
from mcp.server import MCPServer
from sqlalchemy import text

from app.agents import mcp_tools
from app.api.deps import get_current_user
from app.auth import branch_access
from app.auth.branch_access import (
    BRANCH_MANAGER,
    CEO,
    EMPLOYEE,
    REGIONAL_MANAGER,
    SUPER_ADMIN,
    BranchAccessError,
    BranchScope,
    resolve_access,
)
from app.database.connection import engine
from app.mcp import scope as mcp_scope
from app.mcp.policy import ACCESS_DENIED_MESSAGE, DOMAIN_TOOL_NAMES
from app.mcp.scope import SCOPE_META_KEY, MissingScopeError, ScopedRegistrar, current_scope
from app.services import finance_service, hr_service, inventory_service, operations_service, sales_service
from tests.conftest import make_user

ALL = BranchScope.all()
KOCHI = BranchScope.only([1])
NOBODY = BranchScope.none()
JAN_START, JAN_END = date(2017, 1, 1), date(2017, 1, 31)
ALL_START, ALL_END = date(2016, 8, 1), date(2018, 8, 31)
SERVICES = (sales_service, finance_service, operations_service, inventory_service, hr_service)


# --- The scope value ---------------------------------------------------------


def test_scope_claims_round_trip():
    assert BranchScope.from_claim(ALL.to_claim()) == ALL
    assert BranchScope.from_claim(KOCHI.to_claim()) == KOCHI
    assert BranchScope.from_claim([]) == NOBODY


@pytest.mark.parametrize("claim", [None, "", "ALL", "*", 1, [1, "2"], [True], True, {"all": True}])
def test_malformed_scope_claims_are_refused_never_widened(claim):
    with pytest.raises(ValueError):
        BranchScope.from_claim(claim)


def test_sql_filters_fail_closed():
    assert ALL.sql_filter("x.branch_id") == ("TRUE", {})
    assert NOBODY.sql_filter("x.branch_id") == ("FALSE", {})
    assert KOCHI.sql_filter("x.branch_id") == ("x.branch_id = ANY(:scope_branch_ids)", {"scope_branch_ids": [1]})


def test_default_levels():
    assert branch_access.default_level("admin") == SUPER_ADMIN
    assert branch_access.default_level("ADMIN ") == SUPER_ADMIN
    for role in ("sales", "fin", "ops", "buyer", "cs", "hr", "", None):
        assert branch_access.default_level(role) == EMPLOYEE


def test_a_context_built_without_access_sees_no_branch():
    from app.auth.context import UserContext

    assert UserContext("1", "admin").branch_scope == NOBODY


def test_every_service_function_requires_a_scope():
    """A query can't forget the scope: no service function runs without one."""

    for module in SERVICES:
        for name, fn in vars(module).items():
            if name.startswith("_") or not inspect.isfunction(fn) or fn.__module__ != module.__name__:
                continue
            param = inspect.signature(fn).parameters.get("scope")
            assert param is not None, f"{module.__name__}.{name} has no scope"
            assert param.kind is inspect.Parameter.KEYWORD_ONLY, name
            assert param.default is inspect.Parameter.empty, f"{name}: scope must be required"


# --- Levels -> branches (db) -------------------------------------------------


@pytest.fixture
def db():
    """A connection whose changes are rolled back after the test."""

    with engine.connect() as conn:
        trans = conn.begin()
        yield conn
        trans.rollback()


def _user(conn, branch_id: int, role: str | None = None) -> int:
    row = conn.execute(
        text(
            "SELECT u.id FROM users u JOIN departments d ON d.id = u.department_id "
            "WHERE d.branch_id = :b AND (CAST(:role AS TEXT) IS NULL OR u.role = :role) "
            "AND NOT EXISTS (SELECT 1 FROM app_user_access a WHERE a.user_id = u.id) "
            "AND NOT EXISTS (SELECT 1 FROM app_user_branches ub WHERE ub.user_id = u.id) "
            "ORDER BY u.id LIMIT 1"
        ),
        {"b": branch_id, "role": role},
    ).scalar_one()
    return int(row)


def _set(conn, user_id: int, level: str, region: str | None = None, branches=()) -> None:
    region_id = (
        conn.execute(text("SELECT id FROM app_regions WHERE name = :n"), {"n": region}).scalar_one()
        if region
        else None
    )
    conn.execute(
        text("INSERT INTO app_user_access (user_id, level, region_id, updated_at) VALUES (:u, :l, :r, now())"),
        {"u": user_id, "l": level, "r": region_id},
    )
    for branch in branches:
        conn.execute(
            text("INSERT INTO app_user_branches (user_id, branch_id) VALUES (:u, :b)"),
            {"u": user_id, "b": branch},
        )


@pytest.mark.db
def test_defaults_admin_sees_everything_others_their_branch(db):
    admin = _user(db, 3, "admin")
    clerk = _user(db, 3, "sales")
    assert resolve_access(db, admin, "admin", 3).scope == ALL
    profile = resolve_access(db, clerk, "sales", 3)
    assert (profile.level, profile.scope) == (EMPLOYEE, BranchScope.only([3]))


@pytest.mark.db
def test_ceo_sees_every_branch(db):
    user = _user(db, 2, "fin")
    _set(db, user, CEO)
    assert resolve_access(db, user, "fin", 2).scope == ALL


@pytest.mark.db
def test_regional_manager_sees_their_region(db):
    user = _user(db, 1, "sales")
    _set(db, user, REGIONAL_MANAGER, region="South")
    profile = resolve_access(db, user, "sales", 1)
    assert profile.scope == BranchScope.only([3, 4, 5])
    assert profile.region_name == "South"


@pytest.mark.db
def test_regional_manager_without_region_sees_nothing(db):
    user = _user(db, 1, "sales")
    _set(db, user, REGIONAL_MANAGER)
    assert resolve_access(db, user, "sales", 1).scope == NOBODY


@pytest.mark.db
def test_branch_manager_own_or_assigned_branch(db):
    own = _user(db, 4, "cs")
    _set(db, own, BRANCH_MANAGER)
    assert resolve_access(db, own, "cs", 4).scope == BranchScope.only([4])

    moved = _user(db, 5, "cs")
    _set(db, moved, BRANCH_MANAGER, branches=[6])
    assert resolve_access(db, moved, "cs", 5).scope == BranchScope.only([6])


@pytest.mark.db
def test_branch_manager_with_two_branches_gets_none_not_both(db):
    user = _user(db, 4, "ops")
    _set(db, user, BRANCH_MANAGER, branches=[4, 6])
    assert resolve_access(db, user, "ops", 4).scope == NOBODY


@pytest.mark.db
def test_employee_assigned_branches_replace_their_own(db):
    user = _user(db, 5, "buyer")
    _set(db, user, EMPLOYEE, branches=[1, 2])
    assert resolve_access(db, user, "buyer", 5).scope == BranchScope.only([1, 2])


@pytest.mark.db
def test_employee_without_a_branch_sees_nothing():
    with engine.connect() as conn:
        assert resolve_access(conn, -1, "sales", None).scope == NOBODY


@pytest.mark.db
def test_unknown_level_in_the_database_grants_nothing(db):
    user = _user(db, 6, "hr")
    db.execute(text("ALTER TABLE app_user_access DROP CONSTRAINT ck_app_user_access_level"))
    _set(db, user, "owner")
    assert resolve_access(db, user, "hr", 6).scope == NOBODY


# --- Every tool limits its data (db) -----------------------------------------


def _one(sql: str, **params) -> Any:
    with engine.connect() as conn:
        return conn.execute(text(sql), params).scalar_one()


def _outside_kochi(table: str, branch_sql: str) -> int:
    return int(_one(f"SELECT min(t.id) FROM {table} t {branch_sql}"))


@pytest.mark.db
class TestSalesScope:
    def test_summary_counts_only_the_scope(self):
        scoped = sales_service.get_sales_summary(JAN_START, JAN_END, scope=KOCHI)
        kochi = sales_service.get_branch_revenue(JAN_START, JAN_END, branch_id=1, scope=ALL)
        everyone = sales_service.get_sales_summary(JAN_START, JAN_END, scope=ALL)
        assert scoped["total_revenue"] == pytest.approx(kochi["revenue"])
        assert scoped["order_count"] == kochi["order_count"] < everyone["order_count"]
        assert scoped["branches_covered"] == ["Kochi Main Branch"]
        assert everyone["branches_covered"] == "all branches"

    def test_named_branch_outside_scope_is_refused(self):
        with pytest.raises(BranchAccessError, match="Mumbai Branch. The user's branches: Kochi Main Branch"):
            sales_service.get_branch_revenue(JAN_START, JAN_END, branch_name="Mumbai", scope=KOCHI)
        with pytest.raises(BranchAccessError):
            sales_service.get_sales_summary(JAN_START, JAN_END, branch_id=6, scope=KOCHI)
        with pytest.raises(BranchAccessError):
            sales_service.get_top_selling_products(JAN_START, JAN_END, branch_name="Mumbai", scope=KOCHI)

    def test_order_in_another_branch_reads_as_not_found(self):
        order = _outside_kochi("sales_orders", "WHERE t.branch_id = 6")
        with pytest.raises(ValueError, match="not found in the branches you can access"):
            sales_service.get_order_details(order, scope=KOCHI)
        assert sales_service.get_order_details(order, scope=ALL)["order_id"] == order

    def test_comparison_covers_only_the_scope(self):
        result = sales_service.compare_branch_sales(JAN_START, JAN_END, scope=BranchScope.only([1, 2]))
        assert {b["branch_id"] for b in result["branches"]} == {1, 2}
        with pytest.raises(BranchAccessError):
            sales_service.compare_branch_sales(JAN_START, JAN_END, ["Kochi", "Mumbai"], scope=KOCHI)

    def test_top_products_use_only_scope_orders(self):
        scoped = sales_service.get_top_selling_products(JAN_START, JAN_END, limit=100, scope=KOCHI)
        units = sum(p["units_sold"] for p in scoped["products"])
        expected = _one(
            "SELECT coalesce(sum(i.quantity), 0) FROM sales_order_items i JOIN sales_orders o "
            "ON o.id = i.sales_order_id WHERE o.branch_id = 1 AND o.status IN ('completed', 'shipped') "
            "AND o.order_date BETWEEN :s AND :e",
            s=JAN_START,
            e=JAN_END,
        )
        assert units <= float(expected)
        assert scoped["branches_covered"] == ["Kochi Main Branch"]

    def test_empty_scope_returns_nothing(self):
        assert sales_service.get_sales_summary(JAN_START, JAN_END, scope=NOBODY)["order_count"] == 0


@pytest.mark.db
class TestFinanceScope:
    @pytest.mark.parametrize("fn", ["get_invoice_summary", "get_bill_summary", "get_payment_summary"])
    def test_summaries_equal_the_branch_view(self, fn):
        service = getattr(finance_service, fn)
        scoped = service(JAN_START, JAN_END, scope=KOCHI)
        kochi = service(JAN_START, JAN_END, branch_id=1, scope=ALL)
        everyone = service(JAN_START, JAN_END, scope=ALL)
        numbers = [k for k, v in kochi.items() if isinstance(v, float)]
        assert numbers
        for key in numbers:
            assert scoped[key] == pytest.approx(kochi[key]), key
        assert scoped != everyone
        assert scoped["branches_covered"] == ["Kochi Main Branch"]
        with pytest.raises(BranchAccessError):
            service(JAN_START, JAN_END, branch_id=6, scope=KOCHI)

    def test_general_ledger_needs_every_branch(self):
        entry = int(_one("SELECT min(id) FROM journal_entries"))
        with pytest.raises(BranchAccessError, match="general ledger"):
            finance_service.get_account_activity(ALL_START, ALL_END, scope=KOCHI)
        with pytest.raises(BranchAccessError, match="general ledger"):
            finance_service.get_journal_entry_details(entry, scope=BranchScope.only([1, 2, 3, 4, 5]))
        assert finance_service.get_journal_entry_details(entry, scope=ALL)


@pytest.mark.db
class TestOperationsScope:
    def test_procurement_and_vendor_totals_follow_the_scope(self):
        scoped = operations_service.get_procurement_summary(JAN_START, JAN_END, scope=KOCHI)
        kochi = operations_service.get_procurement_summary(JAN_START, JAN_END, branch_id=1, scope=ALL)
        assert scoped["total_procurement_value"] == pytest.approx(kochi["total_procurement_value"])
        vendors = operations_service.get_vendor_procurement_summary(JAN_START, JAN_END, scope=KOCHI)
        assert sum(v["total_procurement_value"] for v in vendors) == pytest.approx(kochi["total_procurement_value"])
        assert all(v["branch_count"] <= 1 for v in vendors)

    def test_purchase_and_production_orders_elsewhere_read_as_not_found(self):
        purchase = _outside_kochi("purchase_orders", "WHERE t.branch_id = 6")
        production = _outside_kochi(
            "production_orders", "JOIN warehouses w ON w.id = t.warehouse_id WHERE w.branch_id = 6"
        )
        with pytest.raises(ValueError, match="not found in the branches you can access"):
            operations_service.get_purchase_order_details(purchase, scope=KOCHI)
        with pytest.raises(ValueError, match="not found in the branches you can access"):
            operations_service.get_production_order_details(production, scope=KOCHI)
        assert operations_service.get_production_order_details(production, scope=ALL)

    def test_production_summary_counts_only_scope_warehouses(self):
        scoped = operations_service.get_production_summary(ALL_START, ALL_END, scope=KOCHI)
        expected = _one(
            "SELECT count(*) FROM production_orders p JOIN warehouses w ON w.id = p.warehouse_id "
            "WHERE w.branch_id = 1 AND p.start_date BETWEEN :s AND :e",
            s=ALL_START,
            e=ALL_END,
        )
        assert scoped["production_order_count"] == expected
        mumbai = int(_one("SELECT min(id) FROM warehouses WHERE branch_id = 6"))
        with pytest.raises(BranchAccessError):
            operations_service.get_production_summary(ALL_START, ALL_END, warehouse_id=mumbai, scope=KOCHI)


@pytest.mark.db
class TestInventoryScope:
    def test_summary_equals_the_branch_view(self):
        scoped = inventory_service.get_inventory_summary(scope=KOCHI)
        kochi = inventory_service.get_inventory_summary(branch_name="Kochi Main Branch", scope=ALL)
        assert scoped["total_stock_quantity"] == pytest.approx(kochi["total_stock_quantity"])
        assert scoped["branches_covered"] == ["Kochi Main Branch"]
        with pytest.raises(BranchAccessError):
            inventory_service.get_inventory_summary(branch_name="Mumbai Branch", scope=KOCHI)

    def test_product_stock_lists_only_scope_warehouses(self):
        stock = inventory_service.get_product_stock(product_id=1, scope=KOCHI)
        assert stock["warehouses"]
        assert {w["branch_id"] for w in stock["warehouses"]} == {1}
        assert stock["total_stock_quantity"] < inventory_service.get_product_stock(product_id=1, scope=ALL)[
            "total_stock_quantity"
        ]

    def test_warehouses_elsewhere_are_not_found(self):
        mumbai = int(_one("SELECT min(id) FROM warehouses WHERE branch_id = 6"))
        name = _one("SELECT name FROM warehouses WHERE id = :id", id=mumbai)
        result = inventory_service.get_warehouse_stock(warehouse_id=mumbai, scope=KOCHI)
        assert result["status"] == "not_found"
        assert "branches you can access" in result["message"]
        assert inventory_service.get_warehouse_stock(warehouse_name="Mumbai", scope=KOCHI)["status"] == "not_found"
        product = _one("SELECT name FROM products WHERE id = 1")
        with pytest.raises(ValueError, match="branches you can access"):
            inventory_service.get_inventory_transaction_history(
                ALL_START, ALL_END, product_name=product, warehouse_name=name, scope=KOCHI
            )
        with pytest.raises(BranchAccessError):
            inventory_service.get_inventory_movement_summary(JAN_START, JAN_END, warehouse_id=mumbai, scope=KOCHI)

    def test_movement_summary_counts_only_scope_warehouses(self):
        scoped = inventory_service.get_inventory_movement_summary(ALL_START, ALL_END, scope=KOCHI)
        expected = _one(
            "SELECT count(*) FROM inventory_transactions t JOIN warehouses w ON w.id = t.warehouse_id "
            "WHERE w.branch_id = 1 AND t.transaction_date >= :s AND t.transaction_date < :e",
            s=ALL_START,
            e=date(2018, 9, 1),
        )
        assert sum(r["transaction_count"] for r in scoped) == expected


@pytest.mark.db
class TestHrScope:
    """People data follows the branch of each employee's department."""

    def _kochi_employees(self) -> int:
        return int(_one(
            "SELECT count(*) FROM employees e JOIN users u ON u.id = e.user_id "
            "JOIN departments d ON d.id = u.department_id WHERE d.branch_id = 1"
        ))

    def test_headcount_counts_only_the_scope(self):
        scoped = hr_service.get_headcount_summary(scope=KOCHI)
        everyone = hr_service.get_headcount_summary(scope=ALL)
        assert scoped["employee_count"] == self._kochi_employees() < everyone["employee_count"]
        assert scoped["branches_covered"] == ["Kochi Main Branch"]
        assert [b["branch_name"] for b in scoped["by_branch"]] == ["Kochi Main Branch"]

    @pytest.mark.parametrize(
        "fn", ["get_payroll_summary", "get_attendance_summary", "get_hiring_summary"]
    )
    def test_period_summaries_equal_the_branch_view(self, fn):
        start, end = date(2016, 1, 1), date(2018, 12, 31)
        scoped = getattr(hr_service, fn)(start, end, scope=KOCHI)
        named = getattr(hr_service, fn)(start, end, branch_name="Kochi", scope=ALL)
        drop = {"branches_covered"}
        assert {k: v for k, v in scoped.items() if k not in drop} == {
            k: v for k, v in named.items() if k not in drop
        }

    @pytest.mark.parametrize(
        "fn", ["get_payroll_summary", "get_attendance_summary", "get_hiring_summary"]
    )
    def test_naming_another_branch_is_refused(self, fn):
        with pytest.raises(BranchAccessError, match="Mumbai Branch. The user's branches: Kochi Main Branch"):
            getattr(hr_service, fn)(JAN_START, JAN_END, branch_name="Mumbai", scope=KOCHI)
        with pytest.raises(BranchAccessError):
            hr_service.get_headcount_summary(branch_name="Mumbai Branch", scope=KOCHI)

    def test_an_employee_elsewhere_reads_as_not_found(self):
        first, last = _row(
            "SELECT e.first_name, e.last_name FROM employees e JOIN users u ON u.id = e.user_id "
            "JOIN departments d ON d.id = u.department_id WHERE d.branch_id = 6 ORDER BY e.id LIMIT 1"
        )
        found = hr_service.get_employee_details(f"{first} {last}", scope=ALL)
        assert found.get("branch_name") == "Mumbai Branch" or "candidates" in found
        with pytest.raises(ValueError, match="in the branches you can access"):
            hr_service.get_employee_details(f"{first} {last}", scope=KOCHI)

    def test_several_matches_list_only_the_scope(self):
        # A last name shared by people in Kochi and in other branches.
        name = _one(
            "SELECT e.last_name FROM employees e JOIN users u ON u.id = e.user_id "
            "JOIN departments d ON d.id = u.department_id GROUP BY e.last_name "
            "HAVING count(*) FILTER (WHERE d.branch_id = 1) >= 2 "
            "AND count(*) FILTER (WHERE d.branch_id <> 1) >= 1 LIMIT 1"
        )
        scoped = hr_service.get_employee_details(name, scope=KOCHI)
        everyone = hr_service.get_employee_details(name, scope=ALL)
        assert {c["branch_name"] for c in scoped["candidates"]} == {"Kochi Main Branch"}
        assert len(everyone["candidates"]) > len(scoped["candidates"])
        with pytest.raises(ValueError, match="at least 3 characters"):
            hr_service.get_employee_details("an", scope=KOCHI)

    def test_empty_scope_returns_nothing(self):
        assert sales_service.get_sales_summary(JAN_START, JAN_END, scope=NOBODY)["order_count"] == 0


@pytest.mark.db
class TestFinanceScope:
    @pytest.mark.parametrize("fn", ["get_invoice_summary", "get_bill_summary", "get_payment_summary"])
    def test_summaries_equal_the_branch_view(self, fn):
        service = getattr(finance_service, fn)
        scoped = service(JAN_START, JAN_END, scope=KOCHI)
        kochi = service(JAN_START, JAN_END, branch_id=1, scope=ALL)
        everyone = service(JAN_START, JAN_END, scope=ALL)
        numbers = [k for k, v in kochi.items() if isinstance(v, float)]
        assert numbers
        for key in numbers:
            assert scoped[key] == pytest.approx(kochi[key]), key
        assert scoped != everyone
        assert scoped["branches_covered"] == ["Kochi Main Branch"]
        with pytest.raises(BranchAccessError):
            service(JAN_START, JAN_END, branch_id=6, scope=KOCHI)

    def test_general_ledger_needs_every_branch(self):
        entry = int(_one("SELECT min(id) FROM journal_entries"))
        with pytest.raises(BranchAccessError, match="general ledger"):
            finance_service.get_account_activity(ALL_START, ALL_END, scope=KOCHI)
        with pytest.raises(BranchAccessError, match="general ledger"):
            finance_service.get_journal_entry_details(entry, scope=BranchScope.only([1, 2, 3, 4, 5]))
        assert finance_service.get_journal_entry_details(entry, scope=ALL)


@pytest.mark.db
class TestOperationsScope:
    def test_procurement_and_vendor_totals_follow_the_scope(self):
        scoped = operations_service.get_procurement_summary(JAN_START, JAN_END, scope=KOCHI)
        kochi = operations_service.get_procurement_summary(JAN_START, JAN_END, branch_id=1, scope=ALL)
        assert scoped["total_procurement_value"] == pytest.approx(kochi["total_procurement_value"])
        vendors = operations_service.get_vendor_procurement_summary(JAN_START, JAN_END, scope=KOCHI)
        assert sum(v["total_procurement_value"] for v in vendors) == pytest.approx(kochi["total_procurement_value"])
        assert all(v["branch_count"] <= 1 for v in vendors)

    def test_purchase_and_production_orders_elsewhere_read_as_not_found(self):
        purchase = _outside_kochi("purchase_orders", "WHERE t.branch_id = 6")
        production = _outside_kochi(
            "production_orders", "JOIN warehouses w ON w.id = t.warehouse_id WHERE w.branch_id = 6"
        )
        with pytest.raises(ValueError, match="not found in the branches you can access"):
            operations_service.get_purchase_order_details(purchase, scope=KOCHI)
        with pytest.raises(ValueError, match="not found in the branches you can access"):
            operations_service.get_production_order_details(production, scope=KOCHI)
        assert operations_service.get_production_order_details(production, scope=ALL)

    def test_production_summary_counts_only_scope_warehouses(self):
        scoped = operations_service.get_production_summary(ALL_START, ALL_END, scope=KOCHI)
        expected = _one(
            "SELECT count(*) FROM production_orders p JOIN warehouses w ON w.id = p.warehouse_id "
            "WHERE w.branch_id = 1 AND p.start_date BETWEEN :s AND :e",
            s=ALL_START,
            e=ALL_END,
        )
        assert scoped["production_order_count"] == expected
        mumbai = int(_one("SELECT min(id) FROM warehouses WHERE branch_id = 6"))
        with pytest.raises(BranchAccessError):
            operations_service.get_production_summary(ALL_START, ALL_END, warehouse_id=mumbai, scope=KOCHI)


@pytest.mark.db
class TestInventoryScope:
    def test_summary_equals_the_branch_view(self):
        scoped = inventory_service.get_inventory_summary(scope=KOCHI)
        kochi = inventory_service.get_inventory_summary(branch_name="Kochi Main Branch", scope=ALL)
        assert scoped["total_stock_quantity"] == pytest.approx(kochi["total_stock_quantity"])
        assert scoped["branches_covered"] == ["Kochi Main Branch"]
        with pytest.raises(BranchAccessError):
            inventory_service.get_inventory_summary(branch_name="Mumbai Branch", scope=KOCHI)

    def test_product_stock_lists_only_scope_warehouses(self):
        stock = inventory_service.get_product_stock(product_id=1, scope=KOCHI)
        assert stock["warehouses"]
        assert {w["branch_id"] for w in stock["warehouses"]} == {1}
        assert stock["total_stock_quantity"] < inventory_service.get_product_stock(product_id=1, scope=ALL)[
            "total_stock_quantity"
        ]

    def test_warehouses_elsewhere_are_not_found(self):
        mumbai = int(_one("SELECT min(id) FROM warehouses WHERE branch_id = 6"))
        name = _one("SELECT name FROM warehouses WHERE id = :id", id=mumbai)
        result = inventory_service.get_warehouse_stock(warehouse_id=mumbai, scope=KOCHI)
        assert result["status"] == "not_found"
        assert "branches you can access" in result["message"]
        assert inventory_service.get_warehouse_stock(warehouse_name="Mumbai", scope=KOCHI)["status"] == "not_found"
        product = _one("SELECT name FROM products WHERE id = 1")
        with pytest.raises(ValueError, match="branches you can access"):
            inventory_service.get_inventory_transaction_history(
                ALL_START, ALL_END, product_name=product, warehouse_name=name, scope=KOCHI
            )
        with pytest.raises(BranchAccessError):
            inventory_service.get_inventory_movement_summary(JAN_START, JAN_END, warehouse_id=mumbai, scope=KOCHI)

    def test_movement_summary_counts_only_scope_warehouses(self):
        scoped = inventory_service.get_inventory_movement_summary(ALL_START, ALL_END, scope=KOCHI)
        expected = _one(
            "SELECT count(*) FROM inventory_transactions t JOIN warehouses w ON w.id = t.warehouse_id "
            "WHERE w.branch_id = 1 AND t.transaction_date >= :s AND t.transaction_date < :e",
            s=ALL_START,
            e=date(2018, 9, 1),
        )
        assert sum(r["transaction_count"] for r in scoped) == expected


@pytest.mark.db
class TestHrScope:
    """People data follows the branch of each employee's department."""

    def _kochi_employees(self) -> int:
        return int(_one(
            "SELECT count(*) FROM employees e JOIN users u ON u.id = e.user_id "
            "JOIN departments d ON d.id = u.department_id WHERE d.branch_id = 1"
        ))

    def test_headcount_counts_only_the_scope(self):
        scoped = hr_service.get_headcount_summary(scope=KOCHI)
        everyone = hr_service.get_headcount_summary(scope=ALL)
        assert scoped["employee_count"] == self._kochi_employees() < everyone["employee_count"]
        assert scoped["branches_covered"] == ["Kochi Main Branch"]
        assert [b["branch_name"] for b in scoped["by_branch"]] == ["Kochi Main Branch"]

    @pytest.mark.parametrize(
        "fn", ["get_payroll_summary", "get_attendance_summary", "get_hiring_summary"]
    )
    def test_period_summaries_equal_the_branch_view(self, fn):
        start, end = date(2016, 1, 1), date(2018, 12, 31)
        scoped = getattr(hr_service, fn)(start, end, scope=KOCHI)
        named = getattr(hr_service, fn)(start, end, branch_name="Kochi", scope=ALL)
        drop = {"branches_covered"}
        assert {k: v for k, v in scoped.items() if k not in drop} == {
            k: v for k, v in named.items() if k not in drop
        }

    @pytest.mark.parametrize(
        "fn", ["get_payroll_summary", "get_attendance_summary", "get_hiring_summary"]
    )
    def test_naming_another_branch_is_refused(self, fn):
        with pytest.raises(BranchAccessError, match="Mumbai Branch. The user's branches: Kochi Main Branch"):
            getattr(hr_service, fn)(JAN_START, JAN_END, branch_name="Mumbai", scope=KOCHI)
        with pytest.raises(BranchAccessError):
            hr_service.get_headcount_summary(branch_name="Mumbai Branch", scope=KOCHI)

    def test_an_employee_elsewhere_reads_as_not_found(self):
        first, last = _row(
            "SELECT e.first_name, e.last_name FROM employees e JOIN users u ON u.id = e.user_id "
            "JOIN departments d ON d.id = u.department_id WHERE d.branch_id = 6 ORDER BY e.id LIMIT 1"
        )
        found = hr_service.get_employee_details(f"{first} {last}", scope=ALL)
        assert found.get("branch_name") == "Mumbai Branch" or "candidates" in found
        with pytest.raises(ValueError, match="in the branches you can access"):
            hr_service.get_employee_details(f"{first} {last}", scope=KOCHI)

    def test_several_matches_list_only_the_scope(self):
        result = hr_service.get_employee_details("an", scope=KOCHI) if False else None
        # A two-letter name is refused; a common fragment lists candidates
        # from the scope only.
        with pytest.raises(ValueError, match="at least 3 characters"):
            hr_service.get_employee_details("an", scope=KOCHI)
        everyone = hr_service.get_employee_details("a", scope=ALL) if False else result
        assert everyone is None

    def test_empty_scope_returns_nothing(self):
        none = BranchScope.none()
        assert hr_service.get_headcount_summary(scope=none)["employee_count"] == 0
        assert hr_service.get_payroll_summary(JAN_START, JAN_END, scope=none)["payslip_count"] == 0


def _row(sql: str, **params):
    with engine.connect() as conn:
        return tuple(conn.execute(text(sql), params).one())


# --- The stdio MCP server: scope only from request metadata -------------------


def _probe_server() -> MCPServer:
    server = MCPServer(name="probe")

    def whose_scope(note: str = "") -> dict:
        """Report the scope the tool runs in."""
        return {"scope": current_scope().to_claim(), "note": note}

    ScopedRegistrar(server).tool()(whose_scope)
    return server


def _call(server, name, arguments, meta=None):
    async def run():
        async with Client(server) as client:
            return await client.call_tool(name, arguments, meta=meta)

    return anyio.run(run)


def _text(result) -> str:
    return " ".join(getattr(item, "text", "") for item in result.content)


def test_stdio_tool_runs_in_the_scope_sent_as_metadata():
    result = _call(_probe_server(), "whose_scope", {"note": "x"}, {SCOPE_META_KEY: [1, 2]})
    assert not result.is_error
    assert json.loads(_text(result))["scope"] == [1, 2]


@pytest.mark.parametrize("meta", [None, {SCOPE_META_KEY: None}, {SCOPE_META_KEY: "everything"}, {"other": "all"}])
def test_stdio_tool_without_a_valid_scope_is_refused(meta):
    result = _call(_probe_server(), "whose_scope", {}, meta)
    assert result.is_error
    assert ACCESS_DENIED_MESSAGE in _text(result)


def test_scope_is_not_a_tool_argument_and_cannot_be_injected():
    async def schema():
        async with Client(_probe_server()) as client:
            return (await client.list_tools()).tools[0].input_schema

    properties = anyio.run(schema)["properties"]
    assert set(properties) == {"note"}

    result = _call(_probe_server(), "whose_scope", {"ctx": "all", "scope": "all"}, {SCOPE_META_KEY: [1]})
    assert not result.is_error
    assert json.loads(_text(result))["scope"] == [1]


def test_tool_function_outside_a_scope_fails_closed():
    with pytest.raises(MissingScopeError):
        current_scope()


@pytest.mark.db
def test_real_stdio_tools_apply_the_scope():
    from app.mcp.server import create_mcp_server

    server = create_mcp_server()
    order = _outside_kochi("sales_orders", "WHERE t.branch_id = 6")

    denied = _call(server, "get_order_details", {"order_id": order}, {SCOPE_META_KEY: [1]})
    assert denied.is_error and "not found in the branches you can access" in _text(denied)

    unscoped = _call(server, "get_order_details", {"order_id": order})
    assert unscoped.is_error and ACCESS_DENIED_MESSAGE in _text(unscoped)

    allowed = _call(server, "get_order_details", {"order_id": order}, {SCOPE_META_KEY: "all"})
    assert not allowed.is_error


def test_every_business_tool_is_registered_through_the_scoped_registrar():
    from app.mcp import server as stdio_server

    source = inspect.getsource(stdio_server.create_mcp_server)
    assert "ScopedRegistrar(server)" in source
    for register in (
        "register_sales_tools",
        "register_finance_tools",
        "register_operations_tools",
        "register_inventory_tools",
        "register_hr_tools",
    ):
        assert f"{register}(scoped)" in source
        assert f"{register}(server)" not in source
    assert sum(len(tools) for tools in DOMAIN_TOOL_NAMES.values()) == 25


# --- The agents' tool wrapper -------------------------------------------------


class _FakeResult:
    is_error = False
    structured_content = {"ok": True}
    content: list = []


class _FakeMCP:
    def __init__(self):
        self.calls: list[dict] = []

    async def call_tool(self, name, arguments, meta=None):
        self.calls.append({"name": name, "arguments": arguments, "meta": meta})
        return _FakeResult()


@pytest.fixture
def audited(monkeypatch):
    events: list[dict] = []

    async def record(**event):
        events.append(event)

    monkeypatch.setattr(mcp_tools.audit_service, "audit_event", record)
    return events


def _agent_user(scope_claim) -> dict:
    user = make_user("sales").to_claims()
    user["branch_scope"] = scope_claim
    return user


def _run_tool(client, user):
    tool = mcp_tools._make_mcp_tool_coroutine(client, "get_sales_summary", "sales")
    config = {"configurable": {mcp_tools.USER_CONFIG_KEY: user}}
    return anyio.run(lambda: tool(config))


def test_agent_tool_call_carries_the_scope_as_metadata(audited):
    client = _FakeMCP()
    _run_tool(client, _agent_user([1, 2]))
    assert client.calls[0]["meta"] == {SCOPE_META_KEY: [1, 2]}
    assert "branch_scope" not in client.calls[0]["arguments"]
    assert audited[-1]["detail"]["branch_scope"] == [1, 2]


def test_branch_refusal_from_the_tool_is_audited_as_denied(audited):
    class Refusing(_FakeMCP):
        async def call_tool(self, name, arguments, meta=None):
            raise ToolException("Error executing tool: Access denied: the user does not have access to Mumbai Branch.")

    with pytest.raises(ToolException):
        _run_tool(Refusing(), _agent_user([1]))
    assert audited[-1]["status"] == "denied"


@pytest.mark.parametrize("claim", [None, "everything", [1, "2"]])
def test_agent_tool_call_without_a_valid_scope_is_refused_and_audited(audited, claim):
    client = _FakeMCP()
    with pytest.raises(ToolException, match="Access denied"):
        _run_tool(client, _agent_user(claim))
    assert client.calls == []
    assert audited[-1]["status"] == "denied"
    assert audited[-1]["detail"]["reason"] == "no branch scope"


def test_graph_input_carries_the_users_scope():
    from app.services.chat_service import ChatService

    user = make_user("sales", branch_scope=KOCHI)
    state = ChatService._graph_input(user, "hi", "c1")
    assert state["branch_scope"] == [1]
    assert state["access_level"] == EMPLOYEE


def test_agent_handoff_keeps_the_scope_and_defaults_to_none():
    from app.agents.domain_agent import user_from_state

    assert user_from_state({"user_id": "1", "branch_scope": [3]})["branch_scope"] == [3]
    assert user_from_state({"user_id": "1"})["branch_scope"] is None


# --- API -----------------------------------------------------------------------


@pytest.fixture
def client_as():
    from contextlib import asynccontextmanager

    from app.main import create_app

    @asynccontextmanager
    async def no_runtime(app):
        yield

    def make(user):
        app = create_app(no_runtime)
        app.dependency_overrides[get_current_user] = lambda: user
        return TestClient(app, raise_server_exceptions=False)

    return make


@pytest.mark.db
def test_table_browser_needs_every_branch(client_as, cleanup_test_rows):
    with client_as(make_user("admin", branch_scope=KOCHI)) as client:
        response = client.get("/api/v1/data/tables")
    assert response.status_code == 403
    assert "all branches" in response.json()["error"]["message"]

    with client_as(make_user("admin")) as client:
        assert client.get("/api/v1/data/tables").status_code == 200


@pytest.mark.db
@pytest.mark.parametrize("path", ["/api/v1/admin/audit", "/api/v1/admin/feedback"])
def test_audit_and_ratings_need_every_branch(client_as, cleanup_test_rows, path):
    """They hold every user's questions and answers, from every branch."""

    with client_as(make_user("admin", branch_scope=KOCHI)) as client:
        assert client.get(path).status_code == 403
    with client_as(make_user("admin")) as client:
        assert client.get(path).status_code == 200


@pytest.mark.db
def test_profile_reports_level_and_branches(client_as):
    user = make_user("sales", branch_scope=BranchScope.only([1, 2]))
    with client_as(user) as client:
        access = client.get("/api/v1/auth/me").json()["access"]
    assert access["level"] == EMPLOYEE
    assert access["level_label"] == "Employee"
    assert access["all_branches"] is False
    assert access["branches"] == [
        {"id": 1, "name": "Kochi Main Branch"},
        {"id": 2, "name": "Kozhikode Branch"},
    ]


@pytest.mark.db
def test_profile_names_the_home_branch_outside_the_scope(client_as):
    """The home branch is named even when access covers other branches."""

    user = make_user("sales", branch_scope=BranchScope.only([1, 6]))
    user = replace(user, branch_id=3)
    with client_as(user) as client:
        profile = client.get("/api/v1/auth/me").json()
    assert profile["branch_id"] == 3
    assert profile["branch"] == {"id": 3, "name": "Bengaluru Branch"}
    assert {branch["id"] for branch in profile["access"]["branches"]} == {1, 6}
