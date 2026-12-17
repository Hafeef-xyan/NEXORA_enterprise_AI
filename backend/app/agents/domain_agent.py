"""One builder for every NEXORA domain agent.

Each domain agent is the same small LangGraph loop:

    agent (LLM with tools) -> tools -> agent -> ... -> save_result

Only three things differ per domain: its name, its system prompt and
its MCP tools. Building them all here keeps their behaviour identical
and gives one place for the safety limits:

- a cap on tool calls per task, and
- a loop guard: a tool call identical to one that already failed, or
  a third call of a tool that has failed twice (with any arguments),
  is not run. Small local models tend to retry a failing call with
  small changes to its arguments.

When a limit is hit, the agent is asked once, without tools, to answer
from what it already has.
"""

import json
from collections.abc import Mapping, Sequence
from typing import Any

from langchain_core.messages import (
    AIMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode

from app.agents.mcp_tools import CONVERSATION_CONFIG_KEY, USER_CONFIG_KEY
from app.agents.prompts import DOMAIN_NAMES, build_domain_system_prompt
from app.agents.state import AgentState
from app.core.config import settings
from app.guardrails.grounding import check_figures
from app.llm.factory import get_llm


STOP_INSTRUCTION = (
    "Tool use has stopped for this task ({reason}). Do not call any "
    "more tools. Answer now using only the tool results above. State "
    "clearly what could not be retrieved and why."
)

SKIPPED_TOOL_RESULT = (
    "Not executed: {reason}. Do not call tools again for this task."
)


def data_grounding(state: Mapping[str, Any], answer: str) -> dict[str, Any] | None:
    """Check the answer's figures against the tool results the agent
    read in this task. None when it read no data: nothing to check."""

    data = [
        str(message.content)
        for message in state.get("messages") or []
        if isinstance(message, ToolMessage) and getattr(message, "status", "success") != "error"
    ]
    if not data:
        return None
    question = " ".join(
        str(message.content)
        for message in state.get("messages") or []
        if isinstance(message, HumanMessage)
    )
    return check_figures(answer, data, question=question).as_dict()


def get_answer_text(messages: Sequence[Any]) -> str:
    """Return the latest assistant answer that is not a tool-call request."""

    for message in reversed(messages):
        if isinstance(message, AIMessage) and not message.tool_calls:
            content = message.content

            if isinstance(content, str):
                return content

            if isinstance(content, list):
                return "\n".join(
                    item.get("text", "")
                    for item in content
                    if isinstance(item, dict) and item.get("type") == "text"
                )

            return str(content)

    return ""


def _call_key(name: str, args: Mapping[str, Any]) -> str:
    """A stable key for a tool call, used to spot repeated calls."""
    return f"{name}:{json.dumps(args, sort_keys=True, default=str)}"


def _tool_call_stop_reason(messages: Sequence[Any]) -> str | None:
    """Return why the pending tool calls must not run, or None if they may.

    Looks at the latest AIMessage's tool calls against the history of
    this task: the total number of calls so far, and calls with the
    same name and arguments that already returned an error.
    """

    last = messages[-1] if messages else None

    if not isinstance(last, AIMessage) or not last.tool_calls:
        return None

    # Calls made before the pending ones, and which of them failed.
    calls_by_id: dict[str, tuple[str, str]] = {}
    failed_keys: set[str] = set()
    failures_by_tool: dict[str, int] = {}

    for message in messages[:-1]:
        if isinstance(message, AIMessage):
            for call in message.tool_calls:
                calls_by_id[call["id"]] = (
                    call["name"],
                    _call_key(call["name"], call["args"]),
                )
        elif (
            isinstance(message, ToolMessage)
            and message.status == "error"
            and message.tool_call_id in calls_by_id
        ):
            name, key = calls_by_id[message.tool_call_id]
            failed_keys.add(key)
            failures_by_tool[name] = failures_by_tool.get(name, 0) + 1

    pending = last.tool_calls

    if len(calls_by_id) + len(pending) > settings.AGENT_MAX_TOOL_CALLS:
        return (
            f"the limit of {settings.AGENT_MAX_TOOL_CALLS} tool calls "
            "per task was reached"
        )

    for call in pending:
        if _call_key(call["name"], call["args"]) in failed_keys:
            return (
                f"{call['name']} was called again with the same "
                "arguments after it had already failed"
            )
        failures = failures_by_tool.get(call["name"], 0)
        if failures >= settings.AGENT_MAX_FAILURES_PER_TOOL:
            return (
                f"{call['name']} already failed {failures} times "
                "in this task"
            )

    return None


def user_from_state(state: Mapping[str, Any]) -> dict[str, Any]:
    """The trusted caller, as set by the API in the graph input."""

    return {
        "user_id": state.get("user_id") or "",
        "username": state.get("username") or "",
        "role": state.get("role") or "",
        "permissions": list(state.get("permissions") or []),
        # Passed on as is; the tool wrapper refuses a missing or
        # malformed scope.
        "branch_scope": state.get("branch_scope"),
        "access_level": state.get("access_level") or "",
    }


def build_domain_agent(domain: str, tools: Sequence[BaseTool]):
    """Build one domain agent that can use only the given MCP tools."""

    if domain not in DOMAIN_NAMES:
        raise ValueError(
            f"Unknown domain {domain!r}. "
            f"Available domains: {', '.join(sorted(DOMAIN_NAMES))}"
        )

    if not tools:
        raise ValueError(
            f"{domain} agent requires at least one MCP tool."
        )

    tools = list(tools)
    tool_llm = get_llm(domain, tools=tools)
    # Same model without tools, for the forced final answer.
    answer_llm = get_llm(domain)

    # The system prompt is prepended on every call instead of being
    # stored in state, so it never duplicates across tool-call loops.
    system_message = SystemMessage(
        content=build_domain_system_prompt(domain)
    )

    # Nodes take the run config and pass it to the model explicitly:
    # on Python 3.10 async code does not inherit it, and without it
    # LangGraph cannot stream the model's tokens to the client.
    async def call_llm(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        response = await tool_llm.ainvoke(
            [system_message, *state["messages"]],
            config=config,
        )
        return {"messages": [response]}

    def route_after_llm(state: AgentState) -> str:
        last = state["messages"][-1]

        if not isinstance(last, AIMessage) or not last.tool_calls:
            return "save_result"

        if _tool_call_stop_reason(state["messages"]):
            return "stop_tools"

        return "tools"

    async def stop_tools(state: AgentState, config: RunnableConfig) -> dict[str, Any]:
        """Skip the pending tool calls and force a final answer."""

        messages = state["messages"]
        reason = _tool_call_stop_reason(messages) or "a safety limit"
        pending = messages[-1].tool_calls

        # Every tool call needs a matching ToolMessage, or the next
        # model call is rejected as an incomplete conversation.
        skipped = [
            ToolMessage(
                content=SKIPPED_TOOL_RESULT.format(reason=reason),
                tool_call_id=call["id"],
                name=call["name"],
                status="error",
            )
            for call in pending
        ]

        response = await answer_llm.ainvoke(
            [
                system_message,
                *messages,
                *skipped,
                HumanMessage(content=STOP_INSTRUCTION.format(reason=reason)),
            ],
            config=config,
        )

        # A model without tools cannot request tools, but guard anyway
        # so save_result always finds a plain answer.
        if isinstance(response, AIMessage) and response.tool_calls:
            response = AIMessage(content=str(response.content))

        return {"messages": [*skipped, response]}

    tool_node = ToolNode(tools, handle_tool_errors=True)

    async def run_tools(
        state: AgentState,
        config: RunnableConfig,
    ) -> dict[str, Any]:
        """Run the pending tool calls on behalf of the current user.

        The user goes into the run config, where the MCP tool wrapper
        reads it to check permissions. Tools never take the user from
        model-written arguments.
        """

        tool_config: RunnableConfig = {
            **config,
            "configurable": {
                **(config.get("configurable") or {}),
                USER_CONFIG_KEY: user_from_state(state),
                CONVERSATION_CONFIG_KEY: state.get("conversation_id"),
            },
        }

        return await tool_node.ainvoke(state, config=tool_config)

    def save_result(state: AgentState) -> dict[str, Any]:
        answer = get_answer_text(state["messages"])

        return {
            "domain_results": {
                domain: {
                    "answer": answer,
                    "status": "completed",
                    "grounding": data_grounding(state, answer),
                }
            },
            "final_response": answer,
        }

    graph = StateGraph(AgentState)

    graph.add_node("agent", call_llm)
    graph.add_node("tools", run_tools)
    graph.add_node("stop_tools", stop_tools)
    graph.add_node("save_result", save_result)

    graph.set_entry_point("agent")

    graph.add_conditional_edges(
        "agent",
        route_after_llm,
        {
            "tools": "tools",
            "stop_tools": "stop_tools",
            "save_result": "save_result",
        },
    )

    graph.add_edge("tools", "agent")
    graph.add_edge("stop_tools", "save_result")
    graph.add_edge("save_result", END)

    return graph.compile(name=f"{domain}_agent")


def build_domain_agents(
    tools_by_domain: Mapping[str, Sequence[BaseTool]],
) -> dict[str, Any]:
    """Build every domain agent from its domain's MCP tools."""

    missing = DOMAIN_NAMES - set(tools_by_domain)

    if missing:
        raise ValueError(f"No tools supplied for: {sorted(missing)}")

    return {
        domain: build_domain_agent(domain, tools_by_domain[domain])
        for domain in sorted(DOMAIN_NAMES)
    }
