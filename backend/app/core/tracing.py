"""Optional LangSmith tracing of LangGraph / LangChain runs.

Off by default. With TRACING_ENABLED=true and LANGSMITH_API_KEY set,
every chat turn is traced: supervisor routing, each agent, every tool
call and LLM call, with timings, tagged with the user's role,
conversation ID and the request ID from the logs.

Privacy: traces contain prompts, tool results and answers, including
business data and customer details, and are sent to LangSmith. Enable
it only where that is acceptable (development, or a self-hosted /
approved LangSmith deployment via LANGSMITH_ENDPOINT).

LangChain reads its tracing settings from environment variables, so
this module copies them from the app settings at startup.
"""

import logging
import os

from app.core.config import settings


logger = logging.getLogger(__name__)


def configure_tracing() -> bool:
    """Turn LangSmith tracing on or off. Returns True when on."""

    if not settings.TRACING_ENABLED:
        os.environ["LANGSMITH_TRACING"] = "false"
        return False

    if not settings.LANGSMITH_API_KEY.strip():
        os.environ["LANGSMITH_TRACING"] = "false"
        logger.warning("TRACING_ENABLED is true but LANGSMITH_API_KEY is empty; tracing is off")
        return False

    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.LANGSMITH_API_KEY
    os.environ["LANGSMITH_PROJECT"] = settings.LANGSMITH_PROJECT
    if settings.LANGSMITH_ENDPOINT:
        os.environ["LANGSMITH_ENDPOINT"] = settings.LANGSMITH_ENDPOINT

    logger.info("LangSmith tracing on (project %s)", settings.LANGSMITH_PROJECT)
    return True
