"""Usage of the assistant, counted exactly from the audit log.

The admin Usage screen used to read up to 2,000 events of each kind
and count them in the browser, so a busy range came out partial. This
counts every event in the database instead and returns only the
figures.

Days are the viewer's local days: the screen sends its time zone, and
each event falls on the day its time has there. A turn's agents, their
statuses and its duration come from the "chat" event's detail, the
same fields the screen counted before.
"""

from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text

from app.database.connection import SessionLocal
from app.database.models import AuditLog
from app.services import audit_service

# Every agent the supervisor can run, in the screen's order. A test
# keeps this equal to the supervisor's own list.
AGENTS = ("sales", "finance", "operations", "inventory", "hr", "knowledge")

# The longest range one summary covers. The screen asks for 7, 30 or
# 90 days; a year leaves room without letting one call scan everything.
MAX_DAYS = 366

# Every chat turn in the range, with its local day, its known agents
# (each once) and its duration when the event recorded one. Events
# written by older code may lack a field; they count, without it.
_TURNS = """
WITH raw AS (
    SELECT
        id,
        status,
        role,
        (created_at AT TIME ZONE :tz)::date AS day,
        CASE WHEN jsonb_typeof(detail -> 'agents') = 'array'
             THEN detail -> 'agents' ELSE '[]'::jsonb END AS agents,
        CASE WHEN jsonb_typeof(detail -> 'agent_status') = 'object'
             THEN detail -> 'agent_status' ELSE '{}'::jsonb END AS agent_status,
        CASE WHEN jsonb_typeof(detail -> 'duration_ms') = 'number'
             THEN (detail ->> 'duration_ms')::double precision END AS duration_ms
    FROM app_audit_log
    WHERE action = 'chat' AND created_at >= :since AND created_at < :until
),
turns AS (
    SELECT
        raw.*,
        ARRAY(
            SELECT DISTINCT value
            FROM jsonb_array_elements_text(raw.agents)
            WHERE value = ANY(:agents)
            ORDER BY value
        ) AS known_agents
    FROM raw
)
"""

# Median, 90th percentile and slowest, by nearest rank: the value at
# position ceil(share * count), as the screen worked them out before.
_DURATIONS = """
    count(duration_ms) AS timed,
    percentile_disc(0.5) WITHIN GROUP (ORDER BY duration_ms) AS median_ms,
    percentile_disc(0.9) WITHIN GROUP (ORDER BY duration_ms) AS p90_ms,
    max(duration_ms) AS slowest_ms
"""


class UsagePeriodError(ValueError):
    """The range or the time zone can't be summarized."""


def time_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise UsagePeriodError(f"Unknown time zone '{name}'.") from exc


def validate_range(start: date, end: date) -> None:
    if start > end:
        raise UsagePeriodError("start_date cannot be after end_date.")
    if (end - start).days + 1 > MAX_DAYS:
        raise UsagePeriodError(f"Choose a range of at most {MAX_DAYS} days.")


def _durations(row: Any) -> dict[str, float | int] | None:
    if not row or not row.timed:
        return None
    return {
        "count": row.timed,
        "median_ms": row.median_ms,
        "p90_ms": row.p90_ms,
        "slowest_ms": row.slowest_ms,
    }


