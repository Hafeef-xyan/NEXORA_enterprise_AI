"""The MCP server over HTTP: authentication and access checks inside the server.

Runs the real server (uvicorn, Streamable HTTP) and connects with the
real MCP client, as Claude Desktop or an IDE would. Tokens are mapped
to users by a stub verifier, so no accounts are needed; the tools read
the real ERP database.
"""

import socket
import threading
import time
from contextlib import asynccontextmanager

import httpx2
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from app.auth import security
from app.auth.branch_access import BranchScope
from app.auth.context import UserContext
from app.auth.rbac import permissions_for_role
from app.mcp import http_server
from app.mcp.policy import DOMAIN_TOOL_NAMES, PII_MASK
from app.services import audit_service

pytestmark = [pytest.mark.db, pytest.mark.anyio]


@pytest.fixture
def anyio_backend():
    return "asyncio"


TOKENS = {
    "admin-token": UserContext(
        "901", "admin", permissions_for_role("admin"), "mcp-admin", branch_scope=BranchScope.all()
    ),
    "fin-token": UserContext(
        "902", "fin", permissions_for_role("fin"), "mcp-fin", branch_scope=BranchScope.all()
    ),
    "hr-token": UserContext(
        "903", "hr", permissions_for_role("hr"), "mcp-hr", branch_scope=BranchScope.all()
    ),
    # A Kochi-only admin (branch 1), for the branch scope checks.
    "kochi-token": UserContext(
        "904",
        "admin",
        permissions_for_role("admin"),
        "mcp-kochi",
        branch_scope=BranchScope.only([1]),
    ),
}


def resolve(token: str) -> UserContext:
    try:
        return TOKENS[token]
    except KeyError:
        raise security.TokenError("unknown token") from None


@pytest.fixture(scope="module")
def server_url():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    app = http_server.create_http_app(http_server.NexoraTokenVerifier(resolve))
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)

    yield f"http://127.0.0.1:{port}"

    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def audit(monkeypatch):
    events = []
    monkeypatch.setattr(
        audit_service,
        "record_event",
        lambda action, status, user=None, resource=None, detail=None, **_: events.append(
            {
                "action": action,
                "status": status,
                "user": user,
                "resource": resource,
                "detail": detail,
            }
        ),
    )
    return events


@asynccontextmanager
async def connect(server_url, token):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    async with (
        httpx2.AsyncClient(headers=headers, timeout=60) as http,
        Client(streamable_http_client(f"{server_url}/mcp", http_client=http)) as client,
    ):
        yield client


def first_order_id() -> int:
    from sqlalchemy import text

    from app.database.connection import engine

    with engine.connect() as conn:
        return conn.execute(
            text(
                "SELECT o.id FROM sales_orders o JOIN customers c ON c.id = o.customer_id "
                "WHERE c.email IS NOT NULL ORDER BY o.id LIMIT 1"
            )
        ).scalar_one()


def test_requests_without_a_valid_token_are_refused(server_url):
    for headers in ({}, {"Authorization": "Bearer not-a-token"}):
        response = httpx2.post(
            f"{server_url}/mcp",
            headers={**headers, "Accept": "application/json, text/event-stream"},
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        )
        assert response.status_code == 401
        assert "Bearer" in response.headers["www-authenticate"]


def test_protected_resource_metadata_names_the_nexora_issuer(server_url):
    metadata = httpx2.get(f"{server_url}/.well-known/oauth-protected-resource/mcp").json()

    assert metadata["resource"].endswith("/mcp")
    assert metadata["authorization_servers"]


async def test_lists_all_business_tools_and_document_search(server_url):
    async with connect(server_url, "admin-token") as client:
        names = {tool.name for tool in (await client.list_tools()).tools}

    expected = set().union(*DOMAIN_TOOL_NAMES.values()) | {"search_company_documents"}
    assert names == expected


async def test_allowed_call_returns_data_and_is_audited(server_url, audit):
    async with connect(server_url, "admin-token") as client:
        result = await client.call_tool("get_order_details", {"order_id": first_order_id()})

    assert not result.is_error
    assert "@" in result.structured_content["customer"]["customer_email"]  # admin has pii:read
    assert audit[-1]["status"] == audit_service.SUCCESS
    assert audit[-1]["user"]["user_id"] == "901"
    assert audit[-1]["detail"]["source"] == "mcp_http"


