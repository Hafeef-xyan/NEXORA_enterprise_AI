"""NEXORA's MCP server over Streamable HTTP, for external MCP clients.

Claude Desktop, Claude Code, IDEs and MCP Inspector connect here and
use NEXORA's business tools and document search directly. Unlike the
private stdio server the agents use, this one is reachable over the
network, so it enforces access itself:

- Every request needs a NEXORA access token (Authorization: Bearer),
  the same token the API issues at /api/v1/auth/login. It is checked
  like any API request: signature, expiry, active account, password
  unchanged, session not logged out.
- Each tool checks the caller's permission for its domain, masks
  contact details for callers without pii:read, and writes an audit
  event (source "mcp_http").
- Document search only returns passages the caller may read (the
  same permission filter the RAG system applies in SQL).

Run it as its own service:  python -m app.mcp.http_server
Endpoint: http://<MCP_HTTP_HOST>:<MCP_HTTP_PORT>/mcp
"""

from __future__ import annotations

import asyncio
import functools
import logging
import time
from collections.abc import Callable
from typing import Any

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from app.auth import security
from app.auth import service as auth_service
from app.auth.branch_access import BranchScope
from app.auth.context import UserContext
from app.auth.rbac import KNOWLEDGE_READ, PII_READ, domain_permission
from app.core.config import settings
from app.mcp.policy import ACCESS_DENIED_MESSAGE, TOOL_DOMAINS, is_access_denial, mask_pii
from app.mcp.scope import run_in_scope
from app.mcp.tools.finance_tools import register_finance_tools
from app.mcp.tools.hr_tools import register_hr_tools
from app.mcp.tools.inventory_tools import register_inventory_tools
from app.mcp.tools.operations_tools import register_operations_tools
from app.mcp.tools.sales_tools import register_sales_tools
from app.services import audit_service

logger = logging.getLogger(__name__)

AUDIT_SOURCE = "mcp_http"
READ_ONLY = ToolAnnotations(readOnlyHint=True, openWorldHint=False)


class NexoraTokenVerifier:
    """Accept NEXORA access tokens (MCP TokenVerifier protocol).

    The caller's permissions become the token's scopes; the full user
    is kept in the claims for the tools and the audit log.
    """

    def __init__(self, resolve: Callable[[str], UserContext] = auth_service.resolve_token):
        self._resolve = resolve

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            # resolve_token reads the database: keep it off the event loop.
            user = await asyncio.to_thread(self._resolve, token)
        except security.TokenError:
            return None
        except Exception:
            logger.exception("Could not verify an MCP access token")
            return None

        return AccessToken(
            token=token,
            client_id=user.user_id,
            subject=user.user_id,
            scopes=sorted(user.permissions),
            claims={"user": user.to_claims()},
        )


def current_user() -> dict[str, Any] | None:
    """The authenticated caller of the current MCP request."""

    access = get_access_token()
    if access is None or not access.claims:
        return None
    return access.claims.get("user")


async def _guarded_call(
    fn: Callable[..., Any],
    tool_name: str,
    required: str,
    arguments: dict[str, Any],
) -> Any:
    user = current_user()
    permissions = set((user or {}).get("permissions") or [])
    detail: dict[str, Any] = {"source": AUDIT_SOURCE, "arguments": arguments}

    if user is None or required not in permissions:
        await audit_service.audit_event(
            action="tool_call",
            status=audit_service.DENIED,
            user=user,
            resource=tool_name,
            detail={**detail, "required_permission": required},
        )
        raise ToolError(ACCESS_DENIED_MESSAGE)

    try:
        scope = BranchScope.from_claim(user.get("branch_scope"))
    except ValueError:
        await audit_service.audit_event(
            action="tool_call",
            status=audit_service.DENIED,
            user=user,
            resource=tool_name,
            detail={**detail, "reason": "no branch scope"},
        )
        raise ToolError(ACCESS_DENIED_MESSAGE) from None

    detail["branch_scope"] = scope.to_claim()
    started = time.perf_counter()
    try:
        # The tools are blocking database code; the scope is set in the
        # worker thread that runs them.
        value = await asyncio.to_thread(functools.partial(run_in_scope, scope, fn, **arguments))
    except Exception as exc:
        await audit_service.audit_event(
            action="tool_call",
            status=audit_service.DENIED if is_access_denial(exc) else audit_service.FAILURE,
            user=user,
            resource=tool_name,
            detail={**detail, "error": f"{type(exc).__name__}: {exc}"},
        )
        raise

    masked = PII_READ not in permissions
    if masked:
        value = mask_pii(value)

    await audit_service.audit_event(
        action="tool_call",
        status=audit_service.SUCCESS,
        user=user,
        resource=tool_name,
        detail={
            **detail,
            "duration_ms": round((time.perf_counter() - started) * 1000),
            "pii_masked": masked,
        },
    )
    return value


