"""GET /admin/usage/summary: the Usage screen's figures, counted exactly.

Every row here is dated in 2031, a window no real activity reaches, so
the counts are exact whatever else the audit log holds.
"""

import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.api.deps import get_current_user
from app.auth.branch_access import BranchScope
from app.database.connection import engine
from app.main import create_app
from app.orchestration.supervisor_graph import DOMAIN_NAMES
from app.services import usage_service
from tests.conftest import TEST_USER_PREFIX, make_user

pytestmark = [pytest.mark.db, pytest.mark.usefixtures("cleanup_test_rows")]

USER = f"{TEST_USER_PREFIX}usage"


@asynccontextmanager
async def no_runtime(app):
    yield


def client_as(user):
    app = create_app(no_runtime)
    app.dependency_overrides[get_current_user] = lambda: user
    return TestClient(app, raise_server_exceptions=False)


def get(params, user=None):
    with client_as(user or make_user("admin")) as client:
        return client.get("/api/v1/admin/usage/summary", params=params)


def at(text_time: str) -> datetime:
    return datetime.fromisoformat(text_time).replace(tzinfo=timezone.utc)


def add_events(*events):
    """Audit rows: (time, action, status, role, detail)."""

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO app_audit_log
                    (created_at, user_id, username, role, action, resource, status, detail)
                VALUES (:at, :user, :user, :role, :action, 'conv', :status, CAST(:detail AS jsonb))
                """
            ),
            [
                {
                    "at": when,
                    "user": USER,
                    "role": role,
                    "action": action,
                    "status": status,
                    "detail": json.dumps(detail),
                }
                for when, action, status, role, detail in events
            ],
        )


def turn(when, agents=(), status="success", role="sales", duration=None, failed=()):
    detail = {
        "agents": list(agents),
        "agent_status": {agent: "failed" if agent in failed else "done" for agent in agents},
    }
    if duration is not None:
        detail["duration_ms"] = duration
    return (at(when), "chat", status, role, detail)


def add_rating(updated: str, rating: int):
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                INSERT INTO app_chat_feedback
                    (conversation_id, message_id, user_id, rating, question, answer,
                     created_at, updated_at)
                VALUES (:conv, :message, :user, :rating, 'q', 'a', :at, :at)
                """
            ),
            {
                "conv": str(uuid4()),
                "message": str(uuid4()),
                "user": USER,
                "rating": rating,
                "at": at(updated),
            },
        )


MARCH = {"start_date": "2031-03-01", "end_date": "2031-03-07", "time_zone": "UTC"}


def test_counts_every_event_past_the_old_2000_cap():
    add_events(*[turn("2031-03-02T10:00:00", ["sales"], duration=1000) for _ in range(2100)])

    body = get(MARCH).json()

    assert body["turns"] == 2100
    assert body["agents"][0] == {
        "agent": "sales",
        "runs": 2100,
        "failed_runs": 0,
        "time": {"count": 2100, "median_ms": 1000, "p90_ms": 1000, "slowest_ms": 1000},
    }


def test_outcomes_and_days():
    add_events(
        turn("2031-03-01T09:00:00", ["sales"]),
        turn("2031-03-01T09:05:00", status="denied"),
        turn("2031-03-03T12:00:00", ["finance"], status="failure", failed=["finance"]),
        turn("2031-03-03T12:30:00", ["finance", "sales"]),
        # Outside the range on both sides.
        turn("2031-02-28T23:59:59"),
        turn("2031-03-08T00:00:00"),
    )

    body = get(MARCH).json()

    assert (body["turns"], body["answered"], body["failed"], body["refused"]) == (4, 2, 1, 1)
    assert body["no_agent"] == 1
    assert body["days"] == [
        {"day": "2031-03-01", "turns": 2, "answered": 1, "problems": 1, "agent_runs": {"sales": 1}},
        {
            "day": "2031-03-03",
            "turns": 2,
            "answered": 1,
            "problems": 1,
            "agent_runs": {"finance": 2, "sales": 1},
        },
    ]
    finance = next(agent for agent in body["agents"] if agent["agent"] == "finance")
    assert (finance["runs"], finance["failed_runs"]) == (2, 1)