async def test_contact_details_masked_without_pii_permission(server_url, audit):
    async with connect(server_url, "fin-token") as client:  # fin: sales data, no pii:read
        result = await client.call_tool("get_order_details", {"order_id": first_order_id()})

    assert not result.is_error
    assert result.structured_content["customer"]["customer_email"] == PII_MASK
    assert audit[-1]["detail"]["pii_masked"] is True


async def test_domain_without_permission_is_denied_inside_the_server(server_url, audit):
    async with connect(server_url, "hr-token") as client:  # hr: people data and documents
        result = await client.call_tool("get_order_details", {"order_id": 1})

    assert result.is_error
    assert "Access denied" in result.content[0].text
    assert audit[-1]["status"] == audit_service.DENIED
    assert audit[-1]["detail"]["required_permission"] == "sales:read"


async def test_payroll_is_denied_to_roles_without_hr_read(server_url, audit):
    async with connect(server_url, "fin-token") as client:  # fin: no hr:read
        result = await client.call_tool(
            "get_payroll_summary", {"start_date": "2017-01-01", "end_date": "2017-01-31"}
        )

    assert result.is_error
    assert "Access denied" in result.content[0].text
    assert audit[-1]["status"] == audit_service.DENIED
    assert audit[-1]["detail"]["required_permission"] == "hr:read"


async def test_hr_reads_payroll_in_its_branch_scope(server_url, audit):
    async with connect(server_url, "hr-token") as client:
        everyone = await client.call_tool(
            "get_payroll_summary", {"start_date": "2017-01-01", "end_date": "2017-01-31"}
        )
    async with connect(server_url, "kochi-token") as client:
        kochi = await client.call_tool(
            "get_payroll_summary", {"start_date": "2017-01-01", "end_date": "2017-01-31"}
        )
        mumbai = await client.call_tool("get_headcount_summary", {"branch_name": "Mumbai"})

    assert not everyone.is_error
    assert not kochi.is_error
    assert kochi.structured_content["branches_covered"] == ["Kochi Main Branch"]
    assert (
        0 < kochi.structured_content["payslip_count"] < everyone.structured_content["payslip_count"]
    )
    assert mumbai.is_error
    assert "Mumbai Branch" in mumbai.content[0].text


async def test_invalid_arguments_are_tool_errors(server_url, audit):
    async with connect(server_url, "admin-token") as client:
        result = await client.call_tool("get_order_details", {"order_id": -5})

    assert result.is_error
    assert "positive" in result.content[0].text


@pytest.mark.slow
async def test_document_search_returns_passages_with_sources(server_url, audit):
    async with connect(server_url, "hr-token") as client:
        result = await client.call_tool(
            "search_company_documents", {"query": "How many days of annual leave do employees get?"}
        )

    assert not result.is_error
    passages = result.structured_content["result"]
    assert passages
    assert all(p["document"] and p["text"] for p in passages)
    assert audit[-1]["action"] == "document_search"
    assert audit[-1]["status"] == audit_service.SUCCESS


@pytest.mark.db
@pytest.mark.anyio
async def test_branch_scope_from_the_token_limits_tools(server_url, audit):
    """A Kochi-only caller can't read another branch's order over HTTP."""

    from sqlalchemy import text

    from app.database.connection import engine

    with engine.connect() as conn:
        mumbai_order = conn.execute(
            text("SELECT min(id) FROM sales_orders WHERE branch_id = 6")
        ).scalar_one()
        kochi_order = conn.execute(
            text("SELECT min(id) FROM sales_orders WHERE branch_id = 1")
        ).scalar_one()

    async with connect(server_url, "kochi-token") as client:
        denied = await client.call_tool("get_order_details", {"order_id": mumbai_order})
        allowed = await client.call_tool("get_order_details", {"order_id": kochi_order})

    assert denied.is_error
    assert "not found in the branches you can access" in denied.content[0].text
    assert not allowed.is_error
    assert audit[-1]["detail"]["branch_scope"] == [1]
