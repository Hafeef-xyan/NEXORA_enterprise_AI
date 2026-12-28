"""Whether Groq can be used with this key, for the readiness check."""

import time

import httpx

from app.core.config import settings

MODELS_URL = "https://api.groq.com/openai/v1/models"
# Probes ask often; the answer rarely changes.
CACHE_SECONDS = 60.0

_cached: tuple[float, set[str]] | None = None


async def available_models() -> set[str]:
    """The models this key may use. Raises RuntimeError with the reason."""

    global _cached

    if _cached and time.monotonic() - _cached[0] < CACHE_SECONDS:
        return _cached[1]

    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.get(
            MODELS_URL, headers={"Authorization": f"Bearer {settings.GROQ_API_KEY.strip()}"}
        )
    if response.status_code in (401, 403):
        raise RuntimeError("Groq refused GROQ_API_KEY")
    if not response.is_success:
        raise RuntimeError(f"Groq answered {response.status_code}")

    models = {model["id"] for model in response.json()["data"]}
    _cached = (time.monotonic(), models)
    return models
