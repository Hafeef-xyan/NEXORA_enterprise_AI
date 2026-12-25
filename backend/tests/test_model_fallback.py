"""What happens when the local model can't answer."""

import asyncio

import httpx
import pytest
from langchain_core.language_models.fake_chat_models import FakeListChatModel
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableLambda
from ollama import ResponseError

from app.agents import supervisor
from app.llm import factory

BROKEN_INSTALL = ResponseError("error starting llama-server: binary not found", 500)


def failing(error):
    def fail(_):
        raise error

    return RunnableLambda(fail)


@pytest.mark.parametrize(
    "error",
    [
        BROKEN_INSTALL,
        ResponseError("model 'qwen3:8b' not found", 404),
        httpx.ConnectError("refused"),
    ],
)
def test_the_backup_model_takes_over(monkeypatch, error):
    monkeypatch.setattr(factory, "_build_ollama", lambda *args, **kwargs: failing(error))
    monkeypatch.setattr(
        factory, "_build_gemini", lambda *args: FakeListChatModel(responses=["from the backup"])
    )
    assert factory.get_llm("sales").invoke("hi").content == "from the backup"


def route(monkeypatch, error):
    monkeypatch.setattr(supervisor, "supervisor_chain", failing(error))
    state = {"messages": [HumanMessage("What was the revenue in January 2017?")]}
    return asyncio.run(supervisor.route_request(state))["final_response"]


def test_no_model_at_all_is_not_blamed_on_the_question(monkeypatch):
    answer = route(monkeypatch, BROKEN_INSTALL)
    assert answer == supervisor.MODEL_DOWN_RESPONSE
    # The reason stays in the logs.
    assert "llama" not in answer


def test_an_unusable_plan_still_asks_to_rephrase(monkeypatch):
    answer = route(monkeypatch, supervisor.RoutingValidationError("no such agent"))
    assert answer == supervisor.ROUTING_FAILURE_RESPONSE
