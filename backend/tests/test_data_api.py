"""Raw table browser: every read is audited, refused ones too; internal
tables stay hidden; the audit log's admin filters are indexed."""

from contextlib import asynccontextmanager

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.dialects import postgresql

from app.api.deps import get_current_user
from app.api.routes import data as data_routes
from app.database.connection import SessionLocal, engine
from app.database.models import AuditLog
from app.database.tables import tables
from app.main import create_app
from app.services.database_service import get_available_tables
from tests.conftest import make_user

ADMIN = make_user("admin")


@asynccontextmanager
async def no_runtime(app):
    yield


@pytest.fixture
def admin_client():
    app = create_app(no_runtime)
    app.dependency_overrides[get_current_user] = lambda: ADMIN
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


def latest_read() -> dict:
    """The newest table read the test admin made, as stored."""

    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT status, resource, detail FROM app_audit_log "
                "WHERE user_id = :user AND action = 'data_read' "
                "ORDER BY id DESC LIMIT 1"
            ),
            {"user": ADMIN.user_id},
        ).one()
    return {"status": row.status, "resource": row.resource, "detail": row.detail}


# --- Every read is audited --------------------------------------------------


@pytest.mark.db
def test_successful_read_is_audited(admin_client, cleanup_test_rows):
    response = admin_client.get("/api/v1/data/sales_orders?limit=2&columns=id,status")

    assert response.status_code == 200
    event = latest_read()
    assert event["status"] == "success"
    assert event["resource"] == "sales_orders"
    assert event["detail"]["columns"] == ["id", "status"]
    assert event["detail"]["rows"] == 2
    assert "error" not in event["detail"]


@pytest.mark.db
@pytest.mark.parametrize(
    ("path", "error", "filters"),
    [
        # A hidden table: someone probing for the credentials table.
        ("/api/v1/data/app_user_credentials", "Table does not exist", None),
        ("/api/v1/data/users?columns=password_hash", "Invalid or restricted columns", None),
        ("/api/v1/data/sales_orders?filters={bad", "Expecting property name", "{bad"),
        ("/api/v1/data/sales_orders?filters=[1]", "Filters must be a JSON object", [1]),
    ],
)
def test_refused_read_is_audited(admin_client, cleanup_test_rows, path, error, filters):
    response = admin_client.get(path)

    assert response.status_code == 400
    event = latest_read()
    assert event["status"] == "failure"
    assert event["resource"] == path.split("/")[-1].split("?")[0]
    assert event["detail"]["error"].startswith(error)
    # Invalid JSON is kept as sent, so the log shows what was tried.
    assert event["detail"]["filters"] == filters
    assert "rows" not in event["detail"]


@pytest.mark.db
def test_failed_read_is_audited_without_internal_error(
    admin_client, cleanup_test_rows, monkeypatch
):
    def broken(**kwargs):
        raise RuntimeError("connection to 10.0.0.5 refused")

    monkeypatch.setattr(data_routes, "get_table_records", broken)

    response = admin_client.get("/api/v1/data/sales_orders")

    assert response.status_code == 500
    event = latest_read()
    assert event["status"] == "failure"
    assert event["detail"]["error"] == "Unable to retrieve database records"
    assert "10.0.0.5" not in str(event["detail"])


@pytest.mark.db
def test_long_table_name_is_audited_shortened(admin_client, cleanup_test_rows):
    response = admin_client.get("/api/v1/data/" + "x" * 300)

    assert response.status_code == 400
    event = latest_read()
    # The resource column holds 255 characters; a longer name would
    # make the audit insert itself fail, and the read go unrecorded.
    assert event["resource"] == "x" * 255


# --- Internal tables stay hidden --------------------------------------------


@pytest.mark.db
def test_alembic_version_is_hidden(admin_client, cleanup_test_rows):
    assert "alembic_version" in tables
    assert "alembic_version" not in get_available_tables()

    listed = admin_client.get("/api/v1/data/tables").json()["tables"]
    assert "alembic_version" not in listed

    response = admin_client.get("/api/v1/data/alembic_version")
    assert response.status_code == 400
    assert latest_read()["status"] == "failure"


# --- The audit log's admin filters are indexed ------------------------------


@pytest.mark.db
@pytest.mark.parametrize(
    ("condition", "index"),
    [
        # The same expressions audit_service.list_events filters with.
        (AuditLog.detail["request_id"].astext == "r", "ix_app_audit_log_request_id"),
        (AuditLog.resource == "conversation", "ix_app_audit_log_resource_created"),
    ],
)
def test_audit_filters_can_use_their_index(condition, index):
    # No ORDER BY: on a near-empty table the planner may scan the
    # created_at index in order and filter, which costs about the same
    # and made this test flaky in CI. The question is only whether the
    # filter's expression matches its index.
    statement = select(AuditLog.id).where(condition)
    compiled = statement.compile(dialect=postgresql.psycopg.dialect())

    with SessionLocal() as db:
        cursor = db.connection().connection.cursor()
        # With sequential scans priced out, the plan names the index
        # whenever the query's expression matches it.
        cursor.execute("SET LOCAL enable_seqscan = off")
        cursor.execute("EXPLAIN " + str(compiled), compiled.params)
        plan = "\n".join(row[0] for row in cursor.fetchall())
        db.rollback()

    assert index in plan
