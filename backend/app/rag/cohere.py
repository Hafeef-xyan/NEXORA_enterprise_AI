"""Cohere's API for document search: embeddings and ranking.

A trial key allows 1,000 calls a month and 10 rankings a minute, so
nothing here spends a call that isn't needed: the readiness check
reports how the latest real call went instead of making its own.
"""

import logging
import time
from functools import lru_cache
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

BASE_URL = "https://api.cohere.com/v2"
TIMEOUT_SECONDS = 30.0
RETRY_WAIT_SECONDS = 20.0
TOO_MANY_REQUESTS = 429

# Why the latest call failed; None after one that worked.
_last_problem: str | None = None


class CohereError(RuntimeError):
    """Cohere can't be used right now. The text never holds the key."""


@lru_cache(maxsize=1)
def _client() -> httpx.Client:
    return httpx.Client(base_url=BASE_URL, timeout=TIMEOUT_SECONDS)


def last_problem() -> str | None:
    return _last_problem


def _post_once(path: str, body: dict[str, Any]) -> httpx.Response:
    return _client().post(
        path, json=body, headers={"Authorization": f"Bearer {settings.COHERE_API_KEY.strip()}"}
    )


def _describe(response: httpx.Response) -> str:
    try:
        message = str(response.json().get("message", ""))
    except ValueError, AttributeError:
        message = ""
    return f"Cohere answered {response.status_code}: {message[:200] or 'no reason given'}"


def post(path: str, body: dict[str, Any], *, retries: int = 0) -> dict[str, Any]:
    """Call Cohere. Over its limit, waits and tries again `retries` times:
    for indexing, where nobody is waiting for an answer."""

    global _last_problem

    if not settings.COHERE_API_KEY.strip():
        raise CohereError("COHERE_API_KEY is empty: put the key in .env.")

    for attempt in range(retries + 1):
        try:
            response = _post_once(path, body)
        except httpx.HTTPError as error:
            _last_problem = f"Cohere can't be reached ({type(error).__name__})"
            raise CohereError(_last_problem) from error
        if response.is_success:
            _last_problem = None
            return response.json()
        _last_problem = _describe(response)
        if response.status_code != TOO_MANY_REQUESTS or attempt == retries:
            break
        logger.warning("%s; trying again in %.0f s", _last_problem, RETRY_WAIT_SECONDS)
        time.sleep(RETRY_WAIT_SECONDS)

    raise CohereError(_last_problem)