def summary(start: date, end: date, tz_name: str) -> dict[str, Any]:
    """Every figure the Usage screen shows, for local days start..end."""

    validate_range(start, end)
    tz = time_zone(tz_name)
    since = datetime.combine(start, time(), tz)
    until = datetime.combine(end + timedelta(days=1), time(), tz)
    params = {"tz": tz.key, "since": since, "until": until, "agents": list(AGENTS)}

    with SessionLocal() as db:

        def run(sql: str):
            return db.execute(text(_TURNS + sql), params)

        totals = run(
            f"""
            SELECT
                count(*) AS turns,
                count(*) FILTER (WHERE status NOT IN ('failure', 'denied')) AS answered,
                count(*) FILTER (WHERE status = 'failure') AS failed,
                count(*) FILTER (WHERE status = 'denied') AS refused,
                count(*) FILTER (WHERE cardinality(known_agents) = 0) AS no_agent,
                {_DURATIONS}
            FROM turns
            """
        ).one()

        multi = run(
            f"""
            SELECT count(*) AS turns, {_DURATIONS}
            FROM turns WHERE cardinality(known_agents) > 1
            """
        ).one()

        days = {
            row.day: {
                "day": row.day,
                "turns": row.turns,
                "answered": row.answered,
                "problems": row.problems,
                "agent_runs": {},
            }
            for row in run(
                """
                SELECT
                    day,
                    count(*) AS turns,
                    count(*) FILTER (WHERE status NOT IN ('failure', 'denied')) AS answered,
                    count(*) FILTER (WHERE status IN ('failure', 'denied')) AS problems
                FROM turns GROUP BY day ORDER BY day
                """
            )
        }

        runs: dict[str, dict[str, int]] = {agent: {"runs": 0, "failed": 0} for agent in AGENTS}
        for row in run(
            """
            SELECT day, agent, count(*) AS runs,
                   count(*) FILTER (WHERE agent_status ->> agent = 'failed') AS failed
            FROM turns CROSS JOIN LATERAL unnest(known_agents) AS agent
            GROUP BY day, agent
            """
        ):
            days[row.day]["agent_runs"][row.agent] = row.runs
            runs[row.agent]["runs"] += row.runs
            runs[row.agent]["failed"] += row.failed

        solo = {
            row.agent: _durations(row)
            for row in run(
                f"""
                SELECT known_agents[1] AS agent, {_DURATIONS}
                FROM turns WHERE cardinality(known_agents) = 1
                GROUP BY known_agents[1]
                """
            )
        }

        roles = [
            {"role": row.role, "turns": row.turns}
            for row in run(
                """
                SELECT role, count(*) AS turns FROM turns
                GROUP BY role ORDER BY count(*) DESC, role
                """
            )
        ]

        slowest_id = run(
            """
            SELECT id FROM turns WHERE duration_ms IS NOT NULL
            ORDER BY duration_ms DESC, id DESC LIMIT 1
            """
        ).scalar()
        slowest = db.get(AuditLog, slowest_id) if slowest_id is not None else None

        events: dict[str, int] = {
            row.action: int(row.events)
            for row in db.execute(
                text(
                    """
                    SELECT action, count(*) AS events FROM app_audit_log
                    WHERE action IN ('access_denied', 'prompt_injection_suspected')
                      AND created_at >= :since AND created_at < :until
                    GROUP BY action
                    """
                ),
                params,
            ).all()
        }

        # A rating counts in the range it was given or last changed in,
        # as the ratings list filters it.
        ratings = db.execute(
            text(
                """
                SELECT count(*) FILTER (WHERE rating > 0) AS helpful,
                       count(*) FILTER (WHERE rating < 0) AS not_helpful
                FROM app_chat_feedback
                WHERE updated_at >= :since AND updated_at < :until
                """
            ),
            params,
        ).one()

        return {
            "start_date": start,
            "end_date": end,
            "time_zone": tz.key,
            "turns": totals.turns,
            "answered": totals.answered,
            "failed": totals.failed,
            "refused": totals.refused,
            "no_agent": totals.no_agent,
            "time": _durations(totals),
            "slowest": audit_service.event_dict(slowest) if slowest else None,
            "days": list(days.values()),
            "agents": [
                {
                    "agent": agent,
                    "runs": runs[agent]["runs"],
                    "failed_runs": runs[agent]["failed"],
                    "time": solo.get(agent),
                }
                for agent in AGENTS
            ],
            "multi_agent": {"turns": multi.turns, "time": _durations(multi)},
            "roles": roles,
            "helpful": ratings.helpful,
            "not_helpful": ratings.not_helpful,
            "denials": events.get("access_denied", 0),
            "injections": events.get("prompt_injection_suspected", 0),
        }
