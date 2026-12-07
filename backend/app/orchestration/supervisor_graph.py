from collections.abc import Mapping
from typing import Any
import json

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from langgraph.checkpoint.memory import MemorySaver
from langchain_core.messages import HumanMessage

from app.agents.state import AgentState
from app.agents.supervisor import (
    route_request,
    plan_sequential_handoff,
)



checkpointer = MemorySaver()

MAX_HANDOFFS = 3

DOMAIN_NAMES = {
    "sales",
    "finance",
    "operations",
    "inventory",
}

def build_agent_input(
    state: AgentState,
    agent_name: str,
    task: str,
    task_input: dict[str, Any] | None = None,
) -> dict[str, Any]:

    task_input = task_input or {}

    # Prepare the actual message sent to the domain agent.
    message_content = task

    previous_results = task_input.get("previous_results")

    if previous_results:
        message_content += (
            "\n\nResults from previous agent(s):\n"
            + json.dumps(
                previous_results,
                indent=2,
                default=str,
            )
        )

    handoff_request = task_input.get("handoff_request")

    if handoff_request:
        message_content += (
            "\n\nHandoff instructions:\n"
            + json.dumps(
                handoff_request,
                indent=2,
                default=str,
            )
        )

    return {
        "messages": [
            HumanMessage(content=message_content)
        ],
        "user_id": state.get("user_id", ""),
        "role": state.get("role", ""),
        "permissions": state.get("permissions", []),
        "task": task,
        "task_input": task_input,
    }

def dispatch_agents(state: AgentState):
    """Dispatch one task per selected domain agent."""

    active_agents = state.get("active_agents", [])

    if not active_agents:
        return END

    return [
        Send(
            "run_domain_agent",
            {
                **state,
                "_agent_name": agent_name,
            },
        )
        for agent_name in active_agents
    ]


def create_domain_worker(domain_agents):
    """Create a worker that invokes the selected domain agent."""

    async def run_domain_agent(
        state: AgentState,
    ) -> dict[str, Any]:
        agent_name = state["_agent_name"]

        try:
            agent = domain_agents[agent_name]
            # Pass the existing trusted context to the domain agent.
            task = state["agent_tasks"][agent_name]

            agent_input = build_agent_input(
                state=state,
                agent_name=agent_name,
                task=task,
            )

            result = await agent.ainvoke(
                agent_input,
                config={
                    "recursion_limit": 15,
                },
            )

            domain_result = result.get(
                "domain_results", {}
            ).get(agent_name)

            if not domain_result:
                raise ValueError(
                    f"{agent_name} agent returned no domain result."
                )

            return {
                "domain_results": {
                    agent_name: domain_result,
                },
                "agent_status": {
                    agent_name: "completed",
                },
            }

        except Exception as exc:
            return {
                "errors": {
                    agent_name: (
                        f"{type(exc).__name__}: {exc}"
                    ),
                },
                "agent_status": {
                    agent_name: "failed",
                },
            }

    return run_domain_agent

def collect_results(
    state: AgentState,
) -> dict[str, Any]:
    """Collect domain results and prepare a temporary response."""

    plan = state.get("execution_plan", {})

    active_agents = (
        state.get("sequential_order", [])
        if plan.get("strategy") == "sequential"
        else state.get("active_agents", [])
    )

    domain_results = state.get("domain_results", {})
    errors = state.get("errors", {})

    completed_answers = []

    for agent_name in active_agents:
        result = domain_results.get(agent_name)

        if not result:
            continue

        answer = result.get("answer")

        if answer:
            completed_answers.append(
                f"{agent_name.title()}:\n{answer}"
            )

    response_parts = []

    if completed_answers:
        response_parts.append(
            "\n\n".join(completed_answers)
        )

    failed_agents = [
        agent_name
        for agent_name in active_agents
        if agent_name in errors
    ]

    if failed_agents:
        failed_names = ", ".join(
            name.title() for name in failed_agents
        )

        response_parts.append(
            f"Unable to complete the following domains: "
            f"{failed_names}."
        )

    if not response_parts:
        response_parts.append(
            "I couldn't retrieve the requested business information."
        )

    return {
        "final_response": "\n\n".join(response_parts),
    }

def start_sequential(state: AgentState) -> dict[str, Any]:
    """Initialize ordered execution."""
    plan = state.get("execution_plan", {})
    order = plan.get("execution_order") or state.get("active_agents", [])

    return {
        "sequential_order": list(order),
        "current_step": 0,
        "handoff_count": 0,
        "handoff_request": None,
    }

