from collections.abc import Sequence
from typing import Any

from langchain_core.messages import AIMessage, SystemMessage
from langchain_core.tools import BaseTool
from langgraph.graph import END, StateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from app.agents.prompts import build_domain_system_prompt
from app.agents.state import AgentState
from app.llm.factory import get_llm


def _get_answer(messages: list[Any]) -> str:
    """Get the latest assistant response that isn't a tool-call request."""
    for message in reversed(messages):
        if isinstance(message, AIMessage) and not message.tool_calls:
            content = message.content

            if isinstance(content, str):
                return content

            if isinstance(content, list):
                return "\n".join(
                    item.get("text", "")
                    for item in content
                    if isinstance(item, dict)
                    and item.get("type") == "text"
                )

            return str(content)

    return ""


def build_finance_agent(finance_tools: Sequence[BaseTool]):
    """Build the Finance agent using only its supplied MCP-backed tools."""
    if not finance_tools:
        raise ValueError(
            "Finance agent requires at least one Finance MCP tool."
        )

    tools = list(finance_tools)
    llm = get_llm("finance", tools=tools)

    # The system prompt is prepended on every call instead of being
    # stored in state, so it never duplicates across tool-call loops.
    system_message = SystemMessage(
        content=build_domain_system_prompt("finance")
    )

    async def call_finance_llm(
        state: AgentState,
    ) -> dict[str, Any]:
        response = await llm.ainvoke(
            [system_message, *state["messages"]]
        )
        return {"messages": [response]}

    def save_finance_result(
        state: AgentState,
    ) -> dict[str, Any]:
        answer = _get_answer(state["messages"])

        return {
            "domain_results": {
                "finance": {
                    "answer": answer,
                    "status": "completed",
                }
            },
            "final_response": answer,
        }

    graph = StateGraph(AgentState)

    graph.add_node("finance_agent", call_finance_llm)
    graph.add_node("finance_tools", ToolNode(tools, handle_tool_errors=True))
    graph.add_node("save_finance_result", save_finance_result)

    graph.set_entry_point("finance_agent")

    graph.add_conditional_edges(
        "finance_agent",
        tools_condition,
        {
            "tools": "finance_tools",
            END: "save_finance_result",
        },
    )

    graph.add_edge("finance_tools", "finance_agent")
    graph.add_edge("save_finance_result", END)

    return graph.compile()