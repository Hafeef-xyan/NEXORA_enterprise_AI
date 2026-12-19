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


def track_db_pool(pool: Any) -> None:
    """Report a SQLAlchemy QueuePool's use at every scrape."""

    checked_out: Callable[[], float] = pool.checkedout
    DB_POOL_CHECKED_OUT.set_function(checked_out)
    DB_POOL_SIZE.set(settings.DB_POOL_SIZE + settings.DB_MAX_OVERFLOW)
