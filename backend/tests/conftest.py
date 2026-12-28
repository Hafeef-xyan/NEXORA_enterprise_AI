"""Shared test fixtures.

Unit tests need nothing running. Tests marked `db` use the seeded
PostgreSQL database from .env and are skipped when it is unreachable.
No test calls Ollama, Gemini, Groq or Cohere: the chat end-to-end tests replace the
models with scripted ones.

    pytest                 # everything
    pytest -m "not slow"   # skip the tests that load the RAG models
"""

import os

# Before the app is imported: no SQL echo, no tracing from tests.
os.environ["DEBUG"] = "false"
os.environ["LANGFUSE_ENABLED"] = "false"
# Nor may a test spend a real API's quota, whatever .env says.
os.environ["LLM_PROVIDER"] = "ollama"
os.environ["EMBEDDING_PROVIDER"] = "local"
os.environ["RERANKER_PROVIDER"] = "local"
os.environ["SPEECH_PROVIDER"] = "local"
os.environ["GROQ_API_KEY"] = ""
os.environ["COHERE_API_KEY"] = ""

import pytest
from sqlalchemy import text

from app.auth.branch_access import BranchScope, default_level
from app.auth.context import UserContext
from app.auth.rbac import permissions_for_role

TEST_USER_PREFIX = "pytest-"


def _database_available() -> bool:
    try:
        from app.database.connection import engine

        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False


DATABASE_AVAILABLE = _database_available()


def pytest_collection_modifyitems(config, items):
    if DATABASE_AVAILABLE:
        return
    skip = pytest.mark.skip(reason="database not reachable (DATABASE_URL in .env)")
    for item in items:
        if "db" in item.keywords:
            item.add_marker(skip)


def make_user(
    role: str,
    user_id: str | None = None,
    branch_scope: BranchScope | None = None,
) -> UserContext:
    """A signed-in user with the role's real permissions.

    Sees every branch unless `branch_scope` says otherwise.
    """

    return UserContext(
        user_id=user_id or f"{TEST_USER_PREFIX}{role}",
        role=role,
        permissions=frozenset(permissions_for_role(role)),
        username=f"{TEST_USER_PREFIX}{role}",
        email="",
        department=None,
        branch_id=None,
        access_level=default_level(role),
        branch_scope=branch_scope or BranchScope.all(),
    )


@pytest.fixture
def cleanup_test_rows():
    """Remove conversations and audit rows written by test users."""

    yield
    if not DATABASE_AVAILABLE:
        return
    from app.database.connection import engine

    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM app_chat_feedback WHERE user_id LIKE :p"),
            {"p": f"{TEST_USER_PREFIX}%"},
        )
        conn.execute(
            text("DELETE FROM app_conversations WHERE user_id LIKE :p"),
            {"p": f"{TEST_USER_PREFIX}%"},
        )
        conn.execute(
            text("DELETE FROM app_audit_log WHERE user_id LIKE :p OR username LIKE :p"),
            {"p": f"{TEST_USER_PREFIX}%"},
        )


@pytest.fixture(autouse=True)
def reset_login_throttle():
    """Every TestClient request comes from one IP ("testclient"), so
    failed logins in one test must not throttle the next."""

    from app.auth.throttle import login_throttle, reset_account_throttle, reset_ip_throttle

    login_throttle.reset()
    reset_ip_throttle.reset()
    reset_account_throttle.reset()
    yield
    login_throttle.reset()
    reset_ip_throttle.reset()
    reset_account_throttle.reset()
