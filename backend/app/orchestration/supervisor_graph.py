import asyncio
import json
import logging
import time
from collections.abc import Mapping
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.runnables.config import set_config_context
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Send, interrupt

from app.agents.result_budget import compact_agent_results
from app.agents.state import AgentState
from app.agents.supervisor import (
    denied_domains_text,
    plan_sequential_handoff,
    route_request,
    synthesize_results,
)
from app.auth.rbac import domain_permission
from app.core.config import settings
from app.core.metrics import GUARDRAIL_TRIGGERS
from app.guardrails.output import mask_sensitive

# Interrupt types: what the paused graph is waiting for.
CLARIFICATION = "clarification"
CONFIRM_SENSITIVE = "confirm_sensitive"


def pause_for_user(value: dict[str, Any], config: RunnableConfig) -> Any:
    """LangGraph interrupt(): pause the graph and return the user's reply.

    interrupt() reads the run config from a context variable. It is set
    here from the config LangGraph passes to the node, so the pause
    works however the node was scheduled (Python 3.10, which this code
    first ran on, did not carry the context into async nodes).
    """

    with set_config_context(config) as context:
        return context.run(interrupt, value)


CONFIRM_SENSITIVE_MESSAGE = (
    "This answer contains personal contact details (emails or phone "
    "numbers). Do you want to see them? Reply yes or no."
)

logger = logging.getLogger(__name__)

MAX_HANDOFFS = 3

# Tag on every LLM call made inside a domain agent: "nexora_agent:sales".
AGENT_TAG_PREFIX = "nexora_agent:"

DOMAIN_NAMES = {
    "sales",
    "finance",
    "operations",
    "inventory",
    "hr",
    "knowledge",
}

# The data agents. The API always adds "knowledge" too.
REQUIRED_AGENTS = DOMAIN_NAMES - {"knowledge"}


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
        message_content += "\n\nResults from previous agent(s):\n" + json.dumps(
            compact_agent_results(
                previous_results,
                settings.PREVIOUS_RESULTS_MAX_CHARS,
            ),
            indent=2,
            default=str,
            # Keep ₹ and other non-ASCII as is: escaped \u20b9
            # gets copied into answers by the model.
            ensure_ascii=False,
        )

    handoff_request = task_input.get("handoff_request")

    if handoff_request:
        message_content += "\n\nHandoff instructions:\n" + json.dumps(
            handoff_request,
            indent=2,
            default=str,
            ensure_ascii=False,
        )

    return {
        "messages": [HumanMessage(content=message_content)],
        # Trusted caller and conversation, for the tool permission
        # check and the audit log.
        "user_id": state.get("user_id", ""),
        "username": state.get("username", ""),
        "role": state.get("role", ""),
        "permissions": state.get("permissions", []),
        # No scope in state means no branch, never every branch.
        "branch_scope": state.get("branch_scope", []),
        "access_level": state.get("access_level", ""),
        "conversation_id": state.get("conversation_id", ""),
        "task": task,
        "task_input": task_input,
    }


def require_agent_access(state: AgentState, agent_name: str) -> None:
    """Refuse to run a domain agent the user may not use.

    The supervisor already removes such agents from the plan; this
    check stops one from running if a plan or handoff adds it anyway.
    """

    if domain_permission(agent_name) not in (state.get("permissions") or []):
        raise PermissionError(f"the user may not access {agent_name} data")


def domain_agent_config(
    agent_name: str,
    parent_config: RunnableConfig | None,
) -> RunnableConfig:
    """Config for one domain agent run.

    Carries the parent run's callbacks, so LangGraph's message stream
    (and tracing) sees the agent's LLM calls and can stream its answer
    word by word. Not the parent's "configurable": the agent graph has
    no checkpointer and must not write into the conversation's thread.
    """

    config: RunnableConfig = {
        "recursion_limit": 15,
        "tags": [f"{AGENT_TAG_PREFIX}{agent_name}"],
        "metadata": {"nexora_agent": agent_name},
    }
    callbacks = (parent_config or {}).get("callbacks")
    if callbacks is not None:
        config["callbacks"] = callbacks
    return config


