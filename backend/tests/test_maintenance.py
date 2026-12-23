"""Retention cleanup, backup bookkeeping and the maintenance scheduler.

The cleanup tests use the real database. Every row they add is dated
1999-2000 and the cleanup runs as if it were 2001, so only these rows
can ever be past a retention limit: nothing real is touched.
"""

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select, text

from app.cli import maintenance as cli
from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.models import (
    AuditLog,
    AuthLink,
    AuthSession,
    ChatFeedback,
    Conversation,
    DocumentIndexRun,
)
from app.maintenance import backup, retention
from app.maintenance import status as job_status

NOW = datetime(2001, 1, 1, tzinfo=UTC)
OLD = datetime(1999, 6, 1, tzinfo=UTC)  # past a 365-day limit
RECENT = datetime(2000, 6, 1, tzinfo=UTC)  # within it
TEST_USER_ID = 987_654_321


@pytest.fixture
def retention_days(monkeypatch):
    for name in (
        "AUDIT_RETENTION_DAYS",
        "CONVERSATION_RETENTION_DAYS",
        "FEEDBACK_RETENTION_DAYS",
        "AUTH_SESSION_RETENTION_DAYS",
        "AUTH_LINK_RETENTION_DAYS",
        "DOCUMENT_INDEX_RUN_RETENTION_DAYS",
    ):
        monkeypatch.setattr(settings, name, 365)
    monkeypatch.setattr(settings, "LANGFUSE_ENABLED", False)


@pytest.fixture
def rows():
    """One old and one recent row of each kind; removed afterwards."""

    tag = uuid.uuid4().hex[:12]
    made: dict[str, dict[str, object]] = {}
    with SessionLocal() as db:
        for age, when in (("old", OLD), ("recent", RECENT)):
            audit = AuditLog(created_at=when, action=f"test_{tag}", status="success", detail={})
            session = AuthSession(
                user_id=TEST_USER_ID,
                created_at=when - timedelta(days=30),
                last_used_at=when,
                expires_at=when,
            )
            link = AuthLink(
                user_id=TEST_USER_ID,
                purpose="password_reset",
                token_hash=uuid.uuid4().hex + uuid.uuid4().hex,
                created_at=when - timedelta(hours=1),
                expires_at=when,
            )
            conversation = Conversation(
                user_id=f"test-{tag}", title="t", created_at=when, updated_at=when
            )
            feedback = ChatFeedback(
                conversation_id=str(uuid.uuid4()),
                message_id=uuid.uuid4().hex,
                user_id=f"test-{tag}",
                rating=1,
                question="q",
                answer="a",
                created_at=when,
                updated_at=when,
            )
            run = DocumentIndexRun(
                started_at=when,
                finished_at=when,
                outcome="ok",
                embedding_model="test",
                chunker_version="test",
                documents={},
                chunks_written=0,
            )
            db.add_all([audit, session, link, conversation, feedback, run])
            db.flush()
            made[age] = {
                "audit": audit.id,
                "session": session.id,
                "link": link.id,
                "conversation": conversation.id,
                "feedback": feedback.id,
                "run": run.id,
            }
        db.commit()
    yield made
    models = {
        "audit": AuditLog,
        "session": AuthSession,
        "link": AuthLink,
        "conversation": Conversation,
        "feedback": ChatFeedback,
        "run": DocumentIndexRun,
    }
    with SessionLocal() as db:
        for ids in made.values():
            for kind, model in models.items():
                row = db.get(model, ids[kind])
                if row is not None:
                    db.delete(row)
        db.commit()


def _exists(model, key) -> bool:
    with SessionLocal() as db:
        return db.get(model, key) is not None


@pytest.mark.db
def test_cleanup_deletes_only_what_is_past_its_limit(retention_days, rows):
    deleted_threads: list[str] = []

    result = retention.run_cleanup(now=NOW, delete_thread=deleted_threads.append)

    old, recent = rows["old"], rows["recent"]
    for kind, model in (
        ("audit", AuditLog),
        ("session", AuthSession),
        ("link", AuthLink),
        ("conversation", Conversation),
        ("feedback", ChatFeedback),
    ):
        assert not _exists(model, old[kind]), kind
        assert _exists(model, recent[kind]), kind
    # The conversation's messages went first.
    assert old["conversation"] in deleted_threads
    assert recent["conversation"] not in deleted_threads
    assert result.deleted["conversations"] >= 1


