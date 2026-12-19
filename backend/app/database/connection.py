"""The API's PostgreSQL connection pool and session factory.

engine        the pool (sized by DB_POOL_SIZE / DB_MAX_OVERFLOW)
SessionLocal  sessions for ORM work
Base          parent class of the ORM models
get_db()      a session per request, closed afterwards

Every connection is named "nexora-api" in pg_stat_activity and cancels
any statement that runs longer than DB_STATEMENT_TIMEOUT_MS, so one
runaway query can't hold a connection (or a lock) indefinitely.
Migrations and the document index use their own connections, without
this limit: building an index can take minutes.
"""

from collections.abc import Iterator
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings

APPLICATION_NAME = "nexora-api"


def connect_args(statement_timeout_ms: int = settings.DB_STATEMENT_TIMEOUT_MS) -> dict[str, Any]:
    """libpq connection parameters for the API's connections."""

    args: dict[str, Any] = {"application_name": APPLICATION_NAME}
    if statement_timeout_ms > 0:
        args["options"] = f"-c statement_timeout={int(statement_timeout_ms)}"
    return args


engine = create_engine(
    settings.DATABASE_URL,
    # Check a connection before using it: the database may have
    # restarted since it was opened.
    pool_pre_ping=True,
    pool_size=settings.DB_POOL_SIZE,
    max_overflow=settings.DB_MAX_OVERFLOW,
    pool_timeout=settings.DB_POOL_TIMEOUT_SECONDS,
    # Replace connections after 30 minutes, before any firewall or
    # proxy between here and the database drops them silently.
    pool_recycle=1800,
    connect_args=connect_args(),
    echo=settings.DEBUG,
)


SessionLocal = sessionmaker(
    bind=engine,
    autoflush=False,
    autocommit=False,
)


class Base(DeclarativeBase):
    pass


def get_db() -> Iterator[Session]:
    """A database session for one request, closed when it ends."""

    db = SessionLocal()

    try:
        yield db

    finally:
        db.close()
