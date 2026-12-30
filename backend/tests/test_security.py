"""Authentication, RBAC and access-control rules (no database needed)."""

from datetime import UTC, datetime

import jwt
import pytest

from app.agents.mcp_tools import _limit_tool_output, _mask_pii
from app.agents.supervisor import apply_access_control
from app.auth import rbac
from app.auth.security import (
    TokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    validate_new_password,
    verify_password,
)
from app.core.config import settings
from app.mcp.policy import PII_MASK
from app.rag.access import access_for_category, retrieval_filter

CHANGED_AT = datetime(2026, 1, 1, tzinfo=UTC)


# --- Passwords ---------------------------------------------------------------


def test_password_hash_round_trip():
    hashed = hash_password("correct horse battery")
    assert verify_password("correct horse battery", hashed)
    assert not verify_password("wrong horse battery", hashed)


def test_verify_password_without_hash_is_false():
    assert not verify_password("anything at all", None)


@pytest.mark.parametrize("password", ["short", " leading-space-pass", "trailing-space-pass "])
def test_weak_passwords_rejected(password):
    with pytest.raises(ValueError):
        validate_new_password(password)


# --- Tokens ------------------------------------------------------------------


def test_token_round_trip():
    token, expires_in = create_access_token("42", CHANGED_AT, "session-1")
    claims = decode_access_token(token)
    assert claims["sub"] == "42"
    assert expires_in == settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60


def test_tampered_token_rejected():
    token, _ = create_access_token("42", CHANGED_AT, "session-1")
    header, payload, signature = token.split(".")
    forged = f"{header}.{payload}.{signature[:-2]}AA"
    with pytest.raises(TokenError):
        decode_access_token(forged)


