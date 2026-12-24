"""Small talk is recognised, answered without models, and never eats a
business question. No models, no database."""

import asyncio
import json
import re

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda

from app.agents import small_talk, supervisor
from app.agents.routing_evaluator import DEFAULT_DATASET
from app.agents.small_talk import NOTHING_ALLOWED, small_talk_intent, small_talk_reply
from app.auth.rbac import ALL_PERMISSIONS


@pytest.mark.parametrize(
    ("message", "intent"),
    [
        ("hi", "greeting"),
        ("Hiii!!", "greeting"),
        ("Good morning, Dottie 👋", "greeting"),
        ("Hey there, how are you today?", "wellbeing"),
        ("What\u2019s your name?", "identity"),
        ("Hello! Who are you, and what can you do?", "capabilities"),
        ("help", "capabilities"),
        ("Ok great, thanks so much!", "thanks"),
        ("Tell me a joke please", "joke"),
        ("thanks, bye", "thanks"),
        ("Good night", "goodbye"),
    ],
)
def test_small_talk_is_recognised(message, intent):
    assert small_talk_intent(message) == intent


@pytest.mark.parametrize(
    "message",
    [
        "Hi, what was the revenue in January 2017?",
        "thanks, and what about February?",
        "help me find invoice 45",
        "who are you buying the most from?",
        "how are you calculating the leave balance?",
        "good morning shift attendance in March 2017",
        # Could answer something NEXORA said.
        "ok",
        "yes",
        "no",
        "nexora",
        "",
        "???",
        "hi " * 40,
    ],
)
def test_anything_else_is_left_to_the_supervisor(message):
    assert small_talk_intent(message) is None
    assert small_talk_reply(message, ALL_PERMISSIONS) is None


def test_no_question_of_the_routing_evaluation_is_small_talk():
    for item in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8")):
        assert small_talk_intent(item["query"]) is None, item["query"]


def test_capabilities_list_only_what_the_role_may_ask():
    reply = small_talk_reply("what can you do?", ["sales:read", "knowledge:read"])
    assert "Sales:" in reply
    assert "Documents:" in reply
    for hidden in ("Finance", "HR", "payroll", "Inventory", "Operations"):
        assert hidden not in reply

    assert small_talk_reply("what can you do?", []) == NOTHING_ALLOWED


def test_replies_vary_and_hold_no_figures():
    first, second = (small_talk_reply("thanks", [], turn) for turn in (0, 1))
    assert first != second
    for replies in small_talk._REPLIES.values():
        for reply in replies:
            assert not re.search(r"[\d₹$%]", reply), reply


def _route(message, **state):
    return asyncio.run(
        supervisor.route_request(
            {
                "messages": [
                    HumanMessage("Top sellers?"),
                    AIMessage("Done."),
                    HumanMessage(message),
                ],
                "permissions": ["sales:read"],
                **state,
            }
        )
    )


def test_small_talk_never_reaches_the_model(monkeypatch):
    def refuse(_):
        raise AssertionError("the routing model was called")

    monkeypatch.setattr(supervisor, "supervisor_chain", RunnableLambda(refuse))
    update = _route("thank you!")
    assert update["execution_plan"]["strategy"] == "small_talk"
    assert update["active_agents"] == []
    assert update["final_response"]


def test_a_reply_to_a_clarifying_question_is_not_small_talk(monkeypatch):
    seen = []

    def route(inputs):
        seen.append(inputs["query"])
        raise RuntimeError("no plan")

    monkeypatch.setattr(supervisor, "supervisor_chain", RunnableLambda(route))
    _route("hello", pending_request="Show me the revenue")
    assert "User clarification: hello" in seen[0]
