"""The daily briefing: only the role's areas, only their branches, no
pay, and the same figures as the agents' tools."""

from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.deps import get_current_user
from app.auth.branch_access import BranchScope
from app.database.connection import SessionLocal
from app.database.models import AuditLog
from app.main import create_app
from app.services import briefing_service, insights_service, sales_service
from app.services.briefing_service import periods
from tests.conftest import TEST_USER_PREFIX, make_user

KOCHI = BranchScope.only([1])


@asynccontextmanager
async def no_runtime(app):
    yield


def get(user):
    app = create_app(no_runtime)
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app, raise_server_exceptions=False) as client:
        return client.get("/api/v1/insights/briefing")


@pytest.mark.parametrize(
    ("as_of", "now", "before"),
    [
        # The same days of the month before.
        ("2018-08-10", ("2018-08-01", "2018-08-10"), ("2018-07-01", "2018-07-10")),
        # A whole month against a whole month, whatever their lengths.
        ("2018-02-28", ("2018-02-01", "2018-02-28"), ("2018-01-01", "2018-01-31")),
        # A day the shorter month doesn't have, and a new year.
        ("2018-03-30", ("2018-03-01", "2018-03-30"), ("2018-02-01", "2018-02-28")),
        ("2018-01-05", ("2018-01-01", "2018-01-05"), ("2017-12-01", "2017-12-05")),
    ],
)
def test_the_month_is_compared_with_the_same_days_before(as_of, now, before):
    found = periods(date.fromisoformat(as_of))
    assert [tuple(day.isoformat() for day in period) for period in found] == [now, before]


@pytest.mark.db
@pytest.mark.parametrize(
    ("role", "areas"),
    [
        ("admin", ["sales", "finance", "operations", "inventory", "hr"]),
        ("sales", ["sales", "inventory"]),
        # Their own area first.
        ("fin", ["finance", "sales"]),
        ("buyer", ["operations", "inventory"]),
        ("cs", ["sales"]),
        ("hr", ["hr"]),
    ],
)
def test_each_role_is_briefed_on_its_areas_only(role, areas):
    body = get(make_user(role)).json()
    assert body["areas"] == areas
    assert {figure["area"] for figure in body["figures"]} == set(areas)


@pytest.mark.db
def test_a_role_with_no_data_area_is_refused():
    user = replace(make_user("hr"), permissions=frozenset({"knowledge:read"}))
    assert get(user).status_code == 403


@pytest.mark.db
def test_figures_match_the_agents_tools_in_the_users_branches():
    body = get(make_user("sales", branch_scope=KOCHI)).json()
    figures = {figure["key"]: figure for figure in body["figures"]}

    def revenue(start, end):
        return sales_service.get_sales_summary(
            date.fromisoformat(start), date.fromisoformat(end), scope=KOCHI
        )["total_revenue"]

    assert body["branches_covered"] == ["Kochi Main Branch"]
    assert figures["revenue"]["value"] == pytest.approx(revenue(body["start_date"], body["as_of"]))
    assert figures["revenue"]["previous"] == pytest.approx(
        revenue(body["previous_start"], body["previous_end"])
    )
    # One branch has no best branch, and others are never named.
    assert "top_branch" not in figures


@pytest.mark.db
def test_no_branches_means_no_figures_from_any():
    body = get(make_user("admin", branch_scope=BranchScope.none())).json()
    assert body["branches_covered"] == []
    assert all(figure["value"] == 0 and not figure["name"] for figure in body["figures"])


@pytest.mark.db
def test_people_are_counted_but_pay_is_never_told():
    body = get(make_user("hr")).json()
    assert {figure["key"] for figure in body["figures"]} <= {"employees", "late"}


@pytest.mark.db
def test_it_covers_up_to_yesterday_or_the_last_records(monkeypatch):
    user, scope = make_user("cs"), BranchScope.all()
    monkeypatch.setattr(
        insights_service, "data_span", lambda: {"first": "2016-08-01", "last": "2018-08-31"}
    )
    live = briefing_service.briefing(user, scope=scope, today=date(2018, 8, 15))
    assert (live["as_of"], live["up_to_date"]) == ("2018-08-14", True)
    sample = briefing_service.briefing(user, scope=scope, today=date(2026, 12, 25))
    assert (sample["as_of"], sample["up_to_date"]) == ("2018-08-31", False)

    monkeypatch.setattr(insights_service, "data_span", lambda: {"first": None, "last": None})
    assert briefing_service.briefing(user, scope=scope, today=date(2026, 12, 25))["up_to_date"]


@pytest.mark.db
def test_each_briefing_is_audited():
    get(make_user("sales", branch_scope=KOCHI))
    with SessionLocal() as db:
        row = db.scalars(
            select(AuditLog)
            .where(AuditLog.username == f"{TEST_USER_PREFIX}sales")
            .order_by(AuditLog.id.desc())
        ).first()
    assert (row.action, row.resource) == ("insights_view", "insights/briefing")
    assert row.detail["sections"] == ["sales", "inventory"]
    assert row.detail["branch_scope"] == [1]
