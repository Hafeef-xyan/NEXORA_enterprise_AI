"""Check that the database schema matches the code.

Alembic (backend/migrations) owns the app_* tables. The API does not
migrate on startup: applying migrations is a deploy step
(`alembic upgrade head`), so several API processes never race to
alter the schema. At startup the API only checks that the database is
at the revision the code expects, and refuses to start otherwise,
instead of failing later on a missing column.
"""

from pathlib import Path

from alembic.config import Config
from alembic.runtime.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect

from app.database.connection import Base, engine

BACKEND_DIR = Path(__file__).resolve().parents[2]
ALEMBIC_INI = BACKEND_DIR / "alembic.ini"


def include_object(obj, name, type_, reflected, compare_to):
    """Alembic filter: manage only tables defined in our models (and
    their indexes). The ERP, checkpoint and RAG tables in the same
    database have other owners, so autogenerate must never touch them."""

    if type_ == "table":
        return name in Base.metadata.tables
    table = getattr(obj, "table", None)
    if table is not None:
        return table.name in Base.metadata.tables
    return True


class SchemaOutOfDateError(RuntimeError):
    pass


def expected_revision() -> str | None:
    config = Config(str(ALEMBIC_INI))
    return ScriptDirectory.from_config(config).get_current_head()


def current_revision() -> str | None:
    with engine.connect() as connection:
        return MigrationContext.configure(connection).get_current_revision()


def check_schema_current() -> None:
    """Raise SchemaOutOfDateError, with the command to fix it, if the
    database is not at the latest migration."""

    expected = expected_revision()
    current = current_revision()

    if current == expected:
        return

    if current is None and inspect(engine).has_table("app_conversations"):
        # Created by create_all before Alembic was added.
        raise SchemaOutOfDateError(
            "The app tables exist but are not tracked by Alembic. "
            "In backend/, run once: alembic stamp 0001 && alembic upgrade head"
        )

    raise SchemaOutOfDateError(
        f"Database schema is at revision {current or 'none'}, "
        f"the code expects {expected}. In backend/, run: alembic upgrade head"
    )
