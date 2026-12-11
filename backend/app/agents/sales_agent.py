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
                    if isinstance(item, dict) and item.get("type") == "text"
                )

            return str(content)

    return ""


def build_sales_agent(sales_tools: Sequence[BaseTool]):
    """Build the Sales agent using only its supplied MCP-backed tools."""
    if not sales_tools:
        raise ValueError("Sales agent requires at least one Sales MCP tool.")

    tools = list(sales_tools)
    llm = get_llm("sales", tools=tools)

    # The system prompt is prepended on every call instead of being
    # stored in state, so it never duplicates across tool-call loops.
    system_message = SystemMessage(
        content=build_domain_system_prompt("sales")
    )

    async def call_sales_llm(state: AgentState) -> dict[str, Any]:
        response = await llm.ainvoke(
            [system_message, *state["messages"]]
        )
        return {"messages": [response]}

    def save_sales_result(state: AgentState) -> dict[str, Any]:
        answer = _get_answer(state["messages"])

        return {
            "domain_results": {
                "sales": {
                    "answer": answer,
                    "status": "completed",
                }
            },
            "final_response": answer,
        }

    graph = StateGraph(AgentState)

    graph.add_node("sales_agent", call_sales_llm)
    graph.add_node("sales_tools", ToolNode(tools, handle_tool_errors=True))
    graph.add_node("save_sales_result", save_sales_result)

    graph.set_entry_point("sales_agent")

    graph.add_conditional_edges(
        "sales_agent",
        tools_condition,
        {
            "tools": "sales_tools",
            END: "save_sales_result",
        },
    )

    graph.add_edge("sales_tools", "sales_agent")
    graph.add_edge("save_sales_result", END)

    return graph.compile()