import asyncio
import traceback

from langchain_core.callbacks import BaseCallbackHandler

from app.mcp.client import MCPClient
from app.agents.domain_agent import build_domain_agent
from app.agents.mcp_tools import build_inventory_tools


TEST_WAREHOUSE_NAME = "KOCHI"


class ToolDebugHandler(BaseCallbackHandler):
    """Print tool inputs, outputs, and errors."""

    def on_tool_start(self, serialized, input_str, **kwargs):
        print("\n--- TOOL START ---")
        print("Tool:", serialized.get("name"))
        print("Input:", input_str)

    def on_tool_error(self, error, **kwargs):
        print("\n--- TOOL ERROR ---")
        print(f"{type(error).__name__}: {error!r}")
        traceback.print_exception(
            type(error),
            error,
            error.__traceback__,
        )

    def on_tool_end(self, output, **kwargs):
        print("\n--- TOOL RESULT ---")
        print(output)


async def main():
    async with MCPClient() as mcp_client:
        inventory_tools = await build_inventory_tools(mcp_client)

        print("Inventory tools discovered:")
        for tool in inventory_tools:
            print(f"- {tool.name}")

            if tool.name == "get_warehouse_stock":
                print("\n--- Generated warehouse tool schema ---")
                for field_name, field in tool.args_schema.model_fields.items():
                    print(
                        f"{field_name}: "
                        f"required={field.is_required()}, "
                        f"default={field.default}"
                    )

        inventory_agent = build_domain_agent("inventory", inventory_tools)

        query = (
            f"Show the stock available in warehouse "
            f"{TEST_WAREHOUSE_NAME}."
        )

        print("\n--- Warehouse stock test ---")
        print(f"Query: {query}")

        try:
            result = await inventory_agent.ainvoke(
                {
                    "messages": [
                        {
                            "role": "user",
                            "content": query,
                        }
                    ],
                    "user_id": "test-user",
                    "role": "inventory",
                    "permissions": ["inventory:read"],
                },
                config={
                    "recursion_limit": 15,
                    "callbacks": [ToolDebugHandler()],
                },
            )

            print("\n--- AGENT RESULT ---")
            print(result)

            inventory_result = (
                result.get("domain_results", {}).get("inventory", {})
            )
            print("\n--- INVENTORY ANSWER ---")
            print(inventory_result.get("answer", ""))

        except Exception as exc:
            print("\n--- FULL TEST EXCEPTION ---")
            print(f"{type(exc).__name__}: {exc!r}")
            traceback.print_exc()


if __name__ == "__main__":
    asyncio.run(main())