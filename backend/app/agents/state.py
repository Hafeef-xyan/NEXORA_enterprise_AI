from typing import Annotated, Any, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


ExecutionStatus = Literal[
    "pending",
    "running",
    "completed",
    "failed",
]


class ExecutionStep(TypedDict, total=False):
    task_id: str
    agent: str
    task: str
    input: dict[str, Any]
    depends_on: list[str]
    status: ExecutionStatus
    result: Any
    error: str


class HandoffRequest(TypedDict, total=False):
    from_agent: str
    to_agent: str
    reason: str
    task: str
    input: dict[str, Any]


RESET_STATE_KEY = "__reset__"


def merge_results(
    existing: dict[str, Any] | None,
    updates: dict[str, Any] | None,
) -> dict[str, Any]:
    if updates is None:
        return {}

    if RESET_STATE_KEY in updates:
        return {
            key: value
            for key, value in updates.items()
            if key != RESET_STATE_KEY
        }

    return {
        **(existing or {}),
        **(updates or {}),
    }


class AgentState(TypedDict, total=False):

    # Conversation
    messages: Annotated[list[AnyMessage], add_messages]
    user_query: str

    # Focused task given to one agent by the supervisor.
    task: str

    # Trusted authentication context, set by the API from the verified
    # token. Never written by a model.
    user_id: str
    username: str
    role: str
    permissions: list[str]
    # Branches whose business data the user may read: "all" or a list
    # of branch ids (BranchScope.to_claim). Missing means none.
    branch_scope: str | list[int]
    access_level: str
    conversation_id: str

    # Domains the routing plan wanted but the user may not access.
    access_denied: list[str]

    # Supervisor orchestration
    active_agents: list[str]
    execution_plan: dict[str, Any]
    execution_mode: Literal[
        "single",
        "parallel",
        "sequential",
        "none",
    ]

    # Existing execution state
    current_step: int
    completed_agents: list[str]

    # Task-level execution
    agent_tasks: dict[str, str]
    task_queue: list[ExecutionStep]
    current_task: ExecutionStep | None
    task_results: Annotated[
        dict[str, Any],
        merge_results,
    ]
    execution_history: list[ExecutionStep]

    # Domain execution results
    domain_results: Annotated[
        dict[str, Any],
        merge_results,
    ]

    agent_status: Annotated[
        dict[str, str],
        merge_results,
    ]

    errors: Annotated[
        dict[str, str],
        merge_results,
    ]

    # Milliseconds each agent ran this turn, kept with the answer.
    agent_ms: Annotated[
        dict[str, int],
        merge_results,
    ]

    # Sequential execution and handoffs
    sequential_steps: list[ExecutionStep]
    sequential_order: list[str]
    handoff_request: HandoffRequest | None
    handoff_count: int

    # Clarification handling
    pending_request: str | None
    pending_clarification: str | None

    # Final answer
    final_response: str | None