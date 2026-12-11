import asyncio

from langchain_core.callbacks import BaseCallbackHandler

from app.mcp.client import MCPClient
from app.agents.domain_agent import build_domain_agent
from app.agents.mcp_tools import build_inventory_tools


# Replace these with real values from your database.
TEST_PRODUCT_NAME = "AsterBook 14 i5 laptop"
TEST_WAREHOUSE_ID = "1"
TEST_WAREHOUSE_NAME = "Kochi"


class ToolCallRecorder(BaseCallbackHandler):
    """Records tool names invoked during a LangGraph run."""

    def __init__(self):
        self.called_tools = []

    def on_tool_start(self, serialized, input_str, **kwargs):
        name = serialized.get("name")

        if name:
            self.called_tools.append(name)


TEST_CASES = [
    {
        "label": "Inventory summary",
        "query": "Summarize the current inventory across all branches.",
        "expected_tool": "get_inventory_summary",
    },
    {
        "label": "Product stock",
        "query": (
            f"Show the stock details for product {TEST_PRODUCT_NAME}, "
            "including its quantity in each warehouse."
        ),
        "expected_tool": "get_product_stock",
    },
    {
        "label": "Warehouse stock",
        "query": (
            f"Show the stock available in warehouse "
            f"{TEST_WAREHOUSE_NAME}."
        ),
        "expected_tool": "get_warehouse_stock",
    },
    {
        "label": "Inventory transaction history",
        "query": (
            "Show the inventory transaction history of 2017 january."
        ),
        "expected_tool": "get_inventory_transaction_history",
    },
    {
        "label": "Inventory movement summary",
        "query": (
            "Summarize inventory movements by transaction type "
            "from 2017-01-01 through 2017-01-31."
        ),
        "expected_tool": "get_inventory_movement_summary",
    },
]


async def main():
    async with MCPClient() as mcp_client:
        inventory_tools = await build_inventory_tools(mcp_client)
        inventory_agent = build_domain_agent("inventory", inventory_tools)

        print("Inventory tools discovered:")
        for tool in inventory_tools:
            print(f"- {tool.name}")

        for test in TEST_CASES:
            recorder = ToolCallRecorder()

            print(f"\n--- {test['label']} ---")
            print(f"Query: {test['query']}")

            try:
                result = await inventory_agent.ainvoke(
                    {
                        "messages": [
                            {
                                "role": "user",
                                "content": test["query"],
                            }
                        ],
                        "user_id": "test-user",
                        "role": "inventory",
                        "permissions": ["inventory:read"],
                    },
                    config={
                        "recursion_limit": 15,
                        "callbacks": [recorder],
                    },
                )
            except Exception as exc:
                print(
                    f"ERROR running test: "
                    f"{type(exc).__name__}: {exc}"
                )
                continue

            inventory_result = (
                result.get("domain_results", {}).get("inventory", {})
            )
            answer = inventory_result.get("answer", "")

            print(f"Answer: {answer}")
            print(f"Tools called: {recorder.called_tools}")

            if test["expected_tool"] in recorder.called_tools:
                print(
                    f"PASS: expected tool "
                    f"{test['expected_tool']} was called"
                )
            else:
                print(
                    f"FAIL: expected {test['expected_tool']}, "
                    f"but got {recorder.called_tools}"
                )


if __name__ == "__main__":
    asyncio.run(main())