"""Alembic owns the app tables: migrations and models must agree."""

import pytest
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext

from app.database import migrations
from app.database.connection import Base, engine


@pytest.mark.db
def test_database_is_at_latest_migration():
    migrations.check_schema_current()


@pytest.mark.db
def test_models_match_migrations():
    """Fails when a model changes without a migration
    (fix: alembic revision --autogenerate -m "...")."""

    import app.database.models  # noqa: F401

    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection,
            opts={"include_object": migrations.include_object, "compare_type": True},
        )
        diff = compare_metadata(context, Base.metadata)

    assert diff == []


def test_untracked_tables_get_stamp_instruction(monkeypatch):
    monkeypatch.setattr(migrations, "expected_revision", lambda: "0001")
    monkeypatch.setattr(migrations, "current_revision", lambda: None)

    class Inspector:
        def has_table(self, name):
            return True

    monkeypatch.setattr(migrations, "inspect", lambda _: Inspector())

    with pytest.raises(migrations.SchemaOutOfDateError, match="alembic stamp 0001"):
        migrations.check_schema_current()


def test_old_revision_gets_upgrade_instruction(monkeypatch):
    monkeypatch.setattr(migrations, "expected_revision", lambda: "0002")
    monkeypatch.setattr(migrations, "current_revision", lambda: "0001")

    with pytest.raises(migrations.SchemaOutOfDateError, match="alembic upgrade head"):
        migrations.check_schema_current()
