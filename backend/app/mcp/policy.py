"""Access rules for NEXORA's MCP tools, shared by both ways in.

- The agents call the MCP server over stdio, a private subprocess;
  app/agents/mcp_tools.py checks these rules before each call.
- External MCP clients (Claude Desktop, IDEs, MCP Inspector) call the
  HTTP server; app/mcp/http_server.py checks the same rules inside
  the server, from the caller's NEXORA token.

Keeping one copy means both paths always agree on who may call what.
"""

from typing import Any

# Each tool belongs to one business domain; using it requires that
# domain's read permission (app/auth/rbac.py domain_permission).
DOMAIN_TOOL_NAMES: dict[str, frozenset[str]] = {
    "sales": frozenset(
        {
            "get_branch_revenue",
            "get_sales_summary",
            "get_order_details",
            "get_top_selling_products",
            "compare_branch_sales",
        }
    ),
    "finance": frozenset(
        {
            "get_account_activity",
            "get_invoice_summary",
            "get_bill_summary",
            "get_payment_summary",
            "get_journal_entry_details",
        }
    ),
    "operations": frozenset(
        {
            "get_procurement_summary",
            "get_purchase_order_details",
            "get_vendor_procurement_summary",
            "get_production_summary",
            "get_production_order_details",
        }
    ),
    "inventory": frozenset(
        {
            "get_inventory_summary",
            "get_product_stock",
            "get_warehouse_stock",
            "get_inventory_transaction_history",
            "get_inventory_movement_summary",
        }
    ),
    "hr": frozenset(
        {
            "get_headcount_summary",
            "get_payroll_summary",
            "get_attendance_summary",
            "get_hiring_summary",
            "get_employee_details",
        }
    ),
}

TOOL_DOMAINS: dict[str, str] = {
    tool: domain
    for domain, tools in DOMAIN_TOOL_NAMES.items()
    for tool in tools
}

# Result fields hidden from users without pii:read.
PII_FIELD_MARKERS = ("email", "phone", "mobile")
PII_MASK = "[restricted]"

ACCESS_DENIED_MESSAGE = (
    "Access denied: the current user is not permitted to use this "
    "data. Do not retry. Tell the user they do not have access to it."
)


def is_access_denial(error: BaseException) -> bool:
    """A tool error that refused the caller (for the audit status).

    Branch refusals start with "Access denied:" whichever way they
    arrive: raised in this process, or as text from the stdio server.
    """

    seen: BaseException | None = error
    while seen is not None:
        if "Access denied" in str(seen):
            return True
        seen = seen.__cause__
    return False


def is_pii_field(key: str) -> bool:
    lowered = key.lower()
    return any(marker in lowered for marker in PII_FIELD_MARKERS)


def mask_pii(value: Any) -> Any:
    """Replace contact details (email, phone) anywhere in a result."""

    if isinstance(value, dict):
        return {
            key: (
                PII_MASK
                if is_pii_field(str(key)) and item not in (None, "")
                else mask_pii(item)
            )
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [mask_pii(item) for item in value]

    return value
