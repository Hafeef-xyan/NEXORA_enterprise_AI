from typing import Any

from pydantic import Field, create_model
from langchain_core.tools import StructuredTool

from app.mcp.client import MCPClient  # Adjust if your client module has a different filename


# Keep this list limited to the tools the Sales agent is allowed to use.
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

def _python_type(json_type: str) -> type:
    """Convert the primitive JSON Schema types used by these tools."""
    return {
        "string": str,
        "integer": int,
        "number": float,
        "boolean": bool,
    }.get(json_type, Any)


def _make_args_schema(tool_name: str, input_schema: dict[str, Any]):
    properties = input_schema.get("properties", {})
    required = set(input_schema.get("required", []))

    fields = {}

    for field_name, definition in properties.items():
        field_type = _python_type(definition.get("type", "string"))
        description = definition.get("description", "")

        if field_name in required:
            fields[field_name] = (
                field_type,
                Field(..., description=description),
            )
        elif "default" in definition:
            fields[field_name] = (
                field_type,
                Field(
                    default=definition["default"],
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
        raise RuntimeError(details or "MCP tool execution failed")

    structured = getattr(result, "structured_content", None)
    if structured is not None:
        return structured

    text_parts = [
        item.text
        for item in result.content
        if hasattr(item, "text")
    ]

    return "\n".join(text_parts)


async def build_sales_tools(mcp_client: MCPClient) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Sales tools to LangChain."""
    discovered_tools = await mcp_client.list_tools()
    langchain_tools = []

    for mcp_tool in discovered_tools:
        if mcp_tool.name not in SALES_TOOL_NAMES:
            continue

        args_schema = _make_args_schema(
            mcp_tool.name,
            mcp_tool.input_schema,
        )

        # Bind the current tool name for this wrapper.
        async def call_mcp_tool(
            tool_name: str = mcp_tool.name,
            **arguments: Any,
        ) -> Any:
            result = await mcp_client.call_tool(tool_name, arguments)
            return _mcp_result_to_value(result)

        langchain_tools.append(
            StructuredTool.from_function(
                name=mcp_tool.name,
                description=mcp_tool.description or mcp_tool.name,
                args_schema=args_schema,
                coroutine=call_mcp_tool,
            )
        )

    missing = SALES_TOOL_NAMES - {tool.name for tool in langchain_tools}
    if missing:
        raise RuntimeError(
            f"Sales MCP tools were not discovered: {sorted(missing)}"
        )

    return langchain_tools

async def build_finance_tools(
    mcp_client: MCPClient,
) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Finance tools to LangChain."""
    discovered_tools = await mcp_client.list_tools()
    langchain_tools = []

    for mcp_tool in discovered_tools:
        if mcp_tool.name not in FINANCE_TOOL_NAMES:
            continue

        args_schema = _make_args_schema(
            mcp_tool.name,
            mcp_tool.input_schema,
        )

        # Bind the current tool name for this wrapper.
        async def call_mcp_tool(
            tool_name: str = mcp_tool.name,
            **arguments: Any,
        ) -> Any:
            result = await mcp_client.call_tool(tool_name, arguments)
            return _mcp_result_to_value(result)

        langchain_tools.append(
            StructuredTool.from_function(
                name=mcp_tool.name,
                description=mcp_tool.description or mcp_tool.name,
                args_schema=args_schema,
                coroutine=call_mcp_tool,
            )
        )

    missing = FINANCE_TOOL_NAMES - {
        tool.name for tool in langchain_tools
    }

    if missing:
        raise RuntimeError(
            f"Finance MCP tools were not discovered: {sorted(missing)}"
        )

    return langchain_tools

async def build_operations_tools(
    mcp_client: MCPClient,
) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Operations tools to LangChain."""
    discovered_tools = await mcp_client.list_tools()
    langchain_tools = []

    for mcp_tool in discovered_tools:
        if mcp_tool.name not in OPERATIONS_TOOL_NAMES:
            continue

        args_schema = _make_args_schema(
            mcp_tool.name,
            mcp_tool.input_schema,
        )

        # Bind the current tool name for this wrapper.
        async def call_mcp_tool(
            tool_name: str = mcp_tool.name,
            **arguments: Any,
        ) -> Any:
            result = await mcp_client.call_tool(tool_name, arguments)
            return _mcp_result_to_value(result)

        langchain_tools.append(
            StructuredTool.from_function(
                name=mcp_tool.name,
                description=mcp_tool.description or mcp_tool.name,
                args_schema=args_schema,
                coroutine=call_mcp_tool,
            )
        )

    missing = OPERATIONS_TOOL_NAMES - {
        tool.name for tool in langchain_tools
    }

    if missing:
        raise RuntimeError(
            f"Operations MCP tools were not discovered: {sorted(missing)}"
        )

    return langchain_tools

async def build_inventory_tools(
    mcp_client: MCPClient,
) -> list[StructuredTool]:
    """Discover MCP tools and expose only approved Inventory tools to LangChain."""
    discovered_tools = await mcp_client.list_tools()
    langchain_tools = []

    for mcp_tool in discovered_tools:
        if mcp_tool.name not in INVENTORY_TOOL_NAMES:
            continue

        args_schema = _make_args_schema(
            mcp_tool.name,
            mcp_tool.input_schema,
        )

        # Bind the current tool name for this wrapper.
        async def call_mcp_tool(
            tool_name: str = mcp_tool.name,
            **arguments: Any,
        ) -> Any:
            result = await mcp_client.call_tool(tool_name, arguments)
            return _mcp_result_to_value(result)

        langchain_tools.append(
            StructuredTool.from_function(
                name=mcp_tool.name,
                description=mcp_tool.description or mcp_tool.name,
                args_schema=args_schema,
                coroutine=call_mcp_tool,
            )
        )

    missing = INVENTORY_TOOL_NAMES - {
        tool.name for tool in langchain_tools
    }

    if missing:
        raise RuntimeError(
            f"Inventory MCP tools were not discovered: {sorted(missing)}"
        )

    return langchain_tools