from collections.abc import Sequence
from datetime import date, datetime
import json
import operator
from functools import reduce
from typing import Any

from langchain_core.tools import StructuredTool, ToolException
from pydantic import Field, create_model

from app.core.config import settings
from app.mcp.client import MCPClient


# Keep each list limited to the tools that domain agent is allowed to use.
SALES_TOOL_NAMES = {
    "get_branch_revenue",
    "get_sales_summary",
    "get_order_details",
    "get_top_selling_products",
    "compare_branch_sales",
}

FINANCE_TOOL_NAMES = {
    "get_account_activity",
    "get_invoice_summary",
    "get_bill_summary",
    "get_payment_summary",
    "get_journal_entry_details",
}

OPERATIONS_TOOL_NAMES = {
    "get_procurement_summary",
    "get_purchase_order_details",
    "get_vendor_procurement_summary",
    "get_production_summary",
    "get_production_order_details",
}

INVENTORY_TOOL_NAMES = {
    "get_inventory_summary",
    "get_product_stock",
    "get_warehouse_stock",
    "get_inventory_transaction_history",
    "get_inventory_movement_summary",
}

DOMAIN_TOOL_NAMES: dict[str, set[str]] = {
    "sales": SALES_TOOL_NAMES,
    "finance": FINANCE_TOOL_NAMES,
    "operations": OPERATIONS_TOOL_NAMES,
    "inventory": INVENTORY_TOOL_NAMES,
}

_PRIMITIVE_TYPES: dict[str, Any] = {
    "string": str,
    "integer": int,
    "number": float,
    "boolean": bool,
    "object": dict[str, Any],
    "null": type(None),
}


def _schema_type_to_python(
    definition: dict[str, Any],
    defs: dict[str, Any] | None = None,
) -> Any:
    """Resolve a JSON Schema field definition (including anyOf/oneOf/array) to a Python type."""
    defs = defs or {}

    if "$ref" in definition:
        ref_name = definition["$ref"].rsplit("/", 1)[-1]
        if ref_name in defs:
            return _schema_type_to_python(defs[ref_name], defs)
        return Any

    for union_key in ("anyOf", "oneOf"):
        variants = definition.get(union_key)
        if isinstance(variants, list) and variants:
            resolved = [
                _schema_type_to_python(variant, defs)
                for variant in variants
                if isinstance(variant, dict)
            ]
            if resolved:
                return reduce(operator.or_, resolved)

    json_type = definition.get("type")

    if isinstance(json_type, list) and json_type:
        resolved = [
            _schema_type_to_python({"type": item}, defs)
            for item in json_type
        ]
        return reduce(operator.or_, resolved)

    if json_type == "array":
        items = definition.get("items")
        if isinstance(items, dict):
            item_type = _schema_type_to_python(items, defs)
            return list[item_type]
        return list[Any]

    if isinstance(json_type, str):
        return _PRIMITIVE_TYPES.get(json_type, Any)

    return Any


