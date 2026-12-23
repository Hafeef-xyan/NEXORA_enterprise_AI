"""Prometheus metrics: what the API, its models and its tools are doing.

Served at GET /metrics (outside /api, so the web container never
forwards it): Prometheus scrapes it over the internal Docker network.
The API runs as one process, so the default in-memory registry is
enough.

Labels are always from a small fixed set (route templates, agent and
tool names, model names), never user input, so the number of series
stays bounded. Names follow Prometheus conventions: a nexora_ prefix,
base units (seconds), _total on counters.
"""

from collections.abc import Callable
from typing import Any

from prometheus_client import Counter, Gauge, Histogram, Info

from app.core.config import settings

BUILD_INFO = Info("nexora_build", "The running version of NEXORA.")
BUILD_INFO.info({"version": settings.APP_VERSION, "environment": settings.ENVIRONMENT})

# --- HTTP -------------------------------------------------------------------
HTTP_REQUESTS = Counter(
    "nexora_http_requests_total",
    "HTTP requests answered, by route template and status code.",
    ["method", "route", "status"],
)
HTTP_DURATION = Histogram(
    "nexora_http_request_duration_seconds",
    "Time to answer an HTTP request (for a stream, until it ends).",
    ["method", "route"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120, 300, 600),
)
HTTP_IN_PROGRESS = Gauge(
    "nexora_http_requests_in_progress",
    "HTTP requests being answered right now (open answer streams included).",
    ["method"],
)

# --- Language models --------------------------------------------------------
_LLM_BUCKETS = (0.25, 0.5, 1, 2, 4, 8, 15, 30, 60, 120, 300)
LLM_REQUESTS = Counter(
    "nexora_llm_requests_total",
    "Calls to a language model, by agent role, provider, model and outcome.",
    ["role", "provider", "model", "outcome"],
)
LLM_DURATION = Histogram(
    "nexora_llm_request_duration_seconds",
    "Time for one language model call to finish.",
    ["role", "provider", "model"],
    buckets=_LLM_BUCKETS,
)
LLM_FIRST_TOKEN = Histogram(
    "nexora_llm_time_to_first_token_seconds",
    "Time from a streamed model call to its first token.",
    ["role", "provider", "model"],
    buckets=_LLM_BUCKETS,
)
LLM_TOKENS = Counter(
    "nexora_llm_tokens_total",
    "Tokens read (input) and written (output) by language models.",
    ["role", "provider", "model", "kind"],
)

# --- Chat, agents, tools, documents -----------------------------------------
CHAT_TURNS = Counter(
    "nexora_chat_turns_total",
    "Chat turns finished, by outcome: ok, denied (no permitted domain), timeout, error.",
    ["outcome"],
)
CHAT_DURATION = Histogram(
    "nexora_chat_turn_duration_seconds",
    "Time for a whole chat turn, by how the agents ran.",
    ["strategy"],
    buckets=(1, 2.5, 5, 10, 20, 30, 45, 60, 90, 120, 180, 300, 600),
)
AGENT_RUNS = Counter(
    "nexora_agent_runs_total",
    "Domain agent runs within chat turns, by agent and final status.",
    ["agent", "status"],
)
TOOL_CALLS = Counter(
    "nexora_tool_calls_total",
    "ERP tool calls made by agents, by tool and outcome: ok, denied, error.",
    ["tool", "outcome"],
)
TOOL_DURATION = Histogram(
    "nexora_tool_call_duration_seconds",
    "Time for one ERP tool call over MCP.",
    ["tool"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30),
)
RAG_DURATION = Histogram(
    "nexora_rag_retrieval_duration_seconds",
    "Time to search the company documents (hybrid search and rerank).",
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2, 4, 8, 15, 30),
)

# --- Answer quality (online LLMOps signals) ---------------------------------
ANSWER_FEEDBACK = Counter(
    "nexora_answer_feedback_total",
    "Ratings users gave answers: up (helpful) or down. Re-rating counts again.",
    ["rating"],
)
ANSWER_GROUNDING = Counter(
    "nexora_answer_grounding_total",
    "Finished answers by grounding check: grounded, flagged (a figure or "
    "citation the data or documents do not back), unchecked (no data read).",
    ["result"],
)
GUARDRAIL_TRIGGERS = Counter(
    "nexora_guardrail_triggers_total",
    "Guardrails that acted: prompt_injection (flagged question), "
    "answer_masked (personal data removed from an answer), "
    "tool_result_masked (contact details hidden from an agent), "
    "contact_confirmation (answer paused to confirm showing contacts), "
    "domain_denied (part of a question needed data the user may not read).",
    ["guardrail"],
)
CHAT_CLARIFICATIONS = Counter(
    "nexora_chat_clarifications_total",
    "Chat turns answered with a clarifying question instead of an answer.",
)
TOOL_LOOP_STOPS = Counter(
    "nexora_tool_loop_stops_total",
    "Agent tool loops stopped by the safety limits (too many calls, or a "
    "tool that keeps failing), by agent.",
    ["agent"],
)
MODEL_TURNS_RUNNING = Gauge(
    "nexora_model_turns_running",
    "Chat turns and document questions running the models now.",
)
MODEL_TURNS_QUEUED = Gauge(
    "nexora_model_turns_queued",
    "Chat turns and document questions waiting for a model slot.",
)
MODEL_TURNS_LIMIT = Gauge(
    "nexora_model_turns_limit",
    "MODEL_MAX_CONCURRENT_TURNS: how many may run at once (0: no limit).",
)
MODEL_ADMISSIONS = Counter(
    "nexora_model_admissions_total",
    "Requests for a model slot, by outcome: admitted (at once), queued "
    "(after waiting), rejected (queue full), timed_out (waited too long). "
    "rejected and timed_out were answered 503 busy.",
    ["outcome"],
)
MODEL_QUEUE_WAIT = Histogram(
    "nexora_model_queue_wait_seconds",
    "Time a request waited for a model slot (0 when admitted at once).",
    buckets=(0.1, 0.5, 1, 2, 5, 10, 20, 30, 60),
)
LLM_VERSIONS = Info(
    "nexora_llm_versions",
    "The prompt set and serving models of the running API (app.llm.versions).",
)

