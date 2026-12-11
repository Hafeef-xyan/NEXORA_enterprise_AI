import asyncio
from langchain_core.callbacks import BaseCallbackHandler

from app.mcp.client import MCPClient
from app.agents.domain_agent import build_domain_agent
from app.agents.mcp_tools import build_operations_tools


# Replace these with real values from your database.
TEST_PURCHASE_ORDER_ID = "55"
TEST_PRODUCTION_ORDER_ID = "1"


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
        "label": "Procurement summary",
        "query": (
            "Summarize procurement, including purchase order count "
            "and total procurement value, from 2017-01-01 "
            "through 2017-01-31."
        ),
        "expected_tool": "get_procurement_summary",
    },
    {
        "label": "Purchase order details",
        "query": (
            f"Show me the details for purchase order "
            f"{TEST_PURCHASE_ORDER_ID}."
        ),
        "expected_tool": "get_purchase_order_details",
    },
    {
        "label": "Vendor procurement summary",
        "query": (
            "Summarize vendor procurement from 2017-01-01 "
            "through 2017-01-31."
        ),
        "expected_tool": "get_vendor_procurement_summary",
    },
    {
        "label": "Production summary",
        "query": (
            "Summarize production, including order count and "
            "planned quantity, from 2017-01-01 through 2017-01-31."
        ),
        "expected_tool": "get_production_summary",
    },
    {
        "label": "Production order details",
        "query": (
            f"Show me the details for production order "
            f"{TEST_PRODUCTION_ORDER_ID}."
        ),
        "expected_tool": "get_production_order_details",
    },
]


async def main():
    async with MCPClient() as mcp_client:
        operations_tools = await build_operations_tools(mcp_client)
        operations_agent = build_domain_agent("operations", operations_tools)

        for test in TEST_CASES:
            recorder = ToolCallRecorder()

            print(f"\n--- {test['label']} ---")
            print(f"Query: {test['query']}")

            try:
                result = await operations_agent.ainvoke(
                    {
                        "messages": [
                            {
                                "role": "user",
                                "content": test["query"],
                            }
                        ],
                        "user_id": "test-user",
                        "role": "operations",
                        "permissions": ["operations:read"],
                    },
                    config={
                        "recursion_limit": 15,
                        "callbacks": [recorder],
                    },
                )
            except Exception as exc:
                print(f"ERROR running test: {type(exc).__name__}: {exc}")
                continue

            answer = result["domain_results"]["operations"]["answer"]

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