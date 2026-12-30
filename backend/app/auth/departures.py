"""People who have left the company, and when their access ends.

HR records a last working day (app/services/employee_service.py). From
the day after, or at once when HR ends access early, the person cannot
sign in, use a session or a link, or be invited or enabled. This is
worked out from the record each time instead of by a scheduled job, so
nothing has to run at midnight for access to end.

Days are the company's calendar days (BUSINESS_TIMEZONE), read from the
database clock.
"""

from datetime import date
from typing import Any

from sqlalchemy import text

from app.core.config import settings

# For queries that join app_employee_departures as `dep`; needs the
# parameter business_tz. NULL-safe: no record means still here.
ACCESS_ENDED_SQL = (
    "COALESCE(dep.access_ended_at IS NOT NULL"
    " OR (now() AT TIME ZONE :business_tz)::date > dep.last_day, FALSE)"
)

# For queries on `u` (users) that want only people who still work here.
STILL_HERE_SQL = (
    "NOT EXISTS (SELECT 1 FROM app_employee_departures dep"
    " WHERE dep.user_id = u.id AND (now() AT TIME ZONE :business_tz)::date > dep.last_day)"
)


def tz_param() -> dict[str, str]:
    return {"business_tz": settings.BUSINESS_TIMEZONE}


def today(db: Any) -> date:
    """The company's current calendar day."""

    return db.execute(text("SELECT (now() AT TIME ZONE :business_tz)::date"), tz_param()).scalar()


def access_ended(db: Any, user_id: int) -> bool:
    """True when the person has left and may no longer use NEXORA."""

    return bool(
        db.execute(
            text(
                f"SELECT {ACCESS_ENDED_SQL} FROM app_employee_departures dep"  # noqa: S608
                " WHERE dep.user_id = :user_id"
            ),
            {"user_id": user_id, **tz_param()},
        ).scalar()
    )