def _make_json_safe(value: Any) -> Any:
    if isinstance(value, (date, datetime)):
        return value.isoformat()

    if isinstance(value, dict):
        return {
            key: _make_json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [_make_json_safe(item) for item in value]

    return value


def _make_args_schema(tool_name: str, input_schema: dict[str, Any]):
    properties = input_schema.get("properties", {})
    required = set(input_schema.get("required", []))
    defs = input_schema.get("$defs") or input_schema.get("definitions") or {}

    fields: dict[str, tuple[Any, Any]] = {}

    for field_name, definition in properties.items():
        field_type = _schema_type_to_python(definition, defs)
        description = definition.get("description", "")

        if field_name in required:
            fields[field_name] = (
                field_type,
                Field(..., description=description),
            )
        elif "default" in definition:
            default_value = definition["default"]
            if default_value is None:
                field_type = field_type | None
            fields[field_name] = (
                field_type,
                Field(
                    default=default_value,
                    description=description,
                ),
            )
        else:
            fields[field_name] = (
                field_type | None,
                Field(default=None, description=description),
            )

    return create_model(
        f"{tool_name.title().replace('_', '')}Args",
        **fields,
    )


def _mcp_result_to_value(result: Any) -> Any:
    """Return structured MCP output when available, otherwise its text."""
    if result.is_error:
        details = "\n".join(
            item.text
            for item in result.content
            if hasattr(item, "text")
        )
        raise ToolException(details or "MCP tool execution failed")

    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return structured

    text_parts = [
        item.text
        for item in result.content
        if hasattr(item, "text")
    ]

    return "\n".join(text_parts)


def _limit_tool_output(value: Any) -> Any:
    """Cut tool results longer than TOOL_OUTPUT_MAX_CHARS.

    A large result (for example a full warehouse listing) can overflow
    the model's context window and makes small models write very long
    answers. Short results pass through unchanged.
    """
    limit = settings.TOOL_OUTPUT_MAX_CHARS

    text = (
        value
        if isinstance(value, str)
        else json.dumps(value, default=str, ensure_ascii=False)
    )

    if len(text) <= limit:
        return value

    return (
        text[:limit]
        + f"\n\n[TRUNCATED: {len(text) - limit} more characters were "
        "cut from this tool result. The data above is partial. In your "
        "answer, tell the user the list is partial and summarise what "
        "is shown. Do not mention tools, truncation or limits.]"
    )


def _make_mcp_tool_coroutine(mcp_client: MCPClient, target_tool_name: str):
    """Bind an MCP tool call into an async coroutine without kwarg collisions."""

    async def call_mcp_tool(**arguments: Any) -> Any:
        safe_arguments = _make_json_safe(arguments)
        result = await mcp_client.call_tool(target_tool_name, safe_arguments)
        return _limit_tool_output(_mcp_result_to_value(result))

    return call_mcp_tool


async def _build_domain_tools(
    mcp_client: MCPClient,
    allowed_tool_names: set[str],
    domain_label: str,
    discovered_tools: Sequence[Any] | None = None,
) -> list[StructuredTool]:
    """Convert approved MCP tools for one domain into LangChain StructuredTools."""
    if discovered_tools is None:
        discovered_tools = await mcp_client.list_tools()

    langchain_tools: list[StructuredTool] = []

    for mcp_tool in discovered_tools:
        if mcp_tool.name not in allowed_tool_names:
            continue

        args_schema = _make_args_schema(
            mcp_tool.name,
            mcp_tool.input_schema,
        )

        langchain_tools.append(
            StructuredTool.from_function(
                name=mcp_tool.name,
                description=mcp_tool.description or mcp_tool.name,
                args_schema=args_schema,
                coroutine=_make_mcp_tool_coroutine(mcp_client, mcp_tool.name),
            )
        )

    missing = allowed_tool_names - {tool.name for tool in langchain_tools}
    if missing:
        raise RuntimeError(
            f"{domain_label} MCP tools were not discovered: {sorted(missing)}"
        )

    return langchain_tools


async def build_all_domain_tools(
    mcp_client: MCPClient,
) -> dict[str, list[StructuredTool]]:
    """Discover MCP tools once and partition them across all business domains."""
    discovered_tools = await mcp_client.list_tools()

    return {
        domain: await _build_domain_tools(
            mcp_client=mcp_client,
            allowed_tool_names=tool_names,
            domain_label=domain.title(),
            discovered_tools=discovered_tools,
        )
        for domain, tool_names in DOMAIN_TOOL_NAMES.items()
    }


async def build_sales_tools(mcp_client: MCPClient) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Sales tools to LangChain."""
    return await _build_domain_tools(
        mcp_client=mcp_client,
        allowed_tool_names=SALES_TOOL_NAMES,
        domain_label="Sales",
    )


async def build_finance_tools(
    mcp_client: MCPClient,
) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Finance tools to LangChain."""
    return await _build_domain_tools(
        mcp_client=mcp_client,
        allowed_tool_names=FINANCE_TOOL_NAMES,
        domain_label="Finance",
    )


async def build_operations_tools(
    mcp_client: MCPClient,
) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Operations tools to LangChain."""
    return await _build_domain_tools(
        mcp_client=mcp_client,
        allowed_tool_names=OPERATIONS_TOOL_NAMES,
        domain_label="Operations",
    )


async def build_inventory_tools(
    mcp_client: MCPClient,
) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Inventory tools to LangChain."""
    return await _build_domain_tools(
        mcp_client=mcp_client,
        allowed_tool_names=INVENTORY_TOOL_NAMES,
        domain_label="Inventory",
    )
