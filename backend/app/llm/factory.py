from collections.abc import Sequence
from typing import Any
from langchain_google_genai.chat_models import GoogleAPIError
from langchain_google_genai.chat_models import GoogleRateLimitError

import httpx
from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_ollama import ChatOllama

from app.core.config import settings


_ROLE_SETTINGS = {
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
}


def _build_gemini(model_name: str):
    if not settings.GEMINI_API_KEY:
        raise ValueError("GEMINI_API_KEY is not configured.")

    return ChatGoogleGenerativeAI(
        model=model_name,
        google_api_key=settings.GEMINI_API_KEY,
    )


def _build_ollama(model_name: str):
    return ChatOllama(
        model=model_name,
        base_url=settings.OLLAMA_BASE_URL,
    )


# Only transient connection failures trigger fallback.
_FALLBACK_ERRORS = (
    TimeoutError,
    ConnectionError,
    httpx.TimeoutException,
    httpx.ConnectError,
    httpx.ReadError,
    httpx.RemoteProtocolError,
    GoogleAPIError,
    GoogleRateLimitError,
)


from collections.abc import Sequence
from typing import Any

from langchain_core.runnables import Runnable
from pydantic import BaseModel


def get_llm(
    role: str,
    tools: Sequence[Any] | None = None,
    structured_output: type[BaseModel] | None = None,
) -> Runnable:
    """Create a role's LLM with structured output and fallback support."""

    role = role.strip().lower()

    try:
        primary_model, fallback_model = _ROLE_SETTINGS[role]
    except KeyError as exc:
        available_roles = ", ".join(sorted(_ROLE_SETTINGS))

        raise ValueError(
            f"Unknown LLM role {role!r}. "
            f"Available roles: {available_roles}"
        ) from exc

    tool_list = list(tools) if tools else None

    def configure_model(model: Any) -> Any:
        """Configure one model before adding it to the fallback chain."""

        if tool_list:
            model = model.bind_tools(tool_list)

        if structured_output is not None:
            model = model.with_structured_output(
                structured_output
            )

        return model

    primary = configure_model(
        _build_ollama(primary_model)
    )

    fallback = configure_model(
        _build_gemini(fallback_model)
    )

    return primary.with_fallbacks(
        [fallback],
        exceptions_to_handle=_FALLBACK_ERRORS,
    )