class _GuardedRegistrar:
    """Stands in for the server in the register_*_tools functions.

    The tool modules call ``mcp.tool()``; this wraps each tool with the
    permission check, masking and audit before registering it, so the
    same tool code serves both the stdio and the HTTP server.
    """

    def __init__(self, server: MCPServer):
        self._server = server

    def tool(self, **options: Any):
        def register(fn: Callable[..., Any]):
            name = options.get("name") or fn.__name__
            domain = TOOL_DOMAINS.get(name)
            if domain is None:
                raise RuntimeError(f"MCP tool {name!r} has no domain in app/mcp/policy.py")

            required = domain_permission(domain)

            @functools.wraps(fn)
            async def guarded(**arguments: Any) -> Any:
                return await _guarded_call(fn, name, required, arguments)

            options.setdefault("annotations", READ_ONLY)
            return self._server.tool(**options)(guarded)

        return register


_retrieval = None


def _retrieval_pipeline():
    # Loads the embedding and reranker models: only on first use.
    global _retrieval
    if _retrieval is None:
        from app.rag.retrieval.pipeline import RetrievalPipeline

        _retrieval = RetrievalPipeline(top_k=5)
    return _retrieval


def _register_document_search(server: MCPServer) -> None:
    @server.tool(annotations=READ_ONLY)
    async def search_company_documents(query: str) -> list[dict[str, Any]]:
        """
        Search NEXORA's company documents (policies, procedures,
        handbooks) and return the most relevant passages with their
        document name and page. Only documents the caller may read
        are searched.
        """

        query = query.strip()
        if not query:
            raise ToolError("query must not be empty")
        if len(query) > 1000:
            raise ToolError("query must be at most 1000 characters")

        user = current_user()
        permissions = set((user or {}).get("permissions") or [])
        detail: dict[str, Any] = {"source": AUDIT_SOURCE, "arguments": {"query": query}}

        if user is None or KNOWLEDGE_READ not in permissions:
            await audit_service.audit_event(
                action="document_search",
                status=audit_service.DENIED,
                user=user,
                resource="search_company_documents",
                detail={**detail, "required_permission": KNOWLEDGE_READ},
            )
            raise ToolError(ACCESS_DENIED_MESSAGE)

        result = await asyncio.to_thread(_retrieval_pipeline().run, query, permissions)
        passages = [
            {
                "document": source.get("document_name"),
                "page": source.get("page_number"),
                "category": source.get("category"),
                "text": document.page_content,
            }
            for document, source in zip(result["documents"], result["sources"], strict=True)
        ]
        if PII_READ not in permissions:
            from app.guardrails.output import mask_sensitive

            for passage in passages:
                passage["text"] = mask_sensitive(passage["text"], permissions)

        await audit_service.audit_event(
            action="document_search",
            status=audit_service.SUCCESS,
            user=user,
            resource="search_company_documents",
            detail={**detail, "documents": [p["document"] for p in passages]},
        )
        return passages


def create_http_mcp_server(
    verifier: NexoraTokenVerifier | None = None,
) -> MCPServer:
    server = MCPServer(
        name="nexora-business-mcp",
        instructions=(
            "NEXORA ERP data (sales, finance, operations, inventory, HR) and "
            "company document search. Read-only. Every call runs with the "
            "permissions of the signed-in NEXORA user; a denied tool means "
            "the user lacks access, so do not retry it."
        ),
        token_verifier=verifier or NexoraTokenVerifier(),
        auth=AuthSettings(
            # NEXORA's API issues the tokens; this server only checks them.
            issuer_url=settings.API_PUBLIC_URL,
            resource_server_url=f"{settings.MCP_PUBLIC_URL.rstrip('/')}/mcp",
            # NEXORA tokens are not audience-bound; the verifier checks
            # them fully (signature, session, account) instead.
            validate_token_resource=False,
        ),
    )

    registrar = _GuardedRegistrar(server)
    register_sales_tools(registrar)
    register_finance_tools(registrar)
    register_operations_tools(registrar)
    register_inventory_tools(registrar)
    register_hr_tools(registrar)
    _register_document_search(server)

    return server


def create_http_app(verifier: NexoraTokenVerifier | None = None):
    """The ASGI app (Starlette) serving /mcp."""

    return create_http_mcp_server(verifier).streamable_http_app(
        host=settings.MCP_HTTP_HOST,
    )


def run() -> None:
    import uvicorn

    from app.auth.security import check_auth_configuration
    from app.core.logging import setup_logging
    from app.core.production import check_production_settings
    from app.database.migrations import check_schema_current

    setup_logging(settings.LOG_LEVEL, settings.LOG_JSON)
    check_production_settings(settings)
    check_auth_configuration()
    check_schema_current()
    uvicorn.run(
        create_http_app(),
        host=settings.MCP_HTTP_HOST,
        port=settings.MCP_HTTP_PORT,
    )


if __name__ == "__main__":
    run()
