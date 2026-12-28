"""Health endpoints.

GET /api/v1/health        liveness: the process answers (no I/O).
GET /api/v1/health/ready  readiness: checks every dependency the chat
                          needs and answers 503 if one is down.

Readiness checks run concurrently, each with its own timeout, and
report only status, latency and a short reason (no internal errors).
Load balancers and probes get the overall status; the per-component
details (model names, document counts, versions) are only for callers
with audit:read, as on the admin System health screen.
"""

import asyncio
import time
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.deps import get_optional_user
from app.auth.context import UserContext
from app.auth.rbac import AUDIT_READ
from app.core.config import settings
from app.database.connection import engine
from app.llm import groq_status
from app.llm.versions import digest_mismatches, installed_model_digests, serving_models
from app.rag import cohere
from app.rag.embeddings import LOCAL_MODEL, MODEL_NAME
from app.rag.retrieval.reranker import reranker_name
from app.rag.vector_store import TABLE_NAME

router = APIRouter(prefix="/health", tags=["Health"])

CHECK_TIMEOUT_SECONDS = 5.0


def _required_ollama_models() -> set[str]:
    return set(serving_models().values())


def _check_database() -> dict[str, Any]:
    with engine.connect() as conn:
        conn.execute(text("SELECT 1"))
    return {}


def _check_pgvector() -> dict[str, Any]:
    with engine.connect() as conn:
        version = conn.execute(
            text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
        ).scalar()
        if version is None:
            raise RuntimeError("pgvector extension is not installed")

        # Chunks from before the column existed came from the local model.
        chunks, stale = conn.execute(
            text(
                "SELECT count(*), count(*) FILTER "
                "(WHERE COALESCE(embedding_model, :local) <> :current) "
                f'FROM "public"."{TABLE_NAME}"'
            ),
            {"local": LOCAL_MODEL, "current": MODEL_NAME},
        ).one()

    if not chunks:
        raise RuntimeError("document index is empty; run the ingestion pipeline")
    # Vectors of two models can't be compared: search would find nonsense.
    if stale:
        raise RuntimeError(
            f"{stale} of {chunks} chunks were indexed with another embedding model; "
            "run the ingestion pipeline"
        )
    return {"version": version, "chunks": chunks}


async def _check_ollama() -> dict[str, Any]:
    installed = await installed_model_digests()
    missing = sorted(name for name in _required_ollama_models() if name not in installed)
    if missing:
        raise RuntimeError(f"models not installed: {', '.join(missing)}")
    # A pinned model re-pulled under the same name answers differently.
    changed = digest_mismatches(installed)
    if changed:
        raise RuntimeError("; ".join(changed))
    return {"models": sorted(_required_ollama_models())}


async def _check_groq() -> dict[str, Any]:
    needed = set(serving_models().values()) if settings.LLM_PROVIDER == "groq" else set()
    if settings.SPEECH_PROVIDER == "groq":
        needed.add(settings.GROQ_SPEECH_MODEL)
    missing = sorted(needed - await groq_status.available_models())
    if missing:
        raise RuntimeError(f"models not offered by Groq: {', '.join(missing)}")
    return {"models": sorted(needed)}


async def _check_cohere() -> dict[str, Any]:
    if problem := cohere.last_problem():
        raise RuntimeError(problem)
    models = []
    if settings.EMBEDDING_PROVIDER == "cohere":
        models.append(settings.COHERE_EMBEDDING_MODEL)
    if settings.RERANKER_PROVIDER == "cohere":
        models.append(settings.COHERE_RERANKER_MODEL)
    return {"models": models}


def _model_checks() -> dict[str, Callable[[], Awaitable[dict[str, Any]]]]:
    """One check for each model provider in use."""

    checks: dict[str, Callable[[], Awaitable[dict[str, Any]]]] = {}
    if settings.LLM_PROVIDER == "ollama":
        checks["ollama"] = _check_ollama
    if "groq" in (settings.LLM_PROVIDER, settings.SPEECH_PROVIDER):
        checks["groq"] = _check_groq
    if "cohere" in (settings.EMBEDDING_PROVIDER, settings.RERANKER_PROVIDER):
        checks["cohere"] = _check_cohere
    return checks


def _check_redis() -> dict[str, Any]:
    from app.core.shared_store import get_redis

    client = get_redis()
    if client is None:
        return {"mode": "in-memory (REDIS_URL not set)"}
    client.ping()
    return {"mode": "redis"}


async def _check_mcp(request: Request) -> dict[str, Any]:
    client = getattr(request.app.state, "mcp_client", None)
    if client is None:
        raise RuntimeError("not started")
    tools = await client.list_tools()
    return {"tools": len(tools)}


async def _check_rag(request: Request) -> dict[str, Any]:
    if getattr(request.app.state, "rag_service", None) is None:
        raise RuntimeError("not started")
    return {"reranker": reranker_name()}


async def _run(check: Callable[[], Awaitable[dict[str, Any]]]) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        info = await asyncio.wait_for(check(), timeout=CHECK_TIMEOUT_SECONDS)
        result = {"status": "ok", **info}
    except TimeoutError:
        result = {"status": "error", "reason": "timed out"}
    except Exception as exc:
        reason = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
        result = {"status": "error", "reason": reason}
    result["latency_ms"] = round((time.perf_counter() - started) * 1000)
    return result


@router.get("")
def liveness():
    return {"status": "ok", "service": settings.APP_NAME, "version": settings.APP_VERSION}


@router.get("/ready")
async def readiness(
    request: Request,
    user: UserContext | None = Depends(get_optional_user),
):
    checks: dict[str, Callable[[], Awaitable[dict[str, Any]]]] = {
        "database": lambda: asyncio.to_thread(_check_database),
        "pgvector": lambda: asyncio.to_thread(_check_pgvector),
        **_model_checks(),
        "mcp": lambda: _check_mcp(request),
        "rag": lambda: _check_rag(request),
        "redis": lambda: asyncio.to_thread(_check_redis),
    }

    results = await asyncio.gather(*(_run(check) for check in checks.values()))
    components = dict(zip(checks, results, strict=True))
    ready = all(component["status"] == "ok" for component in components.values())

    body: dict[str, Any] = {"status": "ok" if ready else "unavailable"}
    if user is not None and user.has(AUDIT_READ):
        body["components"] = components

    return JSONResponse(status_code=200 if ready else 503, content=body)
