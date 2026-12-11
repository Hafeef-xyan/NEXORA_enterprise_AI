"""Multi-turn Supervisor test: follow-ups and clarification across turns.

Each scenario runs several turns on one conversation thread. The
checkpointer keeps the conversation, so later turns can refer to
earlier ones ("what about February?").

Run from the backend folder:
    python test_supervisor_multiturn.py
"""

import asyncio
from time import perf_counter

from app.agents.finance_agent import build_finance_agent
from app.agents.inventory_agent import build_inventory_agent
from app.agents.mcp_tools import build_all_domain_tools
from app.agents.operations_agent import build_operations_agent
from app.agents.sales_agent import build_sales_agent
from app.mcp.client import MCPClient
from app.orchestration.supervisor_graph import build_supervisor_graph


USER_CONTEXT = {
    "user_id": "test-user",
    "role": "manager",
    "permissions": [
        "sales:read",
        "finance:read",
        "operations:read",
        "inventory:read",
    ],
}


# Each turn: the user message, the agents expected to run, and words
# the Supervisor's standalone query must contain (case-insensitive).
SCENARIOS = [
    {
        "name": "Follow-up questions reuse earlier context",
        "turns": [
            {
                "message": (
                    "Show me the revenue of the Kochi branch "
                    "in January 2017."
                ),
                "expected_agents": {"sales"},
                "query_must_contain": ["kochi", "january"],
            },
            {
                "message": "What about February 2017?",
                "expected_agents": {"sales"},
                "query_must_contain": ["kochi", "february"],
            },
            {
                "message": (
                    "And what is the current available stock "
                    "in that branch's warehouse?"
                ),
                "expected_agents": {"inventory"},
                "query_must_contain": ["kochi"],
            },
        ],
    },
    {
        "name": "Clarification is answered in the next turn",
        "turns": [
            {
                "message": "Show me the revenue of the Kochi branch.",
                "expected_agents": set(),
                "expect_clarification": True,
            },
            {
                "message": "For January 2017.",
                "expected_agents": {"sales"},
                "query_must_contain": ["kochi", "january"],
            },
        ],
    },
]


async def build_graph(mcp_client: MCPClient):
    tools = await build_all_domain_tools(mcp_client)

    return build_supervisor_graph(
        {
            "sales": build_sales_agent(tools["sales"]),
            "finance": build_finance_agent(tools["finance"]),
            "operations": build_operations_agent(tools["operations"]),
            "inventory": build_inventory_agent(tools["inventory"]),
        }
    )


async def run_scenario(graph, scenario, scenario_index) -> list[str]:
    print("\n" + "=" * 70)
    print(f"SCENARIO: {scenario['name']}")
    print("=" * 70)

    config = {
        "recursion_limit": 50,
        "configurable": {"thread_id": f"multiturn-test-{scenario_index}"},
    }

    failures = []

    for turn_index, turn in enumerate(scenario["turns"], start=1):
        start = perf_counter()

        result = await graph.ainvoke(
            {
                "messages": [
                    {"role": "user", "content": turn["message"]}
                ],
                **USER_CONTEXT,
            },
            config=config,
        )

        elapsed = perf_counter() - start
        agents = set(result.get("active_agents", []))
        standalone = result.get("user_query") or ""

        print(f"\n--- Turn {turn_index} ({elapsed:.1f}s) ---")
        print("User:", turn["message"])
        print("Standalone query:", standalone)
        print("Agents:", sorted(agents))
        print("Answer:", result.get("final_response"))

        label = f"{scenario['name']} / turn {turn_index}"

        if agents != turn["expected_agents"]:
            failures.append(
                f"{label}: expected agents "
                f"{sorted(turn['expected_agents'])}, got {sorted(agents)}"
            )

        if turn.get("expect_clarification") and not result.get(
            "pending_request"
        ):
            failures.append(f"{label}: expected a clarification question")

        for word in turn.get("query_must_contain", []):
            if word not in standalone.lower():
                failures.append(
                    f"{label}: standalone query is missing {word!r}"
                )

        # Every turn must store the assistant answer in the conversation.
        last_message = result["messages"][-1]
        if last_message.type != "ai":
            failures.append(f"{label}: answer was not saved as AIMessage")

    return failures


async def main():
    async with MCPClient() as mcp_client:
        graph = await build_graph(mcp_client)

        failures = []
        for index, scenario in enumerate(SCENARIOS, start=1):
            failures += await run_scenario(graph, scenario, index)

    print("\n" + "=" * 70)
    if failures:
        print(f"FAILED ({len(failures)}):")
        for failure in failures:
            print(" -", failure)
    else:
        print("ALL MULTI-TURN CHECKS PASSED")


if __name__ == "__main__":
    asyncio.run(main())
