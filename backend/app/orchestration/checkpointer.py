"""Postgres-backed conversation memory for the supervisor graph.

LangGraph stores each conversation (thread) as checkpoints. In memory
they vanish on restart, so the API keeps them in PostgreSQL.

Why a threaded wrapper instead of AsyncPostgresSaver:
psycopg's async mode cannot run on Windows' ProactorEventLoop, and the
ProactorEventLoop is required to start the MCP server subprocess. The
sync PostgresSaver works on any loop, but it does not implement the
async methods the graph calls. ThreadedPostgresSaver adds them by
running the sync methods in worker threads, with a connection pool so
concurrent requests do not share one connection.
"""

import asyncio
from collections.abc import AsyncIterator, Sequence
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import (
    ChannelVersions,
    Checkpoint,
    CheckpointMetadata,
    CheckpointTuple,
)
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg import Connection
from psycopg.rows import DictRow, dict_row
from psycopg_pool import ConnectionPool

from app.core.config import settings


def _psycopg_url(sqlalchemy_url: str) -> str:
    """Turn a SQLAlchemy URL (postgresql+psycopg://) into a libpq URL."""

    scheme, separator, rest = sqlalchemy_url.partition("://")

    if not separator:
        raise ValueError("DATABASE_URL is not a valid database URL")

    return f"{scheme.split('+', 1)[0]}://{rest}"


class ThreadedPostgresSaver(PostgresSaver):
    """PostgresSaver whose async methods run the sync ones in threads."""

    async def aget_tuple(
        self,
        config: RunnableConfig,
    ) -> CheckpointTuple | None:
        return await asyncio.to_thread(self.get_tuple, config)

    async def alist(
        self,
        config: RunnableConfig | None,
        *,
        filter: dict[str, Any] | None = None,
        before: RunnableConfig | None = None,
        limit: int | None = None,
    ) -> AsyncIterator[CheckpointTuple]:
        items = await asyncio.to_thread(
            lambda: list(
                self.list(
                    config,
                    filter=filter,
                    before=before,
                    limit=limit,
                )
            )
        )

        for item in items:
            yield item

    async def aput(
        self,
        config: RunnableConfig,
        checkpoint: Checkpoint,
        metadata: CheckpointMetadata,
        new_versions: ChannelVersions,
    ) -> RunnableConfig:
        return await asyncio.to_thread(
            self.put,
            config,
            checkpoint,
            metadata,
            new_versions,
        )

    async def aput_writes(
        self,
        config: RunnableConfig,
        writes: Sequence[tuple[str, Any]],
        task_id: str,
        task_path: str = "",
    ) -> None:
        await asyncio.to_thread(
            self.put_writes,
            config,
            writes,
            task_id,
            task_path,
        )

    async def adelete_thread(self, thread_id: str) -> None:
        await asyncio.to_thread(self.delete_thread, thread_id)


def create_checkpointer(
    setup: bool = True,
) -> tuple[ThreadedPostgresSaver, ConnectionPool[Connection[DictRow]]]:
    """Open a connection pool and a saver with its tables created.

    setup=False skips creating or migrating the tables, for tools that
    only read or delete checkpoints while the API owns the schema.
    The caller owns the pool and must close it on shutdown.
    """

    pool: ConnectionPool[Connection[DictRow]] = ConnectionPool(
        conninfo=_psycopg_url(settings.DATABASE_URL),
        min_size=1,
        max_size=10,
        # Required by PostgresSaver.
        kwargs={
            "autocommit": True,
            "prepare_threshold": 0,
            "row_factory": dict_row,
            # Named in pg_stat_activity. No statement timeout here:
            # setup() may build indexes on a large checkpoint table.
            "application_name": "nexora-checkpointer",
        },
        open=True,
    )

    try:
        saver = ThreadedPostgresSaver(pool)
        if setup:
            # Creates or migrates the checkpoint tables; safe to repeat.
            saver.setup()
    except Exception:
        pool.close()
        raise

    return saver, pool
