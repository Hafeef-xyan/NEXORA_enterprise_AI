import asyncio

from langchain_core.callbacks import BaseCallbackHandler

from app.mcp.client import MCPClient
from app.agents.finance_agent import build_finance_agent
from app.agents.mcp_tools import build_finance_tools


# Replace these with real values from your database.
TEST_ACCOUNT_ID = "11"
TEST_INVOICE_ID = "REPLACE_WITH_INVOICE_ID"
TEST_BILL_ID = "REPLACE_WITH_BILL_ID"
TEST_PAYMENT_ID = "REPLACE_WITH_PAYMENT_ID"
TEST_JOURNAL_ENTRY_ID = "1481"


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
        "label": "Account activity",
        "query": (
            f"Show the account activity for account {TEST_ACCOUNT_ID} "
            "from 2017-01-01 through 2017-01-31."
        ),
        "expected_tool": "get_account_activity",
    },
    {
        "label": "Invoice summary",
        "query": (
            "Summarize the invoice of june 2017"
        ),
        "expected_tool": "get_invoice_summary",
    },
    {
        "label": "Bill summary",
        "query": (
            "Summarize the bills of january 2017"
        ),
        "expected_tool": "get_bill_summary",
    },
    {
        "label": "Payment summary",
        "query": (
            "Summarize the payments of the december 2017"
        ),
        "expected_tool": "get_payment_summary",
    },
    {
        "label": "Journal-entry details",
        "query": (
            f"Show the details for journal entry "
            f"{TEST_JOURNAL_ENTRY_ID}."
        ),
        "expected_tool": "get_journal_entry_details",
    },
]


async def main():
    async with MCPClient() as mcp_client:
        finance_tools = await build_finance_tools(mcp_client)
        finance_agent = build_finance_agent(finance_tools)

        print("Finance tools discovered:")
        for tool in finance_tools:
            print(f"- {tool.name}")

        for test in TEST_CASES:
            recorder = ToolCallRecorder()

            print(f"\n--- {test['label']} ---")
            print(f"Query: {test['query']}")

            try:
                result = await finance_agent.ainvoke(
                    {
                        "messages": [
                            {
                                "role": "user",
                                "content": test["query"],
                            }
                        ],
                        "user_id": "test-user",
                        "role": "finance",
                        "permissions": ["finance:read"],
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

            finance_result = (
                result.get("domain_results", {}).get("finance", {})
            )
            answer = finance_result.get("answer", "")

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