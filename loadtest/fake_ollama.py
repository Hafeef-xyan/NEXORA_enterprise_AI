"""A stand-in for Ollama, for load testing the app without a GPU.

It speaks the parts of Ollama's API that NEXORA uses (/api/chat,
streaming or not, /api/tags, /api/version) and answers like a model on
a GPU would: it runs FAKE_PARALLEL requests at once (as Ollama's
OLLAMA_NUM_PARALLEL), queues the rest, waits FAKE_FIRST_TOKEN_SECONDS,
then streams FAKE_ANSWER_TOKENS at FAKE_TOKENS_PER_SECOND.

Structured-output requests (a JSON schema in "format") get JSON built
from the schema. The Supervisor's routing decision sends every question
to one agent (FAKE_AGENT), which answers without calling tools, so a
load test measures the API, the graph, the database writes and the
stream, not the ERP queries.

Never point the real app at it: its answers are canned.
"""

import asyncio
import json
import os
import time
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

PARALLEL = int(os.environ.get("FAKE_PARALLEL", "4"))
FIRST_TOKEN_SECONDS = float(os.environ.get("FAKE_FIRST_TOKEN_SECONDS", "0.4"))
TOKENS_PER_SECOND = float(os.environ.get("FAKE_TOKENS_PER_SECOND", "40"))
ANSWER_TOKENS = int(os.environ.get("FAKE_ANSWER_TOKENS", "60"))
AGENT = os.environ.get("FAKE_AGENT", "finance")
MODELS = os.environ.get("FAKE_MODELS", "qwen3:8b").split(",")

ANSWER = (
    "Collections for the period came to 1,250,000 rupees across the "
    "three branches, with Kochi the largest at 540,000 rupees. "
)

app = FastAPI(title="fake-ollama")
gpu = asyncio.Semaphore(PARALLEL)
stats = {"running": 0, "waiting": 0, "served": 0}


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _last_user_message(messages: list[dict[str, Any]]) -> str:
    for message in reversed(messages):
        if message.get("role") == "user":
            return str(message.get("content") or "")[:500]
    return ""


# Fields of NEXORA's structured outputs that need a sensible value, not
# just one of the right type (app/agents/supervisor.py).
def _overrides(question: str) -> dict[str, Any]:
    return {
        "standalone_query": question,
        "needs_clarification": False,
        "clarification_question": None,
        "supported": True,
        "selected_agents": [AGENT],
        "execution_strategy": "single",
        "execution_order": [],
        "reasoning": "Load test routing.",
        "unsupported_response": None,
        "agent_tasks": {AGENT: question},
        "request_complete": True,
        "next_task": None,
    }


def _resolve(schema: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    ref = schema.get("$ref")
    if ref and ref.startswith("#/"):
        node: Any = root
        for part in ref[2:].split("/"):
            node = node[part]
        return _resolve(node, root)
    return schema


def _fill(schema: dict[str, Any], root: dict[str, Any], overrides: dict[str, Any]) -> Any:
    """A value that satisfies the schema."""

    schema = _resolve(schema, root)
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    for key in ("anyOf", "oneOf"):
        if key in schema:
            options = [_resolve(option, root) for option in schema[key]]
            concrete = [option for option in options if option.get("type") != "null"]
            return _fill((concrete or options)[0], root, overrides)
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "null")
    if kind == "object" or "properties" in schema:
        result = {}
        for name, prop in (schema.get("properties") or {}).items():
            result[name] = overrides[name] if name in overrides else _fill(prop, root, overrides)
        return result
    return {
        "array": [],
        "string": "ok",
        "boolean": False,
        "integer": 0,
        "number": 0,
        "null": None,
    }.get(kind, None)


def _content(body: dict[str, Any]) -> str:
    fmt = body.get("format")
    question = _last_user_message(body.get("messages") or [])
    if isinstance(fmt, dict):
        return json.dumps(_fill(fmt, fmt, _overrides(question)))
    if fmt == "json":
        return "{}"
    words = (ANSWER * (ANSWER_TOKENS // 20 + 1)).split()
    return " ".join(words[:ANSWER_TOKENS])


def _chunk(model: str, content: str, done: bool, **extra: Any) -> bytes:
    payload = {
        "model": model,
        "created_at": _now(),
        "message": {"role": "assistant", "content": content},
        "done": done,
        **extra,
    }
    return (json.dumps(payload) + "\n").encode()


@app.get("/api/version")
async def version() -> dict[str, str]:
    return {"version": "0.0.0-fake"}


@app.get("/api/tags")
async def tags() -> dict[str, Any]:
    return {
        "models": [
            {
                "name": name,
                "model": name,
                "modified_at": _now(),
                "size": 0,
                "digest": "fa4e" + "0" * 60,
                "details": {"family": "fake", "parameter_size": "0B"},
            }
            for name in MODELS
        ]
    }


@app.get("/stats")
async def show_stats() -> dict[str, int]:
    return stats


@app.post("/api/chat")
async def chat(request: Request):
    body = await request.json()
    model = body.get("model", MODELS[0])
    content = _content(body)
    # Rough token counts, for the app's token metrics.
    prompt_tokens = sum(len(str(m.get("content") or "")) for m in body.get("messages") or []) // 4
    tokens = content.split(" ")

    async def generate():
        started = time.perf_counter()
        stats["waiting"] += 1
        async with gpu:
            stats["waiting"] -= 1
            stats["running"] += 1
            try:
                await asyncio.sleep(FIRST_TOKEN_SECONDS)
                for index, token in enumerate(tokens):
                    piece = token if index == 0 else " " + token
                    yield _chunk(model, piece, False)
                    await asyncio.sleep(1 / TOKENS_PER_SECOND)
            finally:
                stats["running"] -= 1
                stats["served"] += 1
        took = time.perf_counter() - started
        yield _chunk(
            model,
            "",
            True,
            done_reason="stop",
            total_duration=int(took * 1e9),
            prompt_eval_count=prompt_tokens,
            eval_count=len(tokens),
        )

    if body.get("stream", True):
        return StreamingResponse(generate(), media_type="application/x-ndjson")

    # Not streamed: the same timing, one response.
    parts = [json.loads(line) async for line in generate()]
    final = parts[-1]
    final["message"]["content"] = "".join(p["message"]["content"] for p in parts)
    return JSONResponse(final)
