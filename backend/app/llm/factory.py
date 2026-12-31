import logging
from collections.abc import Sequence
from typing import Any

import groq
import httpx
from langchain_core.exceptions import OutputParserException
from langchain_core.runnables import Runnable, RunnableLambda
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_google_genai.chat_models import GoogleAPIError, GoogleRateLimitError
from langchain_groq import ChatGroq
from langchain_ollama import ChatOllama
from ollama import ResponseError as OllamaResponseError
from pydantic import BaseModel, SecretStr, ValidationError

from app.core.config import settings
from app.llm.answer_models import model_metadata
from app.llm.metrics import LLMMetricsCallback
from app.llm.strict_schema import parser, response_format

logger = logging.getLogger(__name__)


_ROLE_SETTINGS = {
    "judge": (
        settings.EVAL_JUDGE_MODEL,
        settings.EVAL_JUDGE_FALLBACK_MODEL,
    ),
    "supervisor": (
        settings.SUPERVISOR_PRIMARY_MODEL,
        settings.SUPERVISOR_FALLBACK_MODEL,
    ),
    "sales": (
        settings.SALES_PRIMARY_MODEL,
        settings.SALES_FALLBACK_MODEL,
    ),
    "finance": (
        settings.FINANCE_PRIMARY_MODEL,
        settings.FINANCE_FALLBACK_MODEL,
    ),
    "operations": (
        settings.OPERATIONS_PRIMARY_MODEL,
        settings.OPERATIONS_FALLBACK_MODEL,
    ),
    "inventory": (
        settings.INVENTORY_PRIMARY_MODEL,
        settings.INVENTORY_FALLBACK_MODEL,
    ),
    "hr": (
        settings.HR_PRIMARY_MODEL,
        settings.HR_FALLBACK_MODEL,
    ),
    "rag": (
        settings.RAG_GENERATION_LLM,
        settings.RAG_FALLBACK_MODEL,
    ),
}


def role_models(role: str) -> tuple[str, str]:
    """A role's (primary, fallback) models, at the provider in use."""

    ollama_models = _ROLE_SETTINGS[role]
    if settings.LLM_PROVIDER == "ollama":
        return ollama_models
    if role == "supervisor":
        return settings.GROQ_SUPERVISOR_MODEL, settings.GROQ_SUPERVISOR_FALLBACK_MODEL
    if role == "rag":
        return settings.GROQ_RAG_MODEL, settings.GROQ_RAG_FALLBACK_MODEL
    return settings.GROQ_AGENT_MODEL, settings.GROQ_AGENT_FALLBACK_MODEL


def _build_groq(model_name: str, role: str, max_retries: int) -> ChatGroq:
    # Reasoning counts towards Groq's token limits, so keep it short, and
    # never let it into an answer. The two families spell that differently.
    reasoning: dict[str, Any] = (
        {"reasoning_effort": "low", "model_kwargs": {"include_reasoning": False}}
        if model_name.startswith("openai/gpt-oss")
        else {"reasoning_effort": "none", "reasoning_format": "hidden"}
    )
    return ChatGroq(
        model=model_name,
        # Building a model must work without a key (tests, the CLI);
        # check_model_keys stops the API from starting without one.
        api_key=SecretStr(settings.GROQ_API_KEY.strip() or "not-set"),
        temperature=settings.LLM_TEMPERATURE,
        timeout=settings.LLM_TIMEOUT_SECONDS,
        max_retries=max_retries,
        callbacks=[LLMMetricsCallback(role, "groq", model_name)],
        metadata=model_metadata(role, model_name),
        **reasoning,
    )


def _get_groq_llm(
    role: str,
    tools: list[Any] | None,
    structured_output: type[BaseModel] | None,
) -> Runnable:
    """A role's Groq model, backed by a second one with limits of its own."""

    def configure(model: ChatGroq) -> Runnable:
        if structured_output is not None:
            return model.bind(response_format=response_format(structured_output)) | RunnableLambda(
                parser(structured_output)
            )
        return model.bind_tools(tools) if tools else model

    primary, fallback = role_models(role)
    # Over its limit, the first model hands over at once rather than wait;
    # the second waits as long as Groq asks, since nothing comes after it.
    return configure(_build_groq(primary, role, max_retries=0)).with_fallbacks(
        [configure(_build_groq(fallback, role, max_retries=2))],
        exceptions_to_handle=_FALLBACK_ERRORS,
    )


