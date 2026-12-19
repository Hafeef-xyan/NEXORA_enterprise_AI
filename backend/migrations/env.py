"""Alembic environment for the tables the NEXORA backend owns.

Only the app_* tables (app/database/models.py) are managed here. The
ERP tables (data_generation/erp_schema.sql), LangGraph's checkpoint
tables and the RAG chunk table share the database but have other
owners, so autogenerate ignores them and never proposes dropping them.

    alembic upgrade head                           # apply migrations
    alembic revision --autogenerate -m "message"   # after changing models.py
"""

from logging.config import fileConfig

from alembic import context
from sqlalchemy import create_engine, pool

import app.database.models  # noqa: F401  (registers the models on Base)
from app.core.config import settings
from app.database.connection import Base
from app.database.migrations import include_object

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    context.configure(
        url=settings.DATABASE_URL,
        target_metadata=target_metadata,
        include_object=include_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # The URL comes from settings (.env), not alembic.ini, so there is
    # one place for it and passwords with "%" need no escaping.
    connectable = create_engine(settings.DATABASE_URL, poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
