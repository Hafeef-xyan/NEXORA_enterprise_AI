import asyncio
from time import perf_counter

from app.agents.sales_agent import build_sales_agent
from app.agents.finance_agent import build_finance_agent
from app.agents.operations_agent import build_operations_agent
from app.agents.inventory_agent import build_inventory_agent

from app.orchestration.supervisor_graph import build_supervisor_graph
from app.mcp.client import MCPClient

from app.agents.mcp_tools import (
    build_sales_tools,
    build_finance_tools,
    build_operations_tools,
    build_inventory_tools,
)


TEST_CASES = [
    {
        "name": "Single-agent execution",
        "query": "Show me the revenue of the Kochi branch in january 2017.",
        "expected_agents": ["sales"],
    },
    {
        "name": "Parallel execution",
        "query": (
            "Show me the revenue and available stock "
            "of the Kochi warehouse in january 2017."
        ),
        "expected_agents": ["sales", "inventory"],
        "expected_strategy": "parallel",
    },
    {
        "name": "All four agents",
        "query": "Give me a complete business performance report of january 2017",
        "expected_agents": [
            "sales",
            "finance",
            "operations",
            "inventory",
        ],
    },
    {
        "name": "Unsupported request",
        "query": "What is the weather in Kochi?",
        "expected_agents": [],
    },
    {
        "name": "Sequential execution: Sales then Inventory",
        "query": (
            "Find the top 3 selling products of kochi branch in January 2017, "
            "then check the current available stock for those products."
        ),
        "expected_agents": ["sales", "inventory"],
        "expected_strategy": "sequential",
        "expected_order": ["sales", "inventory"],
    },
]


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

def print_agent_tasks(result):
    """Print the tasks assigned by the Supervisor to each domain agent."""

    agent_tasks = result.get("agent_tasks", {})

    print("\nSupervisor tasks given to agents:")

    if not agent_tasks:
        print("No agent tasks found in the result.")
        return

    for agent_name, task in agent_tasks.items():
        print(f"\n--- {agent_name.upper()} TASK ---")
        print(task)


def print_result(test_case, result, elapsed):
    """Print a readable summary of the test result."""

    print("\n" + "=" * 70)
    print(f"TEST: {test_case['name']}")
    print("=" * 70)

    print("Query:", test_case["query"])

    print("\nSelected agents:")
    print(result.get("active_agents", []))

    print("\nExecution plan:")
    print(result.get("execution_plan", {}))

    # NEW: Show the tasks assigned by the Supervisor
    print_agent_tasks(result)

    print("\nAgent statuses:")
    print(result.get("agent_status", {}))

    print("\nDomain results:")
    for domain, domain_result in result.get("domain_results", {}).items():
        print(f"\n--- {domain.upper()} ---")
        print(domain_result)

    print("\nErrors:")
    print(result.get("errors", {}))

    print("\nFinal response:")
    print(result.get("final_response", ""))

    print(f"\nElapsed time: {elapsed:.2f} seconds")


def get_planned_order(execution_plan):
    """Read the agent order from either supported plan field name."""

    return (
        execution_plan.get("execution_order")
        or execution_plan.get("order")
        or []
    )


async def run_test(supervisor_graph, test_case, test_index):
    """Execute one Supervisor graph test."""

    state = {
        "messages": [
            {
                "role": "user",
                "content": test_case["query"],
            }
        ],
        **USER_CONTEXT,
    }

    start = perf_counter()

    result = await supervisor_graph.ainvoke(
        state,
        config={
            "recursion_limit": 50,
            "configurable": {
                "thread_id": f"automated-test-{test_index}",
            },
        },
    )

    elapsed = perf_counter() - start

    print_result(test_case, result, elapsed)

    actual_agents = set(result.get("active_agents", []))
    expected_agents = set(test_case["expected_agents"])

    assert actual_agents == expected_agents, (
        f"Expected agents: {expected_agents}, "
        f"but got: {actual_agents}"
    )

    if expected_agents:
        statuses = result.get("agent_status", {})

        for agent_name in expected_agents:
            assert statuses.get(agent_name) == "completed", (
                f"{agent_name} did not complete successfully. "
                f"Status: {statuses.get(agent_name)}"
            )

    else:
        assert not result.get("domain_results", {}), (
            "Unsupported request unexpectedly executed "
            "a domain agent."
        )

    expected_strategy = test_case.get("expected_strategy")
    execution_plan = result.get("execution_plan", {})

    if expected_strategy:
        actual_strategy = execution_plan.get("strategy")

        assert actual_strategy == expected_strategy, (
            f"Expected strategy '{expected_strategy}', "
            f"but got '{actual_strategy}'. "
            f"Execution plan: {execution_plan}"
        )

    expected_order = test_case.get("expected_order")

    if expected_order:
        actual_order = get_planned_order(execution_plan)

        assert actual_order == expected_order, (
            f"Expected sequential order {expected_order}, "
            f"but got {actual_order}. "
            f"Execution plan: {execution_plan}"
        )

    assert result.get("final_response"), (
        "Supervisor returned an empty final response."
    )

    print("\nTEST PASSED")


async def interactive_chat(supervisor_graph):
    """Continue chatting with the Supervisor using one checkpoint thread."""

    thread_config = {
        "recursion_limit": 50,
        "configurable": {
            "thread_id": "supervisor-terminal-chat",
        },
    }

    print("\n" + "=" * 70)
    print("Interactive Supervisor chat")
    print("Type 'exit' or 'quit' to stop.")
    print("=" * 70)

    first_message = True

    while True:
        try:
            user_input = input("\nYou: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nChat ended.")
            break

        if user_input.lower() in {"exit", "quit"}:
            print("Chat ended.")
            break

        if not user_input:
            continue

        message_state = {
            "messages": [
                {
                    "role": "user",
                    "content": user_input,
                }
            ]
        }

        if first_message:
            message_state.update(USER_CONTEXT)
            first_message = False

        result = await supervisor_graph.ainvoke(
            message_state,
            config=thread_config,
        )
    
        print("\nSupervisor:")
        print(result.get("final_response", "No final response returned."))


async def main():
    async with MCPClient() as mcp_client:
        print("Building domain agents...")
        
        sales_tools = await build_sales_tools(mcp_client)
        finance_tools = await build_finance_tools(mcp_client)
        operations_tools = await build_operations_tools(mcp_client)
        inventory_tools = await build_inventory_tools(mcp_client)

        sales_agent = build_sales_agent(sales_tools)
        finance_agent = build_finance_agent(finance_tools)
        operations_agent = build_operations_agent(operations_tools)
        inventory_agent = build_inventory_agent(inventory_tools)

        domain_agents = {
            "sales": sales_agent,
            "finance": finance_agent,
            "operations": operations_agent,
            "inventory": inventory_agent,
        }

        print("Building Supervisor graph...")

        supervisor_graph = build_supervisor_graph(domain_agents)

        print("Supervisor graph ready.")

        for test_index, test_case in enumerate(TEST_CASES, start=1):
            await run_test(
                supervisor_graph,
                test_case,
                test_index,
            )

        await interactive_chat(supervisor_graph)


if __name__ == "__main__":
    asyncio.run(main())