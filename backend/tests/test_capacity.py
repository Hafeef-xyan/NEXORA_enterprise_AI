"""The model capacity limit shared by all users (app/llm/capacity.py)."""

import asyncio

import pytest
from prometheus_client import REGISTRY

from app.llm.capacity import ModelBusy, ModelCapacity

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


def admissions(outcome: str) -> float:
    return REGISTRY.get_sample_value("nexora_model_admissions_total", {"outcome": outcome}) or 0.0


def gauge(name: str) -> float:
    return REGISTRY.get_sample_value(name) or 0.0


async def test_requests_within_the_limit_run_at_once():
    capacity = ModelCapacity(max_running=2, max_queued=0, max_wait_seconds=1)
    await capacity.acquire()
    await capacity.acquire()
    assert capacity.running == 2
    assert gauge("nexora_model_turns_running") == 2


async def test_a_full_queue_is_answered_busy_with_retry_after():
    capacity = ModelCapacity(max_running=1, max_queued=0, max_wait_seconds=1)
    await capacity.acquire()
    rejected = admissions("rejected")

    with pytest.raises(ModelBusy) as busy:
        await capacity.acquire()

    assert busy.value.status_code == 503
    assert busy.value.code == "busy"
    assert int(busy.value.headers["Retry-After"]) >= 5
    assert admissions("rejected") == rejected + 1


async def test_waiting_requests_get_slots_in_arrival_order():
    capacity = ModelCapacity(max_running=1, max_queued=5, max_wait_seconds=5)
    await capacity.acquire()
    order: list[str] = []

    async def wait(name: str) -> None:
        await capacity.acquire()
        order.append(name)

    first = asyncio.create_task(wait("first"))
    await asyncio.sleep(0)
    second = asyncio.create_task(wait("second"))
    await asyncio.sleep(0)
    assert capacity.queued == 2
    assert gauge("nexora_model_turns_queued") == 2

    capacity.release()
    await first
    assert order == ["first"]
    # The slot was handed over: still one running, one waiting.
    assert capacity.running == 1
    assert capacity.queued == 1

    capacity.release()
    await second
    assert order == ["first", "second"]


async def test_a_new_request_cannot_jump_the_queue():
    capacity = ModelCapacity(max_running=1, max_queued=5, max_wait_seconds=5)
    await capacity.acquire()
    waiting = asyncio.create_task(capacity.acquire())
    await asyncio.sleep(0)

    capacity.release()
    # Arrives after the release, before the waiter wakes: it must queue.
    late = asyncio.create_task(capacity.acquire())
    await waiting
    await asyncio.sleep(0)
    assert not late.done()
    capacity.release()
    await late


async def test_a_request_that_waits_too_long_is_answered_busy():
    capacity = ModelCapacity(max_running=1, max_queued=5, max_wait_seconds=0.05)
    await capacity.acquire()
    timed_out = admissions("timed_out")

    with pytest.raises(ModelBusy):
        await capacity.acquire()

    assert capacity.queued == 0
    assert admissions("timed_out") == timed_out + 1
    # The running request still frees its slot normally.
    capacity.release()
    assert capacity.running == 0


async def test_a_client_that_leaves_while_waiting_gives_up_its_place():
    capacity = ModelCapacity(max_running=1, max_queued=5, max_wait_seconds=5)
    await capacity.acquire()
    left = asyncio.create_task(capacity.acquire())
    stays = asyncio.create_task(capacity.acquire())
    await asyncio.sleep(0)

    left.cancel()
    await asyncio.gather(left, return_exceptions=True)
    capacity.release()
    await stays
    assert capacity.running == 1
    assert capacity.queued == 0


async def test_a_slot_is_freed_when_the_turn_fails():
    capacity = ModelCapacity(max_running=1, max_queued=0, max_wait_seconds=1)
    with pytest.raises(RuntimeError):
        async with capacity.slot():
            raise RuntimeError("model crashed")
    assert capacity.running == 0


async def test_retry_after_follows_how_long_turns_take():
    capacity = ModelCapacity(max_running=2, max_queued=10, max_wait_seconds=1)
    for _ in range(30):
        await capacity.acquire()
        capacity.release(seconds=40)
    # About 40 s a turn, two at a time: the next free slot is ~20 s away.
    assert 18 <= capacity.retry_after() <= 22


async def test_zero_turns_the_limit_off():
    capacity = ModelCapacity(max_running=0, max_queued=0, max_wait_seconds=1)
    async with capacity.slot(), capacity.slot():
        pass
    slot = await capacity.take()
    slot.release()
    assert capacity.running == 0


async def test_a_held_slot_is_released_once():
    capacity = ModelCapacity(max_running=2, max_queued=0, max_wait_seconds=1)
    slot = await capacity.take()
    slot.release()
    slot.release()
    assert capacity.running == 0


# --- One context size per model ---------------------------------------------


def test_document_answers_share_the_agents_context_size_on_the_same_model(monkeypatch):
    from app.llm import factory

    monkeypatch.setattr(factory.settings, "AGENT_NUM_CTX", 8192)
    monkeypatch.setattr(factory.settings, "RAG_NUM_CTX", 4096)
    monkeypatch.setitem(factory._ROLE_SETTINGS, "finance", ("qwen3:8b", "fallback"))

    # The same model as an agent: one size, so Ollama keeps it loaded.
    assert factory.num_ctx_for("rag", "qwen3:8b") == 8192
    # A model of its own: its own, smaller size.
    assert factory.num_ctx_for("rag", "llama3.2:3b") == 4096
    assert factory.num_ctx_for("finance", "qwen3:8b") == 8192
