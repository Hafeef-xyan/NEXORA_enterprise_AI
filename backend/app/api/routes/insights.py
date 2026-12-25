import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from starlette.concurrency import run_in_threadpool

from app.api.deps import client_ip, get_current_user
from app.api.schemas.insights import Alerts, Briefing, InsightsOverview
from app.auth.context import UserContext
from app.auth.rbac import domain_permission
from app.services import alerts_service, audit_service, briefing_service, insights_service

logger = logging.getLogger(__name__)

# The areas with dashboard figures; knowledge (documents) has none.
DATA_DOMAINS = ("sales", "finance", "operations", "inventory", "hr")

router = APIRouter(prefix="/insights", tags=["Insights"])


def require_any_data_domain(
    request: Request,
    user: UserContext = Depends(get_current_user),
) -> UserContext:
    """At least one business data area; the response holds only those."""

    if not any(user.has(domain_permission(d)) for d in DATA_DOMAINS):
        audit_service.record_event(
            action="access_denied",
            status=audit_service.DENIED,
            user=user,
            resource=f"{request.method} {request.url.path}",
            detail={
                "required_permission": "any of "
                + ", ".join(domain_permission(d) for d in DATA_DOMAINS)
            },
            ip_address=client_ip(request),
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have permission to access this resource.",
        )
    return user


@router.get("/overview", response_model=InsightsOverview)
async def insights_overview(
    request: Request,
    start_date: date = Query(..., description="First day, YYYY-MM-DD"),
    end_date: date = Query(..., description="Last day, YYYY-MM-DD"),
    user: UserContext = Depends(require_any_data_domain),
) -> InsightsOverview:
    """Figures for one period, for every area the caller's role can read,
    limited in the SQL to the caller's branches (app/auth/branch_access.py)."""

    try:
        insights_service.validate_period(start_date, end_date)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    result = await run_in_threadpool(
        insights_service.overview, user, start_date, end_date, scope=user.branch_scope
    )
    sections = [d for d in DATA_DOMAINS if result[d] is not None]
    await run_in_threadpool(
        audit_service.record_event,
        action="insights_view",
        status=audit_service.SUCCESS,
        user=user,
        resource="insights/overview",
        detail={
            "start_date": result["start_date"],
            "end_date": result["end_date"],
            "sections": sections,
            "branch_scope": user.branch_scope.to_claim(),
        },
        ip_address=client_ip(request),
    )
    return InsightsOverview(**result)


@router.get("/briefing", response_model=Briefing)
async def daily_briefing(
    request: Request,
    user: UserContext = Depends(require_any_data_domain),
) -> Briefing:
    """The daily briefing: a few figures for each area the caller's role
    can read, limited to their branches. No model is involved."""

    result = await run_in_threadpool(briefing_service.briefing, user, scope=user.branch_scope)
    await run_in_threadpool(
        audit_service.record_event,
        action="insights_view",
        status=audit_service.SUCCESS,
        user=user,
        resource="insights/briefing",
        detail={
            "start_date": result["start_date"],
            "end_date": result["as_of"],
            "sections": result["areas"],
            "branch_scope": user.branch_scope.to_claim(),
        },
        ip_address=client_ip(request),
    )
    return Briefing(**result)


@router.get("/alerts", response_model=Alerts)
async def alerts(
    request: Request,
    low_stock_units: int = Query(default=50, ge=1, le=1000),
    user: UserContext = Depends(require_any_data_domain),
) -> Alerts:
    """What needs attention now, by fixed rules for the areas the
    caller's role can read, limited to their branches."""

    result = await run_in_threadpool(
        alerts_service.alerts,
        user,
        scope=user.branch_scope,
        low_stock_units=low_stock_units,
    )
    await run_in_threadpool(
        audit_service.record_event,
        action="insights_view",
        status=audit_service.SUCCESS,
        user=user,
        resource="insights/alerts",
        detail={
            "as_of": result["as_of"].isoformat(),
            "rules": result["rules"],
            "found": {alert["rule"]: alert["count"] for alert in result["alerts"]},
            "branch_scope": user.branch_scope.to_claim(),
        },
        ip_address=client_ip(request),
    )
    return Alerts(**result)
