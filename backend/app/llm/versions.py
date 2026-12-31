"""What produced an answer: the release, prompts, models and settings.

Every stored answer keeps a version record (AnswerDetails.versions), so a
change in answer quality can be traced to the change behind it:

    {"app": "1.1.0",
     "prompts": "3f9c1a2b7d4e",                  # the prompt set
     "models": {"supervisor": "qwen3:8b@500a1f067a9f", ...},  # chosen
     "used": {"supervisor": ["qwen3:8b@500a1f067a9f"], ...},  # replied
     "search": {"embedding": ..., "reranker": ..., "chunker": ...},
     "settings": {"temperature": 0.0, ...}}

"models" is what the settings ask for; "used" is what really replied, so
it shows when a backup model stood in (app.llm.answer_models). Answers
stored before 1.1.0 have only "prompts" and "models". Langfuse traces
carry the release, the prompt set and the models. What each release was
made of is in docs/releases (scripts/release_record.py).

Prompt versions are content hashes of the prompt text, computed from the
code: editing a prompt changes its hash with no version number to bump.
Model versions are the Ollama model digests, read from Ollama at
startup; a model re-pulled under the same name gets a new digest.
OLLAMA_MODEL_DIGESTS pins the expected digests (see check_model_digests).
Groq publishes no digests, so its models are recorded by name only.
"""

import asyncio
import hashlib
import logging
from functools import cache
from typing import Any

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)

HASH_LENGTH = 12

# Roles that answer users. The judge only grades evals.
SERVING_ROLES = ("supervisor", "sales", "finance", "operations", "inventory", "hr", "rag")

# Ollama digests by model name, filled by load_model_digests().
_model_digests: dict[str, str] = {}


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:HASH_LENGTH]


def serving_models() -> dict[str, str]:
    """The primary model of each role that answers users."""

    from app.llm.factory import role_models

    return {role: role_models(role)[0] for role in SERVING_ROLES}


def prompt_texts() -> dict[str, str]:
    """Every prompt that shapes an answer, by name."""

    from app.agents.prompts import DOMAIN_NAMES, build_domain_system_prompt
    from app.agents.supervisor import (
        RESULT_SYNTHESIS_PROMPT,
        SEQUENTIAL_HANDOFF_PROMPT,
        SUPERVISOR_SYSTEM_PROMPT,
    )
    from app.rag.generation.prompt import HUMAN_PROMPT, SYSTEM_PROMPT

    texts = {
        "supervisor": SUPERVISOR_SYSTEM_PROMPT,
        "sequential_handoff": SEQUENTIAL_HANDOFF_PROMPT,
        "result_synthesis": RESULT_SYNTHESIS_PROMPT,
        "rag_system": SYSTEM_PROMPT,
        "rag_question": HUMAN_PROMPT,
    }
    for domain in sorted(DOMAIN_NAMES):
        texts[f"agent_{domain}"] = build_domain_system_prompt(domain)
    return texts


@cache
def prompt_versions() -> dict[str, str]:
    """The hash of each prompt, and of the whole set under "set"."""

    hashes = {name: _hash(text) for name, text in prompt_texts().items()}
    hashes["set"] = _hash("\n".join(f"{name}={value}" for name, value in sorted(hashes.items())))
    return hashes


def model_versions() -> dict[str, str]:
    """Each serving role's model, with its digest when known."""

    return {role: _with_digest(model) for role, model in serving_models().items()}


def _with_digest(model: str) -> str:
    return f"{model}@{_model_digests[model]}" if model in _model_digests else model


def search_versions() -> dict[str, str]:
    """What finds the documents: the models, and how they are cut up."""

    from app.rag.embeddings import MODEL_NAME
    from app.rag.ingestion.chunker import CHUNKER_VERSION
    from app.rag.retrieval.reranker import reranker_name

    return {"embedding": MODEL_NAME, "reranker": reranker_name(), "chunker": CHUNKER_VERSION}


