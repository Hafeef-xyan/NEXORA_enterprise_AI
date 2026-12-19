"""Agent tool calls: wildcard arguments and the loop guard.

qwen3:8b tends to pass "*" or "all" for a filter it doesn't need, then
retry a failing call with small changes. Both used to end in a lost
answer; these tests pin the fixes. No database or model needed.
"""

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import StructuredTool
from pydantic import ValidationError

from app.agents.domain_agent import _tool_call_stop_reason
from app.agents.mcp_tools import _make_args_schema, is_wildcard
from app.core.config import settings

SCHEMA = {
    "type": "object",
    "properties": {
        "start_date": {"type": "string"},
        "branch_name": {"type": "string", "default": None},
        "limit": {"type": "integer", "default": 10},
    },
    "required": ["start_date"],
}


@pytest.mark.parametrize("value", ["*", "all", " ALL ", "any", "", "None", "n/a"])
def test_wildcards_are_recognised(value):
    assert is_wildcard(value)


@pytest.mark.parametrize("value", ["Kochi", "allspice", 0, None, "*Kochi"])
def test_real_values_are_not_wildcards(value):
    assert not is_wildcard(value)


def test_a_wildcard_in_an_optional_argument_means_no_filter():
    args_model = _make_args_schema("get_branch_revenue", SCHEMA)

    args = args_model.model_validate(
        {"start_date": "2017-01-01", "branch_name": "*", "limit": "all"}
    )

    assert args.branch_name is None
    assert args.limit == 10


def test_a_required_argument_keeps_its_value():
    args_model = _make_args_schema("get_branch_revenue", SCHEMA)

    assert args_model.model_validate({"start_date": "*"}).start_date == "*"
    with pytest.raises(ValidationError):
        args_model.model_validate({"branch_name": "Kochi"})


@pytest.mark.anyio
async def test_the_tool_receives_the_default_not_the_wildcard():
    received = {}

    async def call(**arguments):
        received.update(arguments)
        return "ok"

    tool = StructuredTool.from_function(
        coroutine=call,
        name="get_branch_revenue",
        description="Revenue by branch.",
        args_schema=_make_args_schema("get_branch_revenue", SCHEMA),
    )

    await tool.ainvoke({"start_date": "2017-01-01", "branch_name": "*", "limit": "ALL"})

    assert received["start_date"] == "2017-01-01"
    assert received.get("branch_name") is None
    assert received.get("limit", 10) == 10


# --- Loop guard ---------------------------------------------------------------


def call(call_id: str, name: str, **args) -> dict:
    return {"id": call_id, "name": name, "args": args}


def failed(call_id: str, name: str) -> ToolMessage:
    return ToolMessage(content="Error: bad branch", tool_call_id=call_id, name=name, status="error")


def ok(call_id: str, name: str) -> ToolMessage:
    return ToolMessage(content="{}", tool_call_id=call_id, name=name)


def test_a_first_retry_with_new_arguments_may_run():
    messages = [
        HumanMessage(content="Revenue?"),
        AIMessage(content="", tool_calls=[call("1", "get_branch_revenue", branch_name="Kochi*")]),
        failed("1", "get_branch_revenue"),
        AIMessage(content="", tool_calls=[call("2", "get_branch_revenue", branch_name="Kochi")]),
    ]
    assert _tool_call_stop_reason(messages) is None


def test_the_same_failing_call_never_runs_twice():
    messages = [
        HumanMessage(content="Revenue?"),
        AIMessage(content="", tool_calls=[call("1", "get_branch_revenue", branch_name="X")]),
        failed("1", "get_branch_revenue"),
        AIMessage(content="", tool_calls=[call("2", "get_branch_revenue", branch_name="X")]),
    ]
    assert "same arguments" in _tool_call_stop_reason(messages)


def test_a_tool_that_failed_twice_is_not_called_again_with_any_arguments():
    messages = [
        HumanMessage(content="Revenue?"),
        AIMessage(content="", tool_calls=[call("1", "get_branch_revenue", branch_name="A")]),
        failed("1", "get_branch_revenue"),
        AIMessage(content="", tool_calls=[call("2", "get_branch_revenue", branch_name="B")]),
        failed("2", "get_branch_revenue"),
        AIMessage(content="", tool_calls=[call("3", "get_branch_revenue", branch_name="C")]),
    ]
    reason = _tool_call_stop_reason(messages)
    assert (
        reason
        == f"get_branch_revenue already failed {settings.AGENT_MAX_FAILURES_PER_TOOL} times in this task"
    )


def test_other_tools_stay_available_after_one_fails_twice():
    messages = [
        HumanMessage(content="Revenue?"),
        AIMessage(content="", tool_calls=[call("1", "get_branch_revenue", branch_name="A")]),
        failed("1", "get_branch_revenue"),
        AIMessage(content="", tool_calls=[call("2", "get_branch_revenue", branch_name="B")]),
        failed("2", "get_branch_revenue"),
        AIMessage(content="", tool_calls=[call("3", "get_sales_summary")]),
    ]
    assert _tool_call_stop_reason(messages) is None


def test_successful_calls_do_not_count_as_failures():
    messages = [HumanMessage(content="Revenue?")]
    for index in range(3):
        messages += [
            AIMessage(content="", tool_calls=[call(str(index), "get_branch_revenue", month=index)]),
            ok(str(index), "get_branch_revenue"),
        ]
    messages.append(AIMessage(content="", tool_calls=[call("9", "get_branch_revenue", month=9)]))
    assert _tool_call_stop_reason(messages) is None


def test_the_total_cap_still_applies():
    messages = [HumanMessage(content="Revenue?")]
    for index in range(settings.AGENT_MAX_TOOL_CALLS):
        messages += [
            AIMessage(content="", tool_calls=[call(str(index), "get_sales_summary", n=index)]),
            ok(str(index), "get_sales_summary"),
        ]
    messages.append(AIMessage(content="", tool_calls=[call("x", "get_sales_summary", n=99)]))
    assert "limit" in _tool_call_stop_reason(messages)