@pytest.mark.db
def test_cleanup_keeps_the_newest_index_run(retention_days, rows):
    retention.run_cleanup(now=NOW, delete_thread=lambda _: None)

    assert not _exists(DocumentIndexRun, rows["old"]["run"])
    with SessionLocal() as db:
        assert (
            db.scalar(select(DocumentIndexRun.id).order_by(DocumentIndexRun.id.desc())) is not None
        )


@pytest.mark.db
def test_no_transaction_is_open_when_the_checkpoint_store_connects(
    retention_days, rows, monkeypatch
):
    # Found on a fresh database: an open read transaction made the
    # checkpoint tables' CREATE INDEX CONCURRENTLY wait on this process.
    open_transactions: list[int] = []

    def deleter():
        with SessionLocal() as db:
            open_transactions.append(
                int(
                    db.scalar(
                        text(
                            "SELECT count(*) FROM pg_stat_activity "
                            "WHERE pid <> pg_backend_pid() AND datname = current_database() "
                            "AND application_name = current_setting('application_name') "
                            "AND state LIKE 'idle in transaction%'"
                        )
                    )
                    or 0
                )
            )
        return (lambda _id: None), (lambda: None)

    monkeypatch.setattr(retention, "_checkpoint_deleter", deleter)
    retention.run_cleanup(now=NOW)

    assert open_transactions == [0]


def test_cleanup_never_migrates_the_checkpoint_tables(monkeypatch):
    from app.orchestration import checkpointer

    calls: list[bool] = []

    def fake_create(setup: bool = True):
        calls.append(setup)
        return SimpleNamespace(delete_thread=lambda _id: None), SimpleNamespace(close=lambda: None)

    monkeypatch.setattr(checkpointer, "create_checkpointer", fake_create)
    retention._checkpoint_deleter()

    assert calls == [False]


@pytest.mark.db
def test_dry_run_counts_and_deletes_nothing(retention_days, rows):
    result = retention.run_cleanup(now=NOW, dry_run=True)

    assert result.dry_run
    assert result.deleted["audit_events"] >= 1
    assert result.deleted["conversations"] >= 1
    assert _exists(AuditLog, rows["old"]["audit"])
    assert _exists(Conversation, rows["old"]["conversation"])


def test_zero_days_keeps_everything():
    assert retention.cutoff(0, NOW) is None
    assert retention.cutoff(30, NOW) == NOW - timedelta(days=30)


# --- Langfuse traces ---------------------------------------------------------


class FakeLangfuse:
    def __init__(self, pages):
        self.pages = list(pages)
        self.deleted: list[list[str]] = []
        self.calls: list[dict] = []
        self.api = SimpleNamespace(
            observations=SimpleNamespace(get_many=self.get_many),
            trace=SimpleNamespace(delete_multiple=self.delete_multiple),
        )

    def get_many(self, **kwargs):
        self.calls.append(kwargs)
        data, cursor = self.pages.pop(0)
        return SimpleNamespace(
            data=[SimpleNamespace(trace_id=t) for t in data],
            meta=SimpleNamespace(cursor=cursor),
        )

    def delete_multiple(self, trace_ids):
        self.deleted.append(list(trace_ids))


def test_old_traces_are_found_page_by_page_and_deleted_in_batches():
    ids = [f"t{i}" for i in range(150)]
    client = FakeLangfuse([(ids[:100], "next"), ([*ids[100:], "t0"], None)])

    found = retention.old_trace_ids(client, NOW)
    assert found == ids  # in order, no duplicates
    assert client.calls[0]["is_root_observation"] is True
    assert client.calls[0]["to_start_time"] == NOW
    assert client.calls[1]["cursor"] == "next"

    assert retention.delete_traces(client, found) == 150
    assert [len(batch) for batch in client.deleted] == [100, 50]


# --- Backups ---------------------------------------------------------------------


def _fake_backup(directory, stem):
    for suffix in (".dump", ".tar.gz", ".json"):
        (directory / f"{stem}{suffix}").write_text("x")