async def invoke_domain_agent(
    agent: Any,
    agent_name: str,
    agent_input: dict[str, Any],
    parent_config: RunnableConfig | None = None,
) -> dict[str, Any]:
    """Run one domain agent with a time limit.

    Without a limit, one slow agent (or a stuck local model) holds the
    whole request open. On timeout the agent is reported as failed and
    the other agents' results are still used.
    """
    try:
        return await asyncio.wait_for(
            agent.ainvoke(
                agent_input,
                config=domain_agent_config(agent_name, parent_config),
            ),
            timeout=settings.AGENT_TIMEOUT_SECONDS,
        )
    except TimeoutError as exc:
        raise TimeoutError(
            f"{agent_name} agent did not finish within {settings.AGENT_TIMEOUT_SECONDS:.0f} seconds"
        ) from exc


def dispatch_agents(state: AgentState):
    """Dispatch one task per selected domain agent."""

    active_agents = state.get("active_agents", [])

    if not active_agents:
        return "finalize_turn"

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


def _timed(agent_name: str, started: float, update: dict[str, Any]) -> dict[str, Any]:
    """Add how long the agent ran to its state update."""

    ms = round((time.monotonic() - started) * 1000)
    return {**update, "agent_ms": {agent_name: ms}}


def _agent_name(state: Mapping[str, object]) -> str:
    """The agent a worker runs: Send adds it to the state it passes."""

    return str(state["_agent_name"])


def create_domain_worker(domain_agents):
    """Create a worker that invokes the selected domain agent."""

    async def run_domain_agent(
        state: AgentState,
        config: RunnableConfig,
    ) -> dict[str, Any]:
        agent_name = _agent_name(state)

        try:
            require_agent_access(state, agent_name)
            agent = domain_agents[agent_name]
            # Pass the existing trusted context to the domain agent.
            task = state["agent_tasks"][agent_name]

            agent_input = build_agent_input(
                state=state,
                agent_name=agent_name,
                task=task,
            )

            result = await invoke_domain_agent(
                agent,
                agent_name,
                agent_input,
                parent_config=config,
            )

            domain_result = result.get("domain_results", {}).get(agent_name)

            if not domain_result:
                raise ValueError(f"{agent_name} agent returned no domain result.")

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
                    agent_name: (f"{type(exc).__name__}: {exc}"),
                },
                "agent_status": {
                    agent_name: "failed",
                },
            }

    async def timed_domain_agent(
        state: AgentState,
        config: RunnableConfig,
    ) -> dict[str, Any]:
        started = time.monotonic()
        update = await run_domain_agent(state, config)
        return _timed(_agent_name(state), started, update)

    return timed_domain_agent


async def collect_results(
    state: AgentState,
    config: RunnableConfig,
) -> dict[str, Any]:
    """Collect domain results and synthesize the final response."""
    return await synthesize_results(state, config)


EMPTY_TURN_RESPONSE = "I couldn't produce a response for this request. Please try again."


