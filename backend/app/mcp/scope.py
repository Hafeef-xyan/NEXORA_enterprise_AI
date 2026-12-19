"""The caller's branch scope inside NEXORA's MCP tools.

Every business tool reads data for the current caller's branches only
(app/auth/branch_access.py). The scope reaches a tool one of two ways:

- stdio, the agents' private MCP server: the API puts the scope in the
  tool call's request metadata (`_meta`, key SCOPE_META_KEY). The model
  cannot set it: it is not a tool argument, and the tool's argument
  schema does not contain it.
- HTTP, for external MCP clients: the server reads it from the caller's
  verified NEXORA token (app/mcp/http_server.py).

Either way the tool runs inside use_scope(), and the tools pass
current_scope() to the services, whose SQL applies it. With no scope
set, current_scope() raises: a tool never runs unscoped.
"""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from app.auth.branch_access import BranchScope
from app.mcp.policy import ACCESS_DENIED_MESSAGE

# Request metadata key the API uses for the caller's scope.
SCOPE_META_KEY = "nexora/branch_scope"

_current: ContextVar[BranchScope | None] = ContextVar("nexora_branch_scope", default=None)


class MissingScopeError(RuntimeError):
    """A tool ran without a caller scope: a wiring bug, refused."""


def current_scope() -> BranchScope:
    """The caller's branch scope for the running tool."""

    scope = _current.get()
    if scope is None:
        raise MissingScopeError("no branch scope for this tool call")
    return scope


@contextmanager
def use_scope(scope: BranchScope) -> Iterator[None]:
    token = _current.set(scope)
    try:
        yield
    finally:
        _current.reset(token)


def run_in_scope(scope: BranchScope, fn: Callable[..., Any], **arguments: Any) -> Any:
    """Call a tool function with `scope` as the current scope.

    For thread pools: set and read in the same thread.
    """

    with use_scope(scope):
        return fn(**arguments)


def scope_from_meta(meta: Any) -> BranchScope:
    """The scope the API sent with a stdio tool call.

    Raises ToolError (access denied) when it is missing or malformed.
    """

    value = meta.get(SCOPE_META_KEY) if isinstance(meta, dict) else None
    try:
        return BranchScope.from_claim(value)
    except ValueError as exc:
        raise ToolError(ACCESS_DENIED_MESSAGE) from exc


class ScopedRegistrar:
    """Stands in for the stdio server in the register_*_tools functions.

    Each tool is wrapped so it reads the caller's scope from the
    request metadata and runs inside it; a call without a scope is
    refused before any query runs. The wrapper adds a hidden Context
    parameter, which the MCP library fills in and leaves out of the
    tool's argument schema.
    """

    def __init__(self, server: MCPServer):
        self._server = server

    def tool(self, **options: Any):
        def register(fn: Callable[..., Any]):
            signature = inspect.signature(fn)

            @functools.wraps(fn)
            def scoped(*, ctx: Context, **arguments: Any) -> Any:
                scope = scope_from_meta(ctx.request_context.meta)
                return run_in_scope(scope, fn, **arguments)

            # The tool's own parameters plus the hidden context, so the
            # argument schema stays exactly the tool's.
            context_param = inspect.Parameter(
                "ctx", inspect.Parameter.KEYWORD_ONLY, annotation=Context
            )
            scoped.__signature__ = signature.replace(  # type: ignore[attr-defined]
                parameters=[*signature.parameters.values(), context_param]
            )
            scoped.__annotations__ = {**fn.__annotations__, "ctx": Context}
            return self._server.tool(**options)(scoped)

        return register