def test_prune_keeps_the_newest_backups(tmp_path):
    for day in range(1, 6):
        _fake_backup(tmp_path, f"nexora-202612{day:02d}T020000Z")
    # A backup that failed halfway is not a backup.
    (tmp_path / ".nexora-20261206T020000Z.dump.partial").write_text("x")

    assert backup.prune(3, tmp_path) == 3

    left = sorted(p.name for p in tmp_path.glob("nexora-*.json"))
    assert left == [
        "nexora-20261203T020000Z.json",
        "nexora-20261204T020000Z.json",
        "nexora-20261205T020000Z.json",
    ]
    assert not (tmp_path / "nexora-20261201T020000Z.dump").exists()


def test_a_damaged_backup_fails_the_drill_before_any_restore(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "BACKUP_DIR", str(tmp_path))
    (tmp_path / "nexora-1.dump").write_bytes(b"dump")
    (tmp_path / "nexora-1.tar.gz").write_bytes(b"tar")
    manifest = {
        "database": {"file": "nexora-1.dump", "sha256": backup.sha256(tmp_path / "nexora-1.dump")},
        "uploads": {"file": "nexora-1.tar.gz", "sha256": "0" * 64},
    }
    (tmp_path / "nexora-1.json").write_text(json.dumps(manifest))
    monkeypatch.setattr(backup, "_run", lambda *a: pytest.fail("restored a damaged backup"))

    with pytest.raises(backup.BackupError, match="does not match its checksum"):
        backup.restore_drill(tmp_path / "nexora-1.json")


def test_database_password_goes_in_the_environment(monkeypatch):
    monkeypatch.setattr(
        settings, "DATABASE_URL", "postgresql+psycopg://nexora:s3cret@db:5432/nexora"
    )
    database = backup.Database.from_settings()

    env = database.env()
    assert env["PGPASSWORD"] == "s3cret"
    assert env["PGHOST"] == "db"
    assert database.name == "nexora"


# --- Scheduler and status ----------------------------------------------------


@pytest.fixture
def status_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "BACKUP_DIR", str(tmp_path))
    monkeypatch.setattr(settings, "BACKUP_INTERVAL_HOURS", 24)
    monkeypatch.setattr(settings, "RESTORE_DRILL_INTERVAL_DAYS", 7)
    return tmp_path


def test_status_survives_a_restart_and_feeds_the_metrics(status_dir):
    started = time.time() - 5
    job_status.record("backup", ok=True, started=started, database_bytes=1234, kept=3)

    saved = json.loads((status_dir / "status.json").read_text())
    assert saved["backup"]["database_bytes"] == 1234
    job_status.publish()
    assert job_status.BACKUP_SIZE.labels("database")._value.get() == 1234
    assert job_status.LAST_SUCCESS.labels("backup")._value.get() == saved["backup"]["last_success"]

    job_status.record("backup", ok=False, started=started, last_error="disk full")
    saved = json.loads((status_dir / "status.json").read_text())
    assert saved["backup"]["last_error"] == "disk full"
    assert saved["backup"]["last_failure"] >= saved["backup"]["last_success"]


def test_jobs_run_when_due_and_a_failure_waits_before_retrying(status_dir):
    now = time.time()
    assert cli.due("backup", {}, now)
    assert not cli.due("backup", {"last_success": now - 3600}, now)
    assert cli.due("backup", {"last_success": now - 25 * 3600}, now)
    # Failed ten minutes ago: wait for the retry interval.
    assert not cli.due("backup", {"last_success": 0, "last_failure": now - 600}, now)
    assert cli.due("backup", {"last_success": 0, "last_failure": now - 2 * 3600}, now)


def test_tick_runs_due_jobs_in_order_and_records_them(status_dir, monkeypatch):
    calls: list[str] = []

    def job(name, fail=False):
        def run():
            calls.append(name)
            if fail:
                raise RuntimeError("boom")
            return {}

        return run

    monkeypatch.setattr(
        cli,
        "JOBS",
        {
            "backup": (job("backup"), lambda: 3600),
            "cleanup": (job("cleanup", fail=True), lambda: 3600),
            "restore_drill": (job("restore_drill"), lambda: 3600),
        },
    )
    # No backup yet: no drill.
    monkeypatch.setattr(cli, "backups", list)

    assert cli.tick() == ["backup", "cleanup"]
    assert calls == ["backup", "cleanup"]
    status = job_status.read_status()
    assert status["backup"]["last_success"]
    assert status["cleanup"]["last_error"] == "boom"

    # Nothing is due again straight away, the failure included.
    assert cli.tick() == []
