"""Unit tests for supervisor orchestration edge cases (no models, no DB)."""

import asyncio
import json

from langchain_core.runnables import RunnableLambda

from app.agents import supervisor
from app.agents.supervisor import SequentialHandoffDecision


def _handoff_state(**overrides):
    state = {
        "user_query": "Top product last month and its current stock",
        "sequential_order": ["sales", "inventory"],
        "current_step": 1,
        "domain_results": {"sales": {"answer": "Top product: Widget A"}},
        "errors": {},
        "agent_tasks": {"sales": "find top product", "inventory": "planned task"},
    }
    state.update(overrides)
    return state


def test_handoff_without_task_falls_back_to_planned_task(monkeypatch):
    decision = SequentialHandoffDecision(
        request_complete=False, next_task="  ", reasoning="not done"
    )
    monkeypatch.setattr(
        supervisor,
        "sequential_handoff_chain",
        RunnableLambda(lambda _: decision),
    )

    update = asyncio.run(supervisor.plan_sequential_handoff(_handoff_state()))

    # No crash, no change: the inventory agent keeps its planned task.
    assert update == {}


def test_handoff_with_task_replaces_planned_task(monkeypatch):
    decision = SequentialHandoffDecision(
        request_complete=False,
        next_task="Current stock of Widget A",
        reasoning="need stock",
    )
    monkeypatch.setattr(
        supervisor,
        "sequential_handoff_chain",
        RunnableLambda(lambda _: decision),
    )

    update = asyncio.run(supervisor.plan_sequential_handoff(_handoff_state()))

    assert update["agent_tasks"]["inventory"] == "Current stock of Widget A"
    assert update["agent_tasks"]["sales"] == "find top product"


RAW_ERROR = (
    "OperationalError: connection to server at 10.0.0.5 port 5432 failed: "
    "password authentication failed for user nexora_app"
)


def test_synthesis_prompt_never_sees_raw_errors(monkeypatch):
    seen = {}

    def synthesize(inputs):
        seen.update(inputs)
        return "Combined answer"

    monkeypatch.setattr(supervisor, "synthesis_chain", RunnableLambda(synthesize))

    state = {
        "user_query": "Sales and stock for January",
        "execution_plan": {"strategy": "parallel"},
        "active_agents": ["sales", "finance", "inventory"],
        "domain_results": {
            "sales": {"answer": "Revenue 10"},
            "finance": {"answer": "Cost 4"},
        },
        "errors": {"inventory": RAW_ERROR},
    }

    result = asyncio.run(supervisor.synthesize_results(state))

    assert result["final_response"] == "Combined answer"
    assert "10.0.0.5" not in seen["errors"]
    assert "OperationalError" not in seen["errors"]
    assert "could not complete" in seen["errors"]


def test_handoff_prompt_never_sees_raw_errors(monkeypatch):
    seen = {}

    def plan(inputs):
        seen.update(inputs)
        return SequentialHandoffDecision(
            request_complete=True, next_task=None, reasoning="cannot continue"
        )

    monkeypatch.setattr(supervisor, "sequential_handoff_chain", RunnableLambda(plan))

    asyncio.run(
        supervisor.plan_sequential_handoff(
            _handoff_state(errors={"sales": RAW_ERROR})
        )
    )

    assert "10.0.0.5" not in seen["errors"]
    assert "password authentication" not in seen["errors"]


# --- context budget for agent results -------------------------------------

from app.agents.result_budget import TRUNCATION_MARKER, compact_agent_results
from app.orchestration.supervisor_graph import build_agent_input


def test_small_results_pass_through_with_only_the_answer():
    results = {
        "sales": {"answer": "Revenue 10", "status": "completed"},
        "knowledge": {"answer": "Policy X", "sources": [{"title": "a.pdf"}]},
    }

    assert compact_agent_results(results, 1000) == {
        "sales": {"answer": "Revenue 10"},
        "knowledge": {"answer": "Policy X"},
    }


def test_long_answer_is_cut_and_short_ones_are_kept_whole():
    results = {
        "sales": {"answer": "S" * 50_000},
        "finance": {"answer": "Cost 4"},
    }

    compacted = compact_agent_results(results, 2000)

    assert compacted["finance"]["answer"] == "Cost 4"
    assert compacted["sales"]["answer"].endswith(TRUNCATION_MARKER)
    total = sum(
        len(json.dumps(item["answer"], ensure_ascii=False)) - 2
        for item in compacted.values()
    )
    assert total <= 2000
    assert list(compacted) == ["sales", "finance"]


def test_next_agent_message_stays_within_budget():
    from app.core.config import settings

    state = {"permissions": [], "user_id": "u"}
    agent_input = build_agent_input(
        state,
        "inventory",
        "find stock",
        {"previous_results": {"sales": {"answer": "row\n" * 20_000}}},
    )

    message = agent_input["messages"][0].content
    # Task + JSON overhead on top of the answer budget.
    assert len(message) < settings.PREVIOUS_RESULTS_MAX_CHARS + 500


def test_budget_counts_text_as_it_appears_in_the_prompt():
    compacted = compact_agent_results(
        {"sales": {"answer": "₹ 1,200\n" * 2000}}, 1000
    )

    encoded = json.dumps(compacted["sales"]["answer"], ensure_ascii=False)
    assert len(encoded) - 2 <= 1000


def test_synthesis_prompt_keeps_rupee_symbol(monkeypatch):
    seen = {}

    def synthesize(inputs):
        seen.update(inputs)
        return "ok"

    monkeypatch.setattr(supervisor, "synthesis_chain", RunnableLambda(synthesize))
    state = {
        "user_query": "q",
        "execution_plan": {"strategy": "parallel"},
        "active_agents": ["sales", "finance"],
        "domain_results": {
            "sales": {"answer": "Revenue ₹20,220,931.40"},
            "finance": {"answer": "Spend ₹26,596,838.82"},
        },
        "errors": {},
    }

    asyncio.run(supervisor.synthesize_results(state))

    assert "₹20,220,931.40" in seen["domain_results"]
    assert "\\u20b9" not in seen["domain_results"]
