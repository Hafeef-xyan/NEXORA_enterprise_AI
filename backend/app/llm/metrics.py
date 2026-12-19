"""Prometheus metrics for every language model call.

Attached to each model the factory builds (primary and fallback), so a
call is counted with the role it serves, the provider that answered and
the model name. A fallback shows up as calls to the fallback provider,
next to errors from the primary.
"""

import time
from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

from app.core.metrics import LLM_DURATION, LLM_FIRST_TOKEN, LLM_REQUESTS, LLM_TOKENS


class LLMMetricsCallback(BaseCallbackHandler):
    """Times calls, the first streamed token, and counts tokens and errors."""

    # Bookkeeping only: run in the caller's thread, never fail the call.
    run_inline = True
    raise_error = False

    def __init__(self, role: str, provider: str, model: str) -> None:
        self.labels = {"role": role, "provider": provider, "model": model}
        self._started: dict[UUID, float] = {}
        self._streaming: set[UUID] = set()

    def _start(self, run_id: UUID) -> None:
        self._started[run_id] = time.perf_counter()

    def on_chat_model_start(
        self, serialized: dict[str, Any], messages: Any, *, run_id: UUID, **kwargs: Any
    ) -> None:
        self._start(run_id)

    def on_llm_start(
        self, serialized: dict[str, Any], prompts: Any, *, run_id: UUID, **kwargs: Any
    ) -> None:
        self._start(run_id)

    def on_llm_new_token(
        self, token: str | list[str | dict[str, Any]], *, run_id: UUID, **kwargs: Any
    ) -> None:
        if run_id in self._streaming:
            return
        self._streaming.add(run_id)
        started = self._started.get(run_id)
        if started is not None:
            LLM_FIRST_TOKEN.labels(**self.labels).observe(time.perf_counter() - started)

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        self._finish(run_id, "ok")

        input_tokens = output_tokens = 0
        for generations in response.generations:
            for generation in generations:
                usage = getattr(getattr(generation, "message", None), "usage_metadata", None)
                if usage:
                    input_tokens += int(usage.get("input_tokens") or 0)
                    output_tokens += int(usage.get("output_tokens") or 0)
        if input_tokens:
            LLM_TOKENS.labels(**self.labels, kind="input").inc(input_tokens)
        if output_tokens:
            LLM_TOKENS.labels(**self.labels, kind="output").inc(output_tokens)

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self._finish(run_id, "error")

    def _finish(self, run_id: UUID, outcome: str) -> None:
        self._streaming.discard(run_id)
        started = self._started.pop(run_id, None)
        LLM_REQUESTS.labels(**self.labels, outcome=outcome).inc()
        if started is not None:
            LLM_DURATION.labels(**self.labels).observe(time.perf_counter() - started)