AUDIT_EVENTS = Counter(
    "nexora_audit_events_total",
    "Audit log events (sign-ins, denials, changes), by action and status.",
    ["action", "status"],
)

# --- Database pool ----------------------------------------------------------
DB_POOL_CHECKED_OUT = Gauge(
    "nexora_db_pool_checked_out_connections",
    "API database connections in use right now.",
)
DB_POOL_SIZE = Gauge(
    "nexora_db_pool_max_connections",
    "Most API database connections the pool may open (size plus overflow).",
)


# Every value these labels can take. A labelled series appears only when
# first used, already at 1, and increase() can't see a jump from a value
# it never scraped: the first failed turn, injection flag or thumbs-down
# after a restart would be invisible to the panels and alerts. So each
# one is created at 0 when the API starts.
FIXED_LABELS: list[tuple[Counter, tuple[str, ...]]] = [
    (CHAT_TURNS, ("ok", "denied", "timeout", "error")),
    (ANSWER_FEEDBACK, ("up", "down")),
    (ANSWER_GROUNDING, ("grounded", "flagged", "unchecked")),
    (MODEL_ADMISSIONS, ("admitted", "queued", "rejected", "timed_out")),
    (
        GUARDRAIL_TRIGGERS,
        (
            "prompt_injection",
            "answer_masked",
            "tool_result_masked",
            "contact_confirmation",
            "domain_denied",
        ),
    ),
]


def init_label_sets() -> None:
    """Create every known series at 0 (see FIXED_LABELS)."""

    from app.agents.prompts import DOMAIN_NAMES

    for counter, values in [*FIXED_LABELS, (TOOL_LOOP_STOPS, tuple(sorted(DOMAIN_NAMES)))]:
        for value in values:
            counter.labels(value)


def track_db_pool(pool: Any) -> None:
    """Report a SQLAlchemy QueuePool's use at every scrape."""

    checked_out: Callable[[], float] = pool.checkedout
    DB_POOL_CHECKED_OUT.set_function(checked_out)
    DB_POOL_SIZE.set(settings.DB_POOL_SIZE + settings.DB_MAX_OVERFLOW)


# --- Document index (latest reindex, read from the database) ----------------


class DocumentIndexCollector:
    """Reports the latest document reindex and the chunks in the index.

    Reindexing runs outside the API (the setup job, the documents CLI),
    which records each run in app_document_index_runs
    (app.rag.ingestion.runs); this reads it at every scrape. Two small
    queries; a database error leaves these metrics out of that scrape.
    """

    def collect(self) -> Any:
        from prometheus_client.core import GaugeMetricFamily
        from sqlalchemy import select

        from app.database.connection import SessionLocal
        from app.database.models import DocumentIndexRun
        from app.rag.embeddings import MODEL_NAME
        from app.rag.vector_store import chunks_by_embedding_model

        try:
            with SessionLocal() as db:
                run = db.scalar(
                    select(DocumentIndexRun).order_by(DocumentIndexRun.finished_at.desc()).limit(1)
                )
            chunks = chunks_by_embedding_model()
        except Exception:
            return

        by_model = GaugeMetricFamily(
            "nexora_document_index_chunks",
            "Chunks in the document index, by the embedding model that wrote them "
            '(current="false": search can\'t match them; reindex).',
            labels=["embedding_model", "current"],
        )
        for model, count in chunks.items():
            by_model.add_metric([model, str(model == MODEL_NAME).lower()], count)
        yield by_model

        if run is None:
            return

        yield GaugeMetricFamily(
            "nexora_document_index_last_run_timestamp_seconds",
            "When the latest reindex finished.",
            value=run.finished_at.timestamp(),
        )
        yield GaugeMetricFamily(
            "nexora_document_index_last_run_success",
            "1 when the latest reindex indexed every document, 0 when any failed.",
            value=1.0 if run.outcome == "ok" else 0.0,
        )
        documents = GaugeMetricFamily(
            "nexora_document_index_last_run_documents",
            "Documents in the latest reindex, by what happened to them.",
            labels=["change"],
        )
        for change, count in sorted(run.documents.items()):
            documents.add_metric([change], count)
        yield documents

        retrieval = run.retrieval or {}
        if retrieval.get("questions"):
            for name, key in (("source_recall", "source_recall@5"), ("mrr", "mrr")):
                yield GaugeMetricFamily(
                    f"nexora_document_index_retrieval_{name}",
                    f"Retrieval eval {key} right after the latest reindex.",
                    value=float(retrieval[key]),
                )
            yield GaugeMetricFamily(
                "nexora_document_index_retrieval_questions",
                "Eval questions the retrieval check could ask (their documents are indexed).",
                value=float(retrieval["questions"]),
            )


_document_index_collector: DocumentIndexCollector | None = None


def track_document_index() -> None:
    """Report the document index at every scrape (see DocumentIndexCollector).

    Registered once per process, however many apps are created.
    """

    global _document_index_collector
    if _document_index_collector is not None:
        return

    from prometheus_client import REGISTRY

    _document_index_collector = DocumentIndexCollector()
    REGISTRY.register(_document_index_collector)
