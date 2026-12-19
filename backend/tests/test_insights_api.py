"""Business dashboards: sections follow the role, figures follow the
branch scope, and both agree with what the agents' tools report."""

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
from app.services import hr_service, insights_service, sales_service
from tests.conftest import TEST_USER_PREFIX, make_user

pytestmark = pytest.mark.db

KOCHI = BranchScope.only([1])
Q1 = {"start_date": "2017-01-01", "end_date": "2017-03-31"}
SECTIONS = ("sales", "finance", "operations", "inventory", "hr")


@asynccontextmanager
async def no_runtime(app):
    yield


def get(user, params=Q1):
    app = create_app(no_runtime)
    app.dependency_overrides[get_current_user] = lambda: user
    with TestClient(app, raise_server_exceptions=False) as client:
        return client.get("/api/v1/insights/overview", params=params)


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        ("admin", {"sales", "finance", "operations", "inventory", "hr"}),
        ("sales", {"sales", "inventory"}),
        ("fin", {"sales", "finance"}),
        ("ops", {"operations", "inventory"}),
        ("cs", {"sales"}),
        ("hr", {"hr"}),
    ],
)
def test_each_role_gets_only_its_sections(role, expected):
    body = get(make_user(role)).json()

    assert {s for s in SECTIONS if body[s] is not None} == expected


def test_a_role_with_no_data_area_is_refused():
    user = replace(make_user("hr"), permissions=frozenset({"knowledge:read"}))

    response = get(user)

    assert response.status_code == 403
    with SessionLocal() as db:
        row = db.scalars(
            select(AuditLog)
            .where(AuditLog.username == user.username, AuditLog.action == "access_denied")
            .order_by(AuditLog.id.desc())
        ).first()
    assert row is not None
    assert "insights" in row.resource


def test_figures_match_the_agents_tools_in_the_users_branches():
    body = get(make_user("admin", branch_scope=KOCHI)).json()
    start, end = date(2017, 1, 1), date(2017, 3, 31)

    sales = sales_service.get_sales_summary(start, end, scope=KOCHI)
    assert body["branches_covered"] == ["Kochi Main Branch"]
    assert body["sales"]["total_revenue"] == pytest.approx(sales["total_revenue"])
    assert body["sales"]["order_count"] == sales["order_count"]
    assert [b["branch_name"] for b in body["sales"]["by_branch"]] == ["Kochi Main Branch"]
    assert sum(m["revenue"] for m in body["sales"]["by_month"]) == pytest.approx(
        sales["total_revenue"]
    )
    assert [m["month"] for m in body["sales"]["by_month"]] == ["2017-01", "2017-02", "2017-03"]

    payroll = hr_service.get_payroll_summary(start, end, scope=KOCHI)
    assert body["hr"]["payroll_gross"] == pytest.approx(payroll["total_gross_salary"])
    assert (
        body["hr"]["employee_count"]
        == hr_service.get_headcount_summary(scope=KOCHI)["employee_count"]
    )


def test_a_smaller_scope_sees_smaller_totals():
    everyone = get(make_user("admin")).json()
    kochi = get(make_user("admin", branch_scope=KOCHI)).json()
    nothing = get(make_user("admin", branch_scope=BranchScope.none())).json()

    for section, key in [
        ("sales", "total_revenue"),
        ("finance", "total_invoiced"),
        ("hr", "employee_count"),
    ]:
        assert 0 < kochi[section][key] < everyone[section][key]
        assert nothing[section][key] == 0
    assert everyone["branches_covered"] == "all branches"
    assert nothing["branches_covered"] == []


@pytest.mark.parametrize(
    ("params", "message"),
    [
        (
            {"start_date": "2017-03-01", "end_date": "2017-01-01"},
            "start_date cannot be after end_date",
        ),
        ({"start_date": "2016-01-01", "end_date": "2018-06-30"}, "at most 24 months"),
    ],
)
def test_bad_periods_are_refused(params, message):
    response = get(make_user("admin"), params)

    assert response.status_code == 400
    assert message in response.json()["error"]["message"]


def test_each_view_is_audited_with_its_sections_and_scope():
    get(make_user("sales", branch_scope=KOCHI))

    with SessionLocal() as db:
        row = db.scalars(
            select(AuditLog)
            .where(
                AuditLog.username == f"{TEST_USER_PREFIX}sales", AuditLog.action == "insights_view"
            )
            .order_by(AuditLog.id.desc())
        ).first()
    assert row.detail["sections"] == ["sales", "inventory"]
    assert row.detail["branch_scope"] == [1]
    assert row.detail["start_date"] == "2017-01-01"


def test_months_are_clipped_to_the_period():
    assert insights_service._months(date(2017, 1, 15), date(2017, 3, 10)) == [
        ("2017-01", date(2017, 1, 15), date(2017, 1, 31)),
        ("2017-02", date(2017, 2, 1), date(2017, 2, 28)),
        ("2017-03", date(2017, 3, 1), date(2017, 3, 10)),
    ]
