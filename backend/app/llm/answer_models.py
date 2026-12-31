"""Which models really took part in one chat answer.

The settings say which model each role should use. When that model is
over its limit or down, its backup replies instead, and only the call
itself knows. Every model the factory builds carries its role and name
as run metadata; this callback, added to a turn's run config, notes the
ones that replied.
"""

from typing import Any
from uuid import UUID

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.outputs import LLMResult

ROLE = "nexora_role"
MODEL = "nexora_model"

# The knowledge agent reports what its document search used: these are
# not chat models, so no model callback sees them.
SEARCH_EVENT = "nexora_search_models"


def model_metadata(role: str, model: str) -> dict[str, str]:
    """For the `metadata` of a chat model, read back below."""

    return {ROLE: role, MODEL: model}


class AnswerModels(BaseCallbackHandler):
    """Role -> the models that replied, in order.

    Two models for a role: the first one's reply couldn't be used (not in
    the requested form), or it failed on a later call. A model that only
    failed is not listed.
    """

    # Bookkeeping only: run in the caller's thread, never fail the call.
    run_inline = True
    raise_error = False

    def __init__(self) -> None:
        self.used: dict[str, list[str]] = {}
        self._running: dict[UUID, tuple[str, str]] = {}

    def _add(self, role: str, model: str) -> None:
        models = self.used.setdefault(role, [])
        if model not in models:
            models.append(model)

    def on_chat_model_start(
        self,
        serialized: dict[str, Any],
        messages: Any,
        *,
        run_id: UUID,
        metadata: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        if metadata and ROLE in metadata and MODEL in metadata:
            self._running[run_id] = (metadata[ROLE], metadata[MODEL])

    def on_llm_end(self, response: LLMResult, *, run_id: UUID, **kwargs: Any) -> None:
        if call := self._running.pop(run_id, None):
            self._add(*call)

    def on_llm_error(self, error: BaseException, *, run_id: UUID, **kwargs: Any) -> None:
        self._running.pop(run_id, None)

    def on_custom_event(self, name: str, data: Any, *, run_id: UUID, **kwargs: Any) -> None:
        if name == SEARCH_EVENT:
            for role, model in data.items():
                self._add(role, model)