def run_sequential_agent(domain_agents):
    """Run the current sequential agent, passing prior results forward."""

    async def run(state: AgentState) -> dict[str, Any]:
        order = list(state.get("sequential_order", []))
        step = state.get("current_step", 0)

        if step >= len(order):
            return {}

        agent_name = order[step]

        if agent_name not in DOMAIN_NAMES:
            return {
                "errors": {
                    agent_name: f"Invalid handoff target: {agent_name}"
                },
                "agent_status": {agent_name: "failed"},
                "current_step": step + 1,
                "handoff_request": None,
            }

        try:
            agent = domain_agents[agent_name]

            # Get the focused task created by the supervisor.
            task = state["agent_tasks"][agent_name]

            previous_results = state.get("domain_results", {})

            task_input = {
                "previous_results": previous_results,
                "handoff_request": state.get("handoff_request"),
            }

            # Explicitly tell the next agent how to use previous results.
            if previous_results:
                task += (
                    "\n\nUse the results from the previous agent(s) "
                    "provided below. Do not repeat their analysis. "
                    "Use the product names and other relevant information "
                    "from those results to complete your task. "
                    "Do not ask the user for information already provided."
                )

            agent_input = build_agent_input(
                state=state,
                agent_name=agent_name,
                task=task,
                task_input=task_input,
            )

            result = await agent.ainvoke(
                agent_input,
                config={"recursion_limit": 15},
            )

            domain_result = (
                result.get("domain_results", {}).get(agent_name)
            )

            if not domain_result:
                raise ValueError(
                    f"{agent_name} agent returned no domain result."
                )

            update: dict[str, Any] = {
                "domain_results": {agent_name: domain_result},
                "agent_status": {agent_name: "completed"},
                "current_step": step + 1,
                "handoff_request": None,
            }

            # Optional handoff contract:
            # agent returns {"handoff_request": {"to_agent": "...",
            # "reason": "...", "input": {...}}}
            handoff = result.get("handoff_request")

            if handoff:
                target = handoff.get("to_agent")
                handoff_count = state.get("handoff_count", 0)

                if target not in DOMAIN_NAMES:
                    raise ValueError(
                        f"Invalid handoff target: {target}"
                    )

                if handoff_count >= MAX_HANDOFFS:
                    raise ValueError("Maximum handoff count exceeded.")

                if target not in order:
                    order.insert(step + 1, target)

                update.update({
                    "sequential_order": order,
                    "handoff_count": handoff_count + 1,
                    "handoff_request": handoff,
                })

            return update

        except Exception as exc:
            return {
                "errors": {
                    agent_name: f"{type(exc).__name__}: {exc}"
                },
                "agent_status": {agent_name: "failed"},
                "current_step": step + 1,
                "handoff_request": None,
            }

    return run


def route_after_sequential(state: AgentState):
    """Continue to the next ordered agent, or collect results."""
    if state.get("current_step", 0) < len(
        state.get("sequential_order", [])
    ):
        return "run_sequential_agent"

    return "collect_results"

def build_supervisor_graph(
    domain_agents: Mapping[str, Any],
):
    """Build the NEXORA supervisor orchestration graph."""

    if set(domain_agents) != DOMAIN_NAMES:
        raise ValueError(
            "Exactly four domain agents are required: "
            "sales, finance, operations, inventory."
        )

    graph = StateGraph(AgentState)

    graph.add_node("route_request", route_request)
    graph.add_node(
        "run_domain_agent",
        create_domain_worker(domain_agents),
    )
    graph.add_node("start_sequential", start_sequential)
    graph.add_node(
        "plan_sequential_handoff",
        plan_sequential_handoff,
    )
    graph.add_node(
        "run_sequential_agent",
        run_sequential_agent(domain_agents),
    )
    graph.add_node("collect_results", collect_results)

    graph.add_edge(START, "route_request")

    def choose_execution_path(state: AgentState):
        plan = state.get("execution_plan", {})
        strategy = plan.get("strategy", "none")

        if strategy == "parallel":
            return dispatch_agents(state)

        if strategy == "sequential":
            return "start_sequential"

        if strategy == "single":
            # Use the existing Send-based worker for one selected agent.
            return dispatch_agents(state)

        return END

    graph.add_conditional_edges(
        "route_request",
        choose_execution_path,
    )

    # Existing parallel/single path.
    graph.add_edge("run_domain_agent", "collect_results")

    # New sequential path.
    graph.add_edge(
        "start_sequential",
        "run_sequential_agent",
    )

    # After each agent finishes, let the Supervisor check completion
    # and create the next task using the results collected so far.
    graph.add_edge(
        "run_sequential_agent",
        "plan_sequential_handoff",
    )

    graph.add_conditional_edges(
        "plan_sequential_handoff",
        route_after_sequential,
        {
            "run_sequential_agent": "run_sequential_agent",
            "collect_results": "collect_results",
        },
    )

    graph.add_edge("collect_results", END)

    return graph.compile(checkpointer=checkpointer)