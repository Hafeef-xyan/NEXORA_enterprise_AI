"""Admin API: finding a chat turn's audit trail, and the raw table
browser's equality filters."""

import json
from contextlib import asynccontextmanager
from datetime import date, datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Boolean, Column, Date, DateTime, Integer, Numeric, String

from app.api.deps import get_current_user
from app.main import create_app
from app.services import audit_service
from app.services.database_service import coerce_filter_value
from tests.conftest import make_user


@asynccontextmanager
async def no_runtime(app):
    yield


@pytest.fixture
def admin_client():
    app = create_app(no_runtime)
    app.dependency_overrides[get_current_user] = lambda: make_user("admin")
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


# --- Filter values take the column's type ------------------------------------


@pytest.mark.parametrize(
    ("column", "value", "expected"),
    [
        (Column("id", Integer), "5", 5),
        (Column("id", Integer), 5.0, 5),
        (Column("order_date", Date), "2016-08-25", date(2016, 8, 25)),
        (Column("created_at", DateTime), "2016-08-25T10:30:00", datetime(2016, 8, 25, 10, 30)),  # noqa: DTZ001 (naive column)
        (Column("total_amount", Numeric), 11794, Decimal("11794")),
        (Column("active", Boolean), "true", True),
        (Column("status", String), 5, "5"),
        # Equality with null stays "IS NULL".
        (Column("status", String), None, None),
    ],
)
def test_filter_values_take_the_column_type(column, value, expected):
    assert coerce_filter_value(column, value) == expected


@pytest.mark.parametrize(
    ("column", "value", "message"),
    [
        (Column("id", Integer), "five", "id must be a whole number"),
        (Column("id", Integer), 5.5, "id must be a whole number"),
        (Column("order_date", Date), "25/08/2016", r"order_date must be a date \(YYYY-MM-DD\)"),
        (Column("active", Boolean), "yes", "active must be true or false"),
        (Column("status", String), True, "status must be text"),
        (Column("status", String), {"in": ["a"]}, "status must be text"),
    ],
)
def test_unconvertible_filter_values_are_the_callers_error(column, value, message):
    with pytest.raises(ValueError, match=message):
        coerce_filter_value(column, value)


@pytest.mark.db
def test_data_filters_match_dates_and_numbers_sent_as_text(admin_client, cleanup_test_rows):
    first = admin_client.get("/api/v1/data/sales_orders", params={"limit": 1}).json()["data"][0]

    by_date = admin_client.get(
        "/api/v1/data/sales_orders",
        params={"filters": json.dumps({"order_date": first["order_date"]}), "limit": 5},
    )
    assert by_date.status_code == 200
    assert {row["order_date"] for row in by_date.json()["data"]} == {first["order_date"]}

    by_id = admin_client.get(
        "/api/v1/data/sales_orders",
        params={"filters": json.dumps({"id": str(first["id"])})},
    )
    assert by_id.status_code == 200
    assert [row["id"] for row in by_id.json()["data"]] == [first["id"]]

    # Before: a 500 "Unable to retrieve database records".
    bad = admin_client.get(
        "/api/v1/data/sales_orders",
        params={"filters": json.dumps({"order_date": "someday"})},
    )
    assert bad.status_code == 400
    assert bad.json()["error"]["message"] == (
        "Filter value for order_date must be a date (YYYY-MM-DD)"
    )


# --- A chat turn's audit trail ------------------------------------------------


@pytest.mark.db
def test_audit_filters_by_request_and_resource(admin_client, cleanup_test_rows):
    user = make_user("sales")
    turn = {"request_id": "pytest-turn-1"}
    audit_service.record_event(
        "knowledge_search", "success", user=user, resource="pytest-conversation-1", detail=turn
    )
    audit_service.record_event(
        "chat", "success", user=user, resource="pytest-conversation-1", detail=turn
    )
    audit_service.record_event(
        "chat",
        "success",
        user=user,
        resource="pytest-conversation-2",
        detail={"request_id": "pytest-turn-2"},
    )

    same_request = admin_client.get(
        "/api/v1/admin/audit", params={"request_id": "pytest-turn-1"}
    ).json()
    assert [event["action"] for event in same_request] == ["chat", "knowledge_search"]

    conversation = admin_client.get(
        "/api/v1/admin/audit", params={"resource": "pytest-conversation-2"}
    ).json()
    assert [event["detail"]["request_id"] for event in conversation] == ["pytest-turn-2"]

    # Filters combine.
    none = admin_client.get(
        "/api/v1/admin/audit",
        params={"resource": "pytest-conversation-2", "request_id": "pytest-turn-1"},
    ).json()
    assert none == []
