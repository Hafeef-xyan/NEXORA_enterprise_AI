import asyncio
from langchain_core.callbacks import BaseCallbackHandler

from app.mcp.client import MCPClient
from app.agents.domain_agent import build_domain_agent
from app.agents.mcp_tools import build_sales_tools


# Replace these with real values from your database.
TEST_BRANCH = "Kozhikode Branch"
TEST_BRANCH_A = "kochi"
TEST_BRANCH_B = "bengaluru"
TEST_ORDER_ID = "55"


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
        "label": "Sales summary",
        "query": (
            "Summarize total sales, order count, and order statuses "
            "from 2017-01-01 through 2017-01-31."
        ),
        "expected_tool": "get_sales_summary",
    },
    {
        "label": "Branch revenue",
        "query": (
            f"What was the revenue for {TEST_BRANCH} "
            "from 2017-01-01 through 2017-01-31?"
        ),
        "expected_tool": "get_branch_revenue",
    },
    {
        "label": "Order details",
        "query": f"Show me the details for order {TEST_ORDER_ID}.",
        "expected_tool": "get_order_details",
    },
    {
        "label": "Top-selling products",
        "query": (
            "What were the top 5 selling products "
            "from 2017-01-01 through 2017-01-31?"
        ),
        "expected_tool": "get_top_selling_products",
    },
    {
        "label": "Branch comparison",
        "query": (
            f"Compare sales between {TEST_BRANCH_A} and {TEST_BRANCH_B} "
            "from 2017-01-01 through 2017-01-31."
        ),
        "expected_tool": "compare_branch_sales",
    },
]


async def main():
    async with MCPClient() as mcp_client:
        sales_tools = await build_sales_tools(mcp_client)
        sales_agent = build_domain_agent("sales", sales_tools)

        for test in TEST_CASES:
            recorder = ToolCallRecorder()

            print(f"\n--- {test['label']} ---")
            print(f"Query: {test['query']}")

            try:
                result = await sales_agent.ainvoke(
                    {
                        "messages": [
                            {
                                "role": "user",
                                "content": test["query"],
                            }
                        ],
                        "user_id": "test-user",
                        "role": "sales",
                        "permissions": ["sales:read"],
                    },
                    config={
                        "recursion_limit": 15,
                        "callbacks": [recorder],
                    },
                )
            except Exception as exc:
                print(f"ERROR running test: {type(exc).__name__}: {exc}")
                continue

            answer = result["domain_results"]["sales"]["answer"]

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