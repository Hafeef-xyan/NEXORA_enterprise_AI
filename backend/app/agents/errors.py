"""Turning internal agent errors into text that is safe to show.

Graph state keeps the raw error ("OperationalError: connection to
server at 10.0.0.5 ...") for logs and the audit log. Anything that
leaves the backend, or goes into a prompt whose output reaches the
user, gets the short public reason instead.
"""

from collections.abc import Mapping
from typing import Any


def public_agent_error(error: str) -> str:
    """What the client (or an LLM writing to the client) sees about a failed agent."""

    if error.startswith("TimeoutError") or "did not finish within" in error:
        return "The agent took too long to respond."
    return "The agent could not complete its part of the request."


def public_agent_errors(errors: Mapping[str, Any]) -> dict[str, str]:
    """public_agent_error for every agent in an errors map."""

    return {agent: public_agent_error(str(error)) for agent, error in errors.items()}