def test_token_with_wrong_key_or_audience_rejected():
    claims = decode_access_token(create_access_token("42", CHANGED_AT, "session-1")[0])

    other_key = jwt.encode(claims, "x" * 48, algorithm=settings.JWT_ALGORITHM)
    with pytest.raises(TokenError):
        decode_access_token(other_key)

    wrong_audience = jwt.encode(
        {**claims, "aud": "someone-else"},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(TokenError):
        decode_access_token(wrong_audience)


def test_expired_token_rejected():
    claims = decode_access_token(create_access_token("42", CHANGED_AT, "session-1")[0])
    expired = jwt.encode(
        {**claims, "exp": 1_000_000_000},
        settings.JWT_SECRET_KEY,
        algorithm=settings.JWT_ALGORITHM,
    )
    with pytest.raises(TokenError):
        decode_access_token(expired)


def test_unsigned_token_rejected():
    claims = decode_access_token(create_access_token("42", CHANGED_AT, "session-1")[0])
    unsigned = jwt.encode(claims, None, algorithm="none")
    with pytest.raises(TokenError):
        decode_access_token(unsigned)


# --- Roles -------------------------------------------------------------------


def test_admin_has_every_permission():
    # Everything but the employee records: those are HR's alone.
    assert rbac.permissions_for_role("admin") == rbac.ALL_PERMISSIONS - {
        rbac.EMPLOYEES_MANAGE,
        rbac.SALES_RECORD,
        rbac.SALES_REFUND,
    }
    # Whoever sells can't also send the money back.
    refunders = {r for r, p in rbac.ROLE_PERMISSIONS.items() if rbac.SALES_REFUND in p}
    assert refunders == {"fin"}
    holders = {r for r, p in rbac.ROLE_PERMISSIONS.items() if rbac.EMPLOYEES_MANAGE in p}
    assert holders == {"hr"}
    assert rbac.permissions_for_role(rbac.NO_ROLE) == frozenset()


def test_hr_reads_people_data_and_documents_only():
    assert rbac.permissions_for_role("hr") == {
        rbac.HR_READ,
        rbac.EMPLOYEES_MANAGE,
        rbac.KNOWLEDGE_READ,
    }


def test_only_hr_and_admin_read_people_data():
    """Payroll and salaries: no other role gets hr:read."""

    readers = {
        role for role in rbac.ROLE_PERMISSIONS if rbac.HR_READ in rbac.permissions_for_role(role)
    }
    assert readers == {"hr", "admin"}


def test_unknown_role_has_no_permissions():
    assert not rbac.permissions_for_role("intern")


def test_only_admin_reads_raw_data_and_audit():
    for role in rbac.ROLE_PERMISSIONS:
        permissions = set(rbac.permissions_for_role(role))
        if role != "admin":
            assert rbac.DATA_READ not in permissions
            assert rbac.AUDIT_READ not in permissions


# --- Supervisor plan filtering -----------------------------------------------


def _plan(agents, strategy, order=None):
    return {
        "kind": "dispatch",
        "agents": agents,
        "strategy": strategy,
        "order": order or [],
        "tasks": {agent: f"task for {agent}" for agent in agents},
    }


def test_allowed_plan_unchanged():
    plan = _plan(["sales"], "single")
    assert apply_access_control(plan, [rbac.SALES_READ]) == (plan, [])


def test_parallel_plan_keeps_allowed_agents():
    plan, denied = apply_access_control(
        _plan(["sales", "finance"], "parallel"),
        [rbac.SALES_READ],
    )
    assert denied == ["finance"]
    assert plan["agents"] == ["sales"]
    assert plan["strategy"] == "single"
    assert set(plan["tasks"]) == {"sales"}


def test_sequential_plan_stops_at_first_denied_step():
    plan, denied = apply_access_control(
        _plan(["finance", "sales"], "sequential", ["finance", "sales"]),
        [rbac.SALES_READ],
    )
    # sales may depend on finance's result, so it must not run alone.
    assert plan is None
    assert denied == ["finance"]


def test_fully_denied_plan_is_none():
    plan, denied = apply_access_control(_plan(["finance"], "single"), [rbac.KNOWLEDGE_READ])
    assert plan is None
    assert denied == ["finance"]


# --- Document access ---------------------------------------------------------


def test_document_categories_map_to_permissions():
    assert access_for_category("finance").required_permission == rbac.FINANCE_READ
    assert access_for_category("hr").required_permission == rbac.KNOWLEDGE_READ
    # Unknown folders are restricted, not public.
    assert access_for_category("board_minutes").required_permission == rbac.KNOWLEDGE_RESTRICTED


def test_retrieval_filter_fails_closed():
    assert retrieval_filter([]) is None
    assert retrieval_filter([rbac.KNOWLEDGE_READ]) == {
        "required_permission": {"$in": [rbac.KNOWLEDGE_READ]}
    }


# --- Tool output guards ------------------------------------------------------


def test_pii_masked_at_any_depth():
    result = {
        "customer": {"name": "Asha", "email": "asha@example.com", "phone": "999"},
        "orders": [{"id": 1, "contact_mobile": "888"}],
        "empty_email": "",
    }
    masked = _mask_pii(result)
    assert masked["customer"] == {"name": "Asha", "email": PII_MASK, "phone": PII_MASK}
    assert masked["orders"][0]["contact_mobile"] == PII_MASK
    assert masked["empty_email"] == ""


def test_large_tool_output_truncated():
    rows = [{"id": index, "name": "x" * 50} for index in range(2000)]
    limited = _limit_tool_output(rows)
    assert isinstance(limited, str)
    assert len(limited) < settings.TOOL_OUTPUT_MAX_CHARS + 500
    assert "[TRUNCATED" in limited


def test_small_tool_output_unchanged():
    rows = [{"id": 1}]
    assert _limit_tool_output(rows) is rows


def test_denial_names_each_area_the_way_people_say_it():
    from app.agents.supervisor import access_denied_message, denied_domains_text

    assert denied_domains_text(["sales", "hr"]) == "sales and HR"
    assert access_denied_message(["hr"]).startswith("You don't have access to HR data,")
    assert "company document data" in access_denied_message(["knowledge"])