async def finalize_turn(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Record the final answer in the conversation.

    Every path through the graph ends here, so each turn stores the
    assistant's answer as an AIMessage. The checkpointer keeps it per
    thread, and the Supervisor uses it to understand follow-up
    questions on the next turn.
    """
    response = (state.get("final_response") or "").strip()

    if not response:
        response = EMPTY_TURN_RESPONSE

    # Part of the question needed data the user may not access: the
    # allowed agents answered, so say what was left out.
    denied = state.get("access_denied") or []
    strategy = (state.get("execution_plan") or {}).get("strategy", "none")

    if denied and strategy != "none":
        response += (
            "\n\nNote: you don't have access to "
            + denied_domains_text(denied)
            + " data, so that part of your question was not answered."
        )

    # Last check before the answer is stored and returned: personal
    # data the user may not see (see app/guardrails/output.py).
    permissions = state.get("permissions") or []
    unmasked = response
    allowed = mask_sensitive(response, permissions)
    without_contacts = mask_sensitive(response, [])

    if settings.PII_CONFIRMATION_REQUIRED and allowed != without_contacts:
        # The user may see contact details, but they are shown only
        # after the user confirms. The graph pauses here; the reply
        # (True / False) resumes it. This node is cheap and
        # deterministic, so LangGraph re-running it on resume is fine.
        approved = pause_for_user(
            {
                "type": CONFIRM_SENSITIVE,
                "message": CONFIRM_SENSITIVE_MESSAGE,
                "preview": without_contacts,
            },
            config,
        )
        response = allowed if approved is True else without_contacts
        GUARDRAIL_TRIGGERS.labels(guardrail="contact_confirmation").inc()
    else:
        response = allowed

    # Counted here, after any pause: LangGraph runs this node again when
    # the user answers the confirmation, and only that run gets here.
    if response != unmasked:
        GUARDRAIL_TRIGGERS.labels(guardrail="answer_masked").inc()
    if denied and strategy != "none":
        GUARDRAIL_TRIGGERS.labels(guardrail="domain_denied").inc()

    return {
        "final_response": response,
        "messages": [AIMessage(content=response)],
    }


async def ask_clarification(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
    """Pause until the user answers the Supervisor's question.

    route_request already stored the question. The user's reply comes
    back as the resume value and is added to the conversation; the
    graph then routes again with the original request plus the reply.
    """

    reply = pause_for_user(
        {
            "type": CLARIFICATION,
            "message": state.get("pending_clarification") or "",
        },
        config,
    )
    return {"messages": [HumanMessage(content=str(reply))]}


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

    async def run(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        order = list(state.get("sequential_order", []))
        step = state.get("current_step", 0)

        if step >= len(order):
            return {}

        agent_name = order[step]

        if agent_name not in DOMAIN_NAMES:
            return {
                "errors": {agent_name: f"Invalid handoff target: {agent_name}"},
                "agent_status": {agent_name: "failed"},
                "current_step": step + 1,
                "handoff_request": None,
            }

        try:
            require_agent_access(state, agent_name)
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
            # The message carries the instructions above; "task" stays
            # the supervisor's focused task (the knowledge agent
            # searches with it).
            agent_input["task"] = state["agent_tasks"][agent_name]

            result = await invoke_domain_agent(
                agent,
                agent_name,
                agent_input,
                parent_config=config,
            )

            domain_result = result.get("domain_results", {}).get(agent_name)

            if not domain_result:
                raise ValueError(f"{agent_name} agent returned no domain result.")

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
                    raise ValueError(f"Invalid handoff target: {target}")

                if handoff_count >= MAX_HANDOFFS:
                    raise ValueError("Maximum handoff count exceeded.")

                if target not in order:
                    order.insert(step + 1, target)

                update.update(
                    {
                        "sequential_order": order,
                        "handoff_count": handoff_count + 1,
                        "handoff_request": handoff,
                    }
                )

            return update

        except Exception as exc:
            return {
                "errors": {agent_name: f"{type(exc).__name__}: {exc}"},
                "agent_status": {agent_name: "failed"},
                "current_step": step + 1,
                "handoff_request": None,
            }

    async def timed(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        order = list(state.get("sequential_order", []))
        step = state.get("current_step", 0)
        started = time.monotonic()
        update = await run(state, config)
        if step >= len(order):
            return update
        return _timed(order[step], started, update)

    return timed


def route_after_sequential(state: AgentState):
    """Continue to the next ordered agent, or collect results."""
    if state.get("current_step", 0) < len(state.get("sequential_order", [])):
        return "run_sequential_agent"

    return "collect_results"


def build_supervisor_graph(
    domain_agents: Mapping[str, Any],
    checkpointer: BaseCheckpointSaver | None = None,
):
    """Build the NEXORA supervisor orchestration graph.

    The checkpointer stores each conversation by thread_id. The API
    passes a Postgres-backed one; scripts and tests get an in-memory
    one by default.
    """

    if checkpointer is None:
        checkpointer = MemorySaver()

    unknown = set(domain_agents) - DOMAIN_NAMES
    missing = REQUIRED_AGENTS - set(domain_agents)

    if unknown or missing:
        raise ValueError(f"Invalid agents. Missing: {sorted(missing)}. Unknown: {sorted(unknown)}.")

    if "knowledge" not in domain_agents:
        # Scripts that only test the data agents may skip the
        # knowledge agent (it loads large models). A request routed
        # to it then fails like any unavailable agent.
        logger.warning("Supervisor graph built without the knowledge agent")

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
    graph.add_node("finalize_turn", finalize_turn)
    graph.add_node("ask_clarification", ask_clarification)

    graph.add_edge(START, "route_request")

    def choose_execution_path(state: AgentState):
        plan = state.get("execution_plan", {})
        strategy = plan.get("strategy", "none")

        if plan.get("clarify"):
            return "ask_clarification"

        if strategy == "parallel":
            return dispatch_agents(state)

        if strategy == "sequential":
            return "start_sequential"

        if strategy == "single":
            # Use the existing Send-based worker for one selected agent.
            return dispatch_agents(state)

        # Unsupported or routing failure:
        # the router already wrote final_response.
        return "finalize_turn"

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

    # The user's answer to a clarification question: route again.
    graph.add_edge("ask_clarification", "route_request")

    graph.add_edge("collect_results", "finalize_turn")
    graph.add_edge("finalize_turn", END)

    return graph.compile(checkpointer=checkpointer)
