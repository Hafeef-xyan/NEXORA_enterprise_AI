"""Alerts: only the role's rules, only their branches, only what is
recent."""

from contextlib import asynccontextmanager
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text

from app.api.deps import get_current_user
from app.auth.branch_access import BranchScope
from app.database.connection import SessionLocal, engine
from app.database.models import AuditLog
from app.main import create_app
from app.services import alerts_service
from tests.conftest import TEST_USER_PREFIX, make_user

KOCHI = BranchScope.only([1])
LAST = date(2018, 8, 31)


@asynccontextmanager
async def no_runtime(app):
    yield


def get(user, **params):
    app = create_app(no_runtime)
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app, raise_server_exceptions=False) as client:
        return client.get("/api/v1/insights/alerts", params=params)


def test_today_is_the_last_day_with_records_only_once_they_are_old():
    now = date(2026, 12, 25)
    assert alerts_service._today("2026-12-18", now) == now
    assert alerts_service._today("2026-12-17", now) == date(2026, 12, 17)
    assert alerts_service._today(None, now) == now


@pytest.mark.db
@pytest.mark.parametrize(
    ("role", "rules"),
    [
        (
            "admin",
            ["low_stock", "production_late", "orders_waiting", "invoices_overdue", "bills_due"],
        ),
        ("sales", ["low_stock", "orders_waiting"]),
        ("fin", ["orders_waiting", "invoices_overdue", "bills_due"]),
        ("ops", ["low_stock", "production_late"]),
        ("cs", ["orders_waiting"]),
        ("hr", []),
    ],
)
def test_each_role_gets_its_own_rules_only(role, rules):
    body = get(make_user(role)).json()
    assert body["rules"] == rules
    assert {alert["rule"] for alert in body["alerts"]} <= set(rules)


@pytest.mark.db
def test_records_stay_in_the_users_branches():
    everywhere = get(make_user("admin"), low_stock_units=100).json()["alerts"]
    kochi = get(make_user("admin", branch_scope=KOCHI), low_stock_units=100).json()
    assert kochi["branches_covered"] == ["Kochi Main Branch"]
    everything = {alert["rule"]: set(alert["ids"]) for alert in everywhere}
    assert kochi["alerts"]
    for alert in kochi["alerts"]:
        assert set(alert["ids"]) < everything[alert["rule"]]
        assert {record["branch"] for record in alert["records"]} == {"Kochi Main Branch"}
    assert get(make_user("admin", branch_scope=BranchScope.none())).json()["alerts"] == []


@pytest.mark.db
def test_low_stock_is_what_is_under_the_chosen_level():
    with engine.connect() as connection:
        expected = set(
            connection.execute(text("SELECT id FROM inventory_stocks WHERE quantity < 60"))
            .scalars()
            .all()
        )
    [alert] = [
        a
        for a in get(make_user("ops"), low_stock_units=60).json()["alerts"]
        if a["rule"] == "low_stock"
    ]
    assert set(alert["ids"]) == expected
    assert alert["count"] == len(expected)
    assert len(alert["records"]) <= 5
    levels = [record["quantity"] for record in alert["records"]]
    assert levels == sorted(levels)
    assert levels[-1] < 60
    assert get(make_user("ops"), low_stock_units=0).status_code == 422


@pytest.mark.db
def test_only_recent_money_matters_are_news():
    scope = BranchScope.all()
    overdue = alerts_service._invoices_overdue(LAST, scope)
    due = alerts_service._bills_due(LAST, scope)
    waiting = alerts_service._orders_waiting(LAST, scope)
    week = timedelta(days=7)
    assert overdue
    assert waiting
    assert all(LAST - week <= row["day"] < LAST and row["amount"] > 0 for row in overdue)
    assert all(LAST <= row["day"] <= LAST + week and row["amount"] > 0 for row in due)
    assert all(LAST - 2 * week <= row["day"] < LAST - week for row in waiting)


@pytest.mark.db
def test_unfinished_production_is_late_after_its_end_date(monkeypatch):
    """Every sample order is finished, so one is reopened in a
    transaction that is rolled back."""

    with engine.connect() as connection, connection.begin() as change:
        order_id, end = connection.execute(
            text(
                "UPDATE production_orders SET status = 'planned' "
                "WHERE id = (SELECT MIN(id) FROM production_orders) RETURNING id, end_date"
            )
        ).one()

        def rows(sql, params):
            return [dict(row) for row in connection.execute(text(sql), params).mappings()]

        monkeypatch.setattr(alerts_service, "_rows", rows)
        scope = BranchScope.all()
        assert alerts_service._production_late(end, scope) == []
        late = alerts_service._production_late(end + timedelta(days=1), scope)
        assert [row["id"] for row in late] == [order_id]
        change.rollback()


@pytest.mark.db
def test_each_look_is_audited():
    get(make_user("sales", branch_scope=KOCHI))
    with SessionLocal() as db:
        row = db.scalars(
            select(AuditLog)
            .where(AuditLog.username == f"{TEST_USER_PREFIX}sales")
            .order_by(AuditLog.id.desc())
        ).first()
    assert (row.action, row.resource) == ("insights_view", "insights/alerts")
    assert row.detail["rules"] == ["low_stock", "orders_waiting"]
    assert row.detail["branch_scope"] == [1]