def model_settings() -> dict[str, Any]:
    """The settings that can change an answer from the same model."""

    record: dict[str, Any] = {
        "provider": settings.LLM_PROVIDER,
        "temperature": settings.LLM_TEMPERATURE,
    }
    if settings.LLM_PROVIDER == "ollama":
        from app.llm.factory import num_ctx_for

        record |= {
            "reasoning": settings.OLLAMA_REASONING,
            "agent_context": settings.AGENT_NUM_CTX,
            "document_context": num_ctx_for("rag", serving_models()["rag"]),
        }
    return record


def config_versions() -> dict[str, Any]:
    """The prompts, models and settings this process answers with."""

    return {
        "prompts": prompt_versions()["set"],
        "models": model_versions(),
        "search": search_versions(),
        "settings": model_settings(),
    }


def answer_versions(used: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """The version record stored with an answer.

    used: the models that replied (AnswerModels.used). Empty for an
    answer no model wrote, such as a reply to a greeting.
    """

    return {
        "app": settings.APP_VERSION,
        **config_versions(),
        "used": {role: [_with_digest(m) for m in models] for role, models in (used or {}).items()},
    }


def merge_used(record: dict[str, Any], earlier: dict[str, Any] | None) -> dict[str, Any]:
    """`record` with the models of the part of the answer that ran before
    it paused for the user's choice."""

    if not earlier:
        return record
    used = {role: list(models) for role, models in (earlier.get("used") or {}).items()}
    for role, models in record["used"].items():
        kept = used.setdefault(role, [])
        kept += [model for model in models if model not in kept]
    # The words were written then, not when the user chose.
    return {**earlier, "used": used}


def trace_versions() -> dict[str, str]:
    """The version record as Langfuse trace metadata.

    Langfuse keeps only short string values (200 characters) on a whole
    trace, so this is the prompt set and the distinct models; the full
    record, by role, is stored with the answer. The trace's own release
    field holds the NEXORA version.
    """

    search = search_versions()
    return {
        "prompt_set": prompt_versions()["set"],
        "models": ",".join(sorted(set(model_versions().values()))),
        "embedding": search["embedding"],
        "reranker": search["reranker"],
    }


def current_versions() -> dict[str, Any]:
    """config_versions with freshly read model digests.

    For command-line tools (eval reports, the release gate); not for
    code already running in an event loop.
    """

    asyncio.run(load_model_digests())
    return config_versions()


async def installed_model_digests() -> dict[str, str]:
    """Short digests of the models installed in Ollama, by name."""

    async with httpx.AsyncClient(timeout=5.0) as client:
        response = await client.get(f"{settings.OLLAMA_BASE_URL}/api/tags")
        response.raise_for_status()

    return {
        model["name"]: str(model.get("digest", ""))[:HASH_LENGTH]
        for model in response.json().get("models", [])
    }


async def load_model_digests() -> None:
    """Read the installed model digests once, at startup.

    Best effort: without Ollama the API still starts (the readiness
    check reports it) and answers record model names without digests.
    """

    if settings.LLM_PROVIDER != "ollama":
        return

    try:
        digests = await installed_model_digests()
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("Could not read Ollama model digests: %s", exc)
        return

    _model_digests.clear()
    _model_digests.update(digests)
    for problem in digest_mismatches(digests):
        logger.error("%s", problem)


def digest_mismatches(installed: dict[str, str]) -> list[str]:
    """Pinned models (OLLAMA_MODEL_DIGESTS) whose installed digest differs."""

    problems = []
    for name, expected in sorted(settings.OLLAMA_MODEL_DIGESTS.items()):
        actual = installed.get(name)
        expected_short = expected.removeprefix("sha256:")[:HASH_LENGTH]
        if actual is None:
            problems.append(f"pinned model {name} is not installed")
        elif actual != expected_short:
            problems.append(f"model {name} changed: pinned {expected_short}, installed {actual}")
    return problems