def _build_gemini(model_name: str, role: str):
    if not settings.GEMINI_API_KEY.strip():
        return None

    return ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=settings.GEMINI_API_KEY,
        temperature=settings.LLM_TEMPERATURE,
        timeout=settings.LLM_TIMEOUT_SECONDS,
        # One retry (the library counts the first try). Its default of six
        # tries keeps someone waiting for minutes when Gemini is overloaded.
        max_retries=2,
        callbacks=[LLMMetricsCallback(role, "gemini", model_name)],
        metadata=model_metadata(role, model_name),
    )


def num_ctx_for(role: str, model_name: str) -> int:
    """The context window to ask Ollama for.

    Ollama keeps one copy of a model per context size: asking for the
    same model with another num_ctx unloads it and loads it again, which
    takes seconds and waits for every call in progress. So a document
    question on a model the agents also use gets the agents' (larger)
    window, and the model stays loaded.
    """

    if role != "rag":
        return settings.AGENT_NUM_CTX
    agent_models = {
        primary for name, (primary, _) in _ROLE_SETTINGS.items() if name not in {"rag", "judge"}
    }
    return settings.AGENT_NUM_CTX if model_name in agent_models else settings.RAG_NUM_CTX


def _build_ollama(model_name: str, num_ctx: int, role: str):
    return ChatOllama(
        model=model_name,
        callbacks=[LLMMetricsCallback(role, "ollama", model_name)],
        metadata=model_metadata(role, model_name),
        base_url=settings.OLLAMA_BASE_URL,
        temperature=settings.LLM_TEMPERATURE,
        # Always set the context window explicitly: Ollama's default is
        # small and it silently drops the start of longer prompts.
        num_ctx=num_ctx,
        # False disables thinking mode on reasoning models (e.g. qwen3).
        reasoning=settings.OLLAMA_REASONING,
        keep_alive=settings.OLLAMA_KEEP_ALIVE,
        client_kwargs={"timeout": settings.LLM_TIMEOUT_SECONDS},
    )


# Invalid structured output: the model answered, but not in the
# requested schema. Small local models do this occasionally, so these
# errors are retried once and then sent to the fallback model.
_PARSE_ERRORS = (
    OutputParserException,
    ValidationError,
)

# The model couldn't be reached or couldn't answer at all.
MODEL_DOWN_ERRORS = (
    # Ollama runs but can't serve the model: not installed, out of
    # memory, or a broken install. It accepts the connection, so none of
    # the connection errors below cover it.
    OllamaResponseError,
    # Groq: over a limit, unreachable, a wrong key, or a request it refused.
    groq.APIError,
    TimeoutError,
    ConnectionError,
    httpx.TimeoutException,
    httpx.ConnectError,
    httpx.ReadError,
    httpx.RemoteProtocolError,
    GoogleAPIError,
    GoogleRateLimitError,
)

# Both kinds send the call to the fallback model.
_FALLBACK_ERRORS = (*_PARSE_ERRORS, *MODEL_DOWN_ERRORS)


def get_llm(
    role: str,
    tools: Sequence[Any] | None = None,
    structured_output: type[BaseModel] | None = None,
) -> Runnable:
    """Create a role's LLM with structured output and fallback support."""

    role = role.strip().lower()

    try:
        primary_model, fallback_model = role_models(role)
    except KeyError as exc:
        available_roles = ", ".join(sorted(_ROLE_SETTINGS))

        raise ValueError(f"Unknown LLM role {role!r}. Available roles: {available_roles}") from exc

    tool_list = list(tools) if tools else None

    if settings.LLM_PROVIDER == "groq":
        return _get_groq_llm(role, tool_list, structured_output)

    num_ctx = num_ctx_for(role, primary_model)

    def configure_model(model: Any) -> Any:
        """Configure one model before adding it to the fallback chain."""

        if tool_list:
            model = model.bind_tools(tool_list)

        if structured_output is not None:
            model = model.with_structured_output(structured_output)

        return model

    primary = configure_model(_build_ollama(primary_model, num_ctx=num_ctx, role=role))

    if structured_output is not None:
        # Retry the local model once before falling back.
        primary = primary.with_retry(
            retry_if_exception_type=_PARSE_ERRORS,
            stop_after_attempt=2,
            wait_exponential_jitter=False,
        )

    fallback_llm = _build_gemini(fallback_model, role)
    if fallback_llm is None:
        logger.warning(
            "GEMINI_API_KEY is not configured; role %r running without Gemini fallback.",
            role,
        )
        return primary

    fallback = configure_model(fallback_llm)

    return primary.with_fallbacks(
        [fallback],
        exceptions_to_handle=_FALLBACK_ERRORS,
    )