def test_days_are_the_viewers_local_days():
    # 20:00 UTC is 01:30 the next morning in India.
    add_events(turn("2031-03-04T20:00:00", ["sales"]))

    utc = get({**MARCH, "time_zone": "UTC"}).json()
    india = get({**MARCH, "time_zone": "Asia/Kolkata"}).json()

    assert [day["day"] for day in utc["days"]] == ["2031-03-04"]
    assert [day["day"] for day in india["days"]] == ["2031-03-05"]
    # And the range's edges move with the zone: the first Indian day
    # starts at 18:30 UTC the evening before.
    add_events(turn("2031-02-28T19:00:00", ["sales"]))
    assert get({**MARCH, "time_zone": "Asia/Kolkata"}).json()["turns"] == 2
    assert get(MARCH).json()["turns"] == 1


def test_times_by_nearest_rank_for_whole_turns_single_agents_and_groups():
    durations = [100, 200, 300, 400, 500, 600, 700, 800, 900, 1000]
    add_events(
        *[turn("2031-03-02T10:00:00", ["knowledge"], duration=ms) for ms in durations],
        turn("2031-03-02T11:00:00", ["sales", "inventory"], duration=5000),
        # Duplicated and unknown agents: each known agent counts once.
        turn("2031-03-02T11:30:00", ["sales", "sales", "weather"], duration=50),
        # Older events without a duration still count as turns.
        turn("2031-03-02T12:00:00", ["sales"]),
    )

    body = get(MARCH).json()

    knowledge = next(agent for agent in body["agents"] if agent["agent"] == "knowledge")
    assert knowledge["time"] == {"count": 10, "median_ms": 500, "p90_ms": 900, "slowest_ms": 1000}
    sales = next(agent for agent in body["agents"] if agent["agent"] == "sales")
    assert sales["runs"] == 3
    assert sales["time"] == {"count": 1, "median_ms": 50, "p90_ms": 50, "slowest_ms": 50}
    assert body["multi_agent"] == {
        "turns": 1,
        "time": {"count": 1, "median_ms": 5000, "p90_ms": 5000, "slowest_ms": 5000},
    }
    assert body["time"]["count"] == 12
    assert body["slowest"]["detail"]["duration_ms"] == 5000
    assert body["slowest"]["action"] == "chat"


def test_roles_ratings_denials_and_injections():
    add_events(
        turn("2031-03-02T10:00:00", role="sales"),
        turn("2031-03-02T10:00:00", role="sales"),
        turn("2031-03-02T10:00:00", role="hr"),
        (at("2031-03-02T10:00:00"), "access_denied", "denied", "sales", {}),
        (at("2031-03-02T10:00:00"), "prompt_injection_suspected", "denied", "sales", {}),
        (at("2031-03-09T10:00:00"), "access_denied", "denied", "sales", {}),
    )
    add_rating("2031-03-02T10:00:00", 1)
    add_rating("2031-03-03T10:00:00", -1)
    add_rating("2031-03-04T10:00:00", -1)
    add_rating("2031-02-20T10:00:00", 1)

    body = get(MARCH).json()

    assert body["roles"] == [{"role": "sales", "turns": 2}, {"role": "hr", "turns": 1}]
    assert (body["helpful"], body["not_helpful"]) == (1, 2)
    assert (body["denials"], body["injections"]) == (1, 1)


def test_an_empty_range_is_all_zeros():
    body = get(MARCH).json()

    assert body["turns"] == 0
    assert body["days"] == []
    assert body["time"] is None
    assert body["slowest"] is None
    assert [agent["agent"] for agent in body["agents"]] == list(usage_service.AGENTS)


@pytest.mark.parametrize(
    ("params", "message"),
    [
        ({**MARCH, "start_date": "2031-03-08"}, "start_date cannot be after end_date"),
        ({**MARCH, "start_date": "2030-01-01"}, "at most 366 days"),
        ({**MARCH, "time_zone": "Mars/Olympus"}, "Unknown time zone 'Mars/Olympus'"),
    ],
)
def test_bad_ranges_are_refused(params, message):
    response = get(params)

    assert response.status_code == 400
    assert message in response.json()["error"]["message"]


@pytest.mark.parametrize(
    "user",
    [make_user("sales"), make_user("admin", branch_scope=BranchScope.only([1]))],
    ids=["no audit:read", "not every branch"],
)
def test_only_admins_who_see_every_branch(user):
    assert get(MARCH, user).status_code == 403


def test_the_agent_list_is_the_supervisors():
    assert set(usage_service.AGENTS) == DOMAIN_NAMES
