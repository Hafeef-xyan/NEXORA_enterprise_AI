from collections.abc import Callable
from datetime import date
from functools import wraps
from typing import Any, ParamSpec, Protocol, TypeVar

from mcp.server.mcpserver.exceptions import ToolError

P = ParamSpec("P")
R = TypeVar("R")


class ToolRegistrar(Protocol):
    """What the register_*_tools functions need: ``mcp.tool()``.

    The stdio and HTTP servers each pass a wrapper that adds the
    caller's branch scope and access checks to every tool.
    """

    def tool(self, **options: Any) -> Callable[[Callable[..., Any]], Any]: ...


def parse_date(value: str) -> date:
    """Convert an ISO date string (YYYY-MM-DD) to a date."""
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ToolError("Date must use YYYY-MM-DD format") from exc


def validate_date_range(start_date: date, end_date: date) -> None:
    """Ensure start_date is not after end_date."""
    if start_date > end_date:
        raise ToolError("start_date cannot be after end_date")


def handle_tool_validation(fn: Callable[P, R]) -> Callable[P, R]:
    """Convert ValueError from validation or services into MCP ToolError."""

    @wraps(fn)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return fn(*args, **kwargs)
        except ValueError as exc:
            raise ToolError(str(exc)) from exc

    return wrapper
