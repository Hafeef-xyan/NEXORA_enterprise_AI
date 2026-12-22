"""LLMOps tracing of chat turns to a self-hosted Langfuse.

Off by default. With LANGFUSE_ENABLED=true and the project keys set,
every chat turn becomes one Langfuse trace: supervisor routing, each
agent, every tool call and LLM call with its tokens and timings. The
trace carries the user ID, the conversation (as the Langfuse session),
the user's role, the request ID from the logs and the prompt and model
versions (app/llm/versions.py). Ratings of an answer are added to its
trace as the "user_feedback" score.

Privacy: traces hold questions, ERP figures and answers, so they go to
the stack's own Langfuse (llmops/compose.yaml), never a shared cloud
project. Email addresses and phone numbers are replaced with a marker
before anything leaves the process (LANGFUSE_MASK_CONTACT_DETAILS).

Tracing never fails a request: the SDK sends in the background, and a
Langfuse outage only loses traces.
"""

import logging
import os
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TYPE_CHECKING, Any

from app.core.config import settings
from app.core.logging import current_request_id

if TYPE_CHECKING:
    from langfuse import Langfuse

logger = logging.getLogger(__name__)

CONTACT_MASK = "[contact]"
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
# Indian mobile numbers, with or without +91, and other 10+ digit
# numbers written with separators. Bare amounts and IDs are left alone:
# a 10-digit run that does not start with 6-9 is not a mobile number.
_PHONE = re.compile(r"(?<![\w.])(?:\+91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\w|\.\d)|\+\d[\d\s-]{8,}\d")

_client: Langfuse | None = None


def mask_contact_details(data: Any) -> Any:
    """Replace email addresses and phone numbers anywhere in data."""

    if isinstance(data, str):
        return _PHONE.sub(CONTACT_MASK, _EMAIL.sub(CONTACT_MASK, data))
    if isinstance(data, dict):
        return {key: mask_contact_details(value) for key, value in data.items()}
    if isinstance(data, list | tuple):
        return [mask_contact_details(item) for item in data]
    return data


def _mask(*, data: Any, **_: Any) -> Any:
    return mask_contact_details(data)


def configure_tracing() -> bool:
    """Start the Langfuse client when tracing is on. Returns True when on."""

    global _client

    # LangChain also reads LANGSMITH_* variables; traces go to Langfuse
    # only, so a stray LANGSMITH_TRACING=true cannot send data elsewhere.
    os.environ["LANGSMITH_TRACING"] = "false"

    if not settings.LANGFUSE_ENABLED:
        _client = None
        return False

    if not (settings.LANGFUSE_PUBLIC_KEY.strip() and settings.LANGFUSE_SECRET_KEY.strip()):
        logger.warning("LANGFUSE_ENABLED is true but the Langfuse keys are empty; tracing is off")
        _client = None
        return False

    from langfuse import Langfuse

    _client = Langfuse(
        public_key=settings.LANGFUSE_PUBLIC_KEY,
        secret_key=settings.LANGFUSE_SECRET_KEY,
        base_url=settings.LANGFUSE_HOST,
        environment=settings.ENVIRONMENT,
        release=settings.APP_VERSION,
        sample_rate=settings.LANGFUSE_SAMPLE_RATE,
        mask=_mask if settings.LANGFUSE_MASK_CONTACT_DETAILS else None,
    )
    logger.info("Langfuse tracing on (%s)", settings.LANGFUSE_HOST)
    return True


def get_langfuse() -> Langfuse | None:
    """The Langfuse client, or None when tracing is off."""

    return _client


def trace_id_for(seed: str | None) -> str | None:
    """The trace ID of one chat request, or None when tracing is off.

    Derived from the request ID, so the trace of an answer can be found
    again from its stored details or from the logs.
    """

    if _client is None:
        return None

    from langfuse import Langfuse

    return Langfuse.create_trace_id(seed=seed) if seed else Langfuse.create_trace_id()


def callbacks_for(trace_id: str | None) -> list[Any]:
    """LangChain callbacks that send a run to Langfuse as trace_id."""

    if _client is None or trace_id is None:
        return []

    from langfuse.langchain import CallbackHandler

    return [CallbackHandler(trace_context={"trace_id": trace_id})]


def _ignore(_: Any) -> None:
    return None


@contextmanager
def observe(
    name: str,
    as_type: str = "span",
    input: Any = None,
) -> Iterator[Callable[[Any], None]]:
    """One step of the current request's trace, such as a document search.

    Yields a function that records the step's output. Nested under the
    step running now, or else attached to this request's trace (see
    trace_id_for). Does nothing when tracing is off or outside a
    request, and a Langfuse error never fails the step itself.
    """

    trace_id = trace_id_for(current_request_id())
    if _client is None or trace_id is None:
        yield _ignore
        return

    client = _client
    # Typed per span type by overloads; as_type is chosen at run time.
    start: Any = client.start_as_current_observation
    try:
        manager = start(
            name=name,
            as_type=as_type,
            input=input,
            # Inside a step of this trace, nest under it; else join the
            # trace. Other OpenTelemetry spans (FastAPI opens one per
            # request) belong to traces Langfuse never sees, so a step
            # nested under one of them would be lost.
            trace_context=(
                None if client.get_current_trace_id() == trace_id else {"trace_id": trace_id}
            ),
        )
        span = manager.__enter__()
    except Exception:
        logger.warning("Could not start the %s trace step", name, exc_info=True)
        yield _ignore
        return

    def record(output: Any) -> None:
        try:
            span.update(output=output)
        except Exception:
            logger.warning("Could not record the %s trace step", name, exc_info=True)

    try:
        yield record
    finally:
        manager.__exit__(None, None, None)


def score_trace(
    trace_id: str,
    name: str,
    value: float,
    comment: str | None = None,
    score_id: str | None = None,
) -> None:
    """Attach a score (for example a user's rating) to a trace.

    score_id: the same ID replaces the earlier score (a user rating the
    same answer again), instead of adding another.
    """

    if _client is None:
        return
    try:
        _client.create_score(
            name=name,
            value=value,
            trace_id=trace_id,
            score_id=score_id,
            data_type="NUMERIC",
            comment=mask_contact_details(comment) if comment else None,
        )
    except Exception:
        logger.warning("Could not send the %s score to Langfuse", name, exc_info=True)


def flush_tracing() -> None:
    """Send what is queued, at shutdown."""

    if _client is not None:
        _client.flush()
