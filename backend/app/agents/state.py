from typing import Annotated, Any, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


def merge_results(
    existing: dict[str, Any] | None,
    updates: dict[str, Any] | None,
) -> dict[str, Any]:
    """Merge domain results without overwriting other agents' results."""
    return {**(existing or {}), **(updates or {})}


class AgentState(TypedDict, total=False):
    # Conversation
    messages: Annotated[list[AnyMessage], add_messages]

    # Trusted context supplied by the authenticated backend.
    # Never populate these fields from LLM-generated text.
    user_id: str
    role: str
    permissions: list[str]

    # Orchestration fields shared by domain agents and supervisor
    active_agents: list[str]
    domain_results: Annotated[dict[str, Any], merge_results]
    errors: Annotated[dict[str, str], merge_results]

    # A domain agent can request a handoff; the supervisor decides what to do.
    handoff_to: str | None
    final_response: str | None