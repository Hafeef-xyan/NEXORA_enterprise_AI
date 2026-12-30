"""Application settings, read from environment variables, .env and
Docker secrets (a file per setting in /run/secrets, used by
compose.prod.yaml; the environment wins over them).

See backend/.env.example for every setting with a short description.
"""

from decimal import Decimal
from pathlib import Path
from typing import Literal, Self
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

# Where Docker mounts secrets. Read only when it exists.
SECRETS_DIR = Path("/run/secrets")

# The release version, one for backend and frontend: VERSION at the
# repository root (/nexora/VERSION in the image).
VERSION_FILE = Path(__file__).resolve().parents[3] / "VERSION"


def _release_version() -> str:
    try:
        return VERSION_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return "0.0.0"


# Verified available on 2026-12-12; gemini-2.5-flash was retired.
DEFAULT_GEMINI_FALLBACK = "gemini-3.8-flash"


class Settings(BaseSettings):
    APP_NAME: str = "NEXORA Enterprise AI Platform"
    APP_VERSION: str = Field(default_factory=_release_version)
    DEBUG: bool = False

    # "production" refuses to start with settings that are only safe on
    # a developer's machine (see app/core/production.py) and hides the
    # interactive API docs.
    ENVIRONMENT: Literal["development", "production"] = "development"

    # Prometheus metrics at GET /metrics (not under /api: the web
    # container never forwards it; scrape it on the internal network).
    METRICS_ENABLED: bool = True

    # Logging: level and one-JSON-object-per-line output.
    LOG_LEVEL: str = "INFO"
    LOG_JSON: bool = False

    # Browser origins allowed to call the API (the frontend).
    CORS_ORIGINS: list[str] = [
        "http://localhost:5173",
        "http://localhost:3000",
    ]

    DATABASE_URL: str
    # The database password, when it is kept apart from DATABASE_URL (a
    # Docker secret in production): it replaces the URL's password.
    DATABASE_PASSWORD: str = ""
    # Connections the API keeps open, and how many more it may open in
    # a burst. FastAPI runs sync routes on up to 40 threads; each holds
    # at most one connection.
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    # Wait this long for a free connection, then fail the request.
    DB_POOL_TIMEOUT_SECONDS: float = 10.0
    # Any one SQL statement from the API is cancelled after this long,
    # so a runaway query can't hold a connection. 0 turns it off.
    DB_STATEMENT_TIMEOUT_MS: int = 30000

    # Who runs the models. The defaults run on this machine, for
    # development; compose.prod.yaml uses the external APIs, which are
    # sent the questions, ERP data and document text they work on.
    #   LLM_PROVIDER        supervisor, agents and document answers
    #   EMBEDDING_PROVIDER  finding documents (a change re-indexes them)
    #   RERANKER_PROVIDER   ranking the documents found
    # Hold-to-talk has SPEECH_PROVIDER, below.
    LLM_PROVIDER: Literal["ollama", "groq"] = "ollama"
    EMBEDDING_PROVIDER: Literal["local", "cohere"] = "local"
    RERANKER_PROVIDER: Literal["local", "cohere"] = "local"

    # Groq (LLM_PROVIDER=groq, SPEECH_PROVIDER=groq). Its limits are
    # counted per model, so the work is spread over three models, and
    # each falls back to one that isn't its own.
    GROQ_API_KEY: str = ""
    GROQ_SUPERVISOR_MODEL: str = "openai/gpt-oss-20b"
    GROQ_SUPERVISOR_FALLBACK_MODEL: str = "openai/gpt-oss-120b"
    GROQ_AGENT_MODEL: str = "openai/gpt-oss-120b"
    GROQ_AGENT_FALLBACK_MODEL: str = "openai/gpt-oss-20b"
    GROQ_RAG_MODEL: str = "qwen/qwen3.8-27b"
    GROQ_RAG_FALLBACK_MODEL: str = "openai/gpt-oss-120b"
    GROQ_SPEECH_MODEL: str = "whisper-large-v3-turbo"

    # Cohere (EMBEDDING_PROVIDER=cohere, RERANKER_PROVIDER=cohere).
    COHERE_API_KEY: str = ""
    COHERE_EMBEDDING_MODEL: str = "embed-v5.0-fast"
    COHERE_RERANKER_MODEL: str = "rerank-v5.0-fast"

    # Ollama (LLM_PROVIDER=ollama), with Gemini as its fallback when
    # there is a key.
    GEMINI_API_KEY: str = ""
    OLLAMA_BASE_URL: str = "http://localhost:11434"

    # One model for the supervisor and the agents: a second, larger
    # model doesn't fit beside it in 8 GB of GPU memory, and swapping
    # them made answers about 4x slower (measured 2026-12-16: routing
    # 35.5 s -> 5.0 s a question, 30/30 -> 29/30 on the routing eval).
    SUPERVISOR_PRIMARY_MODEL: str = "qwen3:8b"
    SUPERVISOR_FALLBACK_MODEL: str = DEFAULT_GEMINI_FALLBACK

    SALES_PRIMARY_MODEL: str = "qwen3:8b"
    SALES_FALLBACK_MODEL: str = DEFAULT_GEMINI_FALLBACK

    FINANCE_PRIMARY_MODEL: str = "qwen3:8b"
    FINANCE_FALLBACK_MODEL: str = DEFAULT_GEMINI_FALLBACK

    OPERATIONS_PRIMARY_MODEL: str = "qwen3:8b"
    OPERATIONS_FALLBACK_MODEL: str = DEFAULT_GEMINI_FALLBACK

    INVENTORY_PRIMARY_MODEL: str = "qwen3:8b"
    INVENTORY_FALLBACK_MODEL: str = DEFAULT_GEMINI_FALLBACK

    HR_PRIMARY_MODEL: str = "qwen3:8b"
    HR_FALLBACK_MODEL: str = DEFAULT_GEMINI_FALLBACK

    RAG_GENERATION_LLM: str = "qwen3:8b"
    # Grades RAG answers in the evaluation only (LLM-as-judge). A
    # different, larger model than the one that wrote the answers.
    EVAL_JUDGE_MODEL: str = "qwen2.5:14b-instruct-q4_K_M"
    EVAL_JUDGE_FALLBACK_MODEL: str = DEFAULT_GEMINI_FALLBACK
    RAG_FALLBACK_MODEL: str = DEFAULT_GEMINI_FALLBACK
    # Context window for document answers, when RAG_GENERATION_LLM is a
    # model no agent uses. On an agent's model it gets AGENT_NUM_CTX, so
    # Ollama never reloads the model to switch (app/llm/factory.py).
    RAG_NUM_CTX: int = 4096
    RAG_RERANKER_MODEL: str = "BAAI/bge-reranker-v2-m3"
    # The document library: the PDFs the indexer reads. Empty means
    # knowledge_base/raw in the repository (git-ignored). Fill it with
    # `python -m app.cli.documents sync --from <folder>`.
    DOCUMENTS_LIBRARY_DIR: str = ""

    # Generation defaults
    LLM_TEMPERATURE: float = 0.0
    LLM_TIMEOUT_SECONDS: float = 60.0

    # Context window for supervisor and domain agents (Ollama).
    # Tool results, tasks and previous agent results must fit here,
    # otherwise Ollama silently truncates the start of the prompt.
    AGENT_NUM_CTX: int = 8192

    # Disable "thinking" output on reasoning models such as qwen3,
    # so <think> blocks never leak into answers or structured output.
    OLLAMA_REASONING: bool = False
    # How long Ollama keeps a model in GPU memory after a request (sent
    # with every request). Ollama's own default, 5m, unloads it between
    # quiet periods, and the next question then waits for a reload.
    # "-1" keeps it loaded until Ollama stops.
    OLLAMA_KEEP_ALIVE: str = "30m"

    # Safety limits for domain agents and chat requests.
    AGENT_MAX_TOOL_CALLS: int = 8
    # A tool that failed this many times in one task isn't called again.
    AGENT_MAX_FAILURES_PER_TOOL: int = 2
    AGENT_TIMEOUT_SECONDS: float = 240.0
    CHAT_REQUEST_TIMEOUT_SECONDS: float = 600.0
    RAG_REQUEST_TIMEOUT_SECONDS: float = 180.0

    # Speech to text for hold-to-talk (app/services/speech_service.py).
    # "local" runs Whisper on the processor, for development; "groq"
    # sends the recording to Groq (GROQ_SPEECH_MODEL); "off" hides the
    # button.
    SPEECH_PROVIDER: Literal["local", "groq", "off"] = "local"
    # A faster-whisper model (Hugging Face name, or a folder). Exact
    # rather than quick: 7-10 s a sentence on a laptop processor.
    SPEECH_MODEL: str = "mobiuslabsgmbh/faster-whisper-large-v3-turbo"
    SPEECH_CPU_THREADS: int = Field(default=8, ge=1)
    # 30 s of audio is just under the web server's 1 MB request limit.
    SPEECH_MAX_SECONDS: int = Field(default=30, ge=1, le=30)
    # One recording at a time; others wait this long, then get 503.
    SPEECH_MAX_WAIT_SECONDS: float = Field(default=20.0, gt=0)
    SPEECH_RATE_LIMIT_PER_MINUTE: int = 20

    # Largest PDF an administrator may upload for document search.
    DOCUMENT_UPLOAD_MAX_MB: int = 20

    # Per-user limits on chat and /rag/query (each runs local LLMs).
    CHAT_RATE_LIMIT_PER_MINUTE: int = 10
    CHAT_MAX_CONCURRENT_PER_USER: int = 2

    # One limit across all users (app/llm/capacity.py): chat turns and
    # document questions running the models at once. More wait in a
    # queue; when it is full, or a wait runs out, the answer is 503 with
    # Retry-After. Size it from the load test (loadtest/README.md); keep
    # it at or below what Ollama runs in parallel (OLLAMA_NUM_PARALLEL
    # on the Ollama host). 0 turns the limit off.
    MODEL_MAX_CONCURRENT_TURNS: int = Field(default=2, ge=0)
    MODEL_QUEUE_MAX: int = Field(default=16, ge=0)
    MODEL_QUEUE_MAX_WAIT_SECONDS: float = Field(default=30.0, gt=0)
    # Longer tool results are cut, so one large result cannot fill
    # the context window (or take minutes to summarise).
    TOOL_OUTPUT_MAX_CHARS: int = 12000
    # Earlier agents' answers passed to the next agent in a sequential
    # run (and to the handoff planner). Synthesis sees every answer, so
    # it gets a larger share. Both must leave room in AGENT_NUM_CTX for
    # the system prompt, tool schemas and tool results.
    PREVIOUS_RESULTS_MAX_CHARS: int = 6000
    SYNTHESIS_RESULTS_MAX_CHARS: int = 16000

    # Authentication (JWT access tokens).
    # JWT_SECRET_KEY must be set in .env: at least 32 random characters.
    # Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "nexora"
    JWT_AUDIENCE: str = "nexora-api"
    # Short-lived: a client renews it with the refresh token.
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    # Refresh tokens rotate on every use; each one is valid this long.
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    # A sign-in session ends after this, however often it is refreshed.
    SESSION_MAX_DAYS: int = 30
    # Browsers get the refresh token as an httpOnly cookie on /auth only.
    REFRESH_COOKIE_NAME: str = "nexora_refresh"
    # Keep True: browsers allow Secure cookies on http://localhost too.
    REFRESH_COOKIE_SECURE: bool = True

    # Account lockout after repeated failed logins.
    AUTH_MAX_FAILED_LOGINS: int = 5
    AUTH_LOCKOUT_MINUTES: int = 15
    # Failed logins allowed per client IP inside the window, across all
    # usernames. Stops one client guessing across accounts or locking
    # other users out (see app/auth/throttle.py).
    AUTH_MAX_FAILED_LOGINS_PER_IP: int = 20
    AUTH_IP_WINDOW_MINUTES: int = 15

    # Email (password reset and invitations), over SMTP. Locally this is
    # Mailpit: `docker compose up -d mailpit`, then read the mail at
    # http://localhost:8025. Empty SMTP_HOST: no email is sent (reset
    # requests still answer the same; invitations report it).
    SMTP_HOST: str = ""
    SMTP_PORT: int = 1025
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    # STARTTLS after connecting (real mail servers on port 587).
    SMTP_STARTTLS: bool = False
    SMTP_TIMEOUT_SECONDS: float = 10
    MAIL_FROM: str = "NEXORA <no-reply@nexora.local>"
    # Where people open the app; links in emails start with it.
    APP_PUBLIC_URL: str = "http://localhost:5173"

    # Single-use links sent by email.
    PASSWORD_RESET_EXPIRE_MINUTES: int = 30
    INVITE_EXPIRE_HOURS: int = 72
    # The company's calendar: when a leaver's last working day is over.
    BUSINESS_TIMEZONE: str = "Asia/Kolkata"
    # The most a seller may take off a product when recording a sale.
    SALE_MAX_DISCOUNT_PERCENT: Decimal = Field(default=Decimal(10), ge=0, le=100)
    # Reset requests per email address per hour, and per client IP in
    # AUTH_IP_WINDOW_MINUTES. Over either, no email is sent; the reply
    # is the same, so it reveals nothing.
    PASSWORD_RESET_MAX_PER_ACCOUNT: int = 3
    PASSWORD_RESET_MAX_PER_IP: int = 10

    # Human in the loop: when an answer contains personal contact
    # details (emails, phones) for a user allowed to see them, pause
    # and ask the user to confirm before showing them. Until then they
    # see the answer with those details masked.
    PII_CONFIRMATION_REQUIRED: bool = True

    # Shared store for rate limits and the login throttle across API
    # processes. Empty: in-memory (one process only). Example:
    # redis://localhost:6379/0
    REDIS_URL: str = ""
    REDIS_KEY_PREFIX: str = "nexora:"

    # MCP over HTTP for external clients (python -m app.mcp.http_server).
    # Callers sign in with a NEXORA access token issued by the API.
    MCP_HTTP_HOST: str = "127.0.0.1"
    MCP_HTTP_PORT: int = 8001
    # Public addresses, used in the OAuth metadata MCP clients read.
    API_PUBLIC_URL: str = "http://localhost:8000"
    MCP_PUBLIC_URL: str = "http://localhost:8001"
    PASSWORD_MIN_LENGTH: int = 12

    # LLMOps: traces of every chat turn to a self-hosted Langfuse
    # (llmops/compose.yaml; see app/core/tracing.py). Traces hold
    # questions, ERP figures and answers, so point this at your own
    # Langfuse, never a shared cloud project.
    LANGFUSE_ENABLED: bool = False
    LANGFUSE_HOST: str = "http://localhost:3100"
    # Where administrators open Langfuse in a browser, for "Open trace"
    # links (LANGFUSE_HOST may be an address only the API can reach).
    # Empty: no links. The project is the one llmops/compose.yaml creates.
    LANGFUSE_UI_URL: str = "http://localhost:3100"
    LANGFUSE_PROJECT_ID: str = "nexora"
    LANGFUSE_PUBLIC_KEY: str = ""
    LANGFUSE_SECRET_KEY: str = ""
    # Share of chat turns traced, 0.0 to 1.0.
    LANGFUSE_SAMPLE_RATE: float = Field(default=1.0, ge=0.0, le=1.0)
    # Replace email addresses and phone numbers in traces with a marker.
    LANGFUSE_MASK_CONTACT_DETAILS: bool = True
    # Expected Ollama model digests, as JSON: {"qwen3:8b": "500a1f067a9f"}.
    # The readiness check fails when an installed model no longer
    # matches, so a re-pulled model cannot silently change answers.
    # `python -m app.cli.llmops versions` prints the current digests.
    OLLAMA_MODEL_DIGESTS: dict[str, str] = {}

    # Data lifecycle (app/maintenance; the maintenance service runs it).
    # How many days each kind of record is kept; 0 keeps it for good.
    # Conversations count from their last message; sessions and email
    # links from when they expired, were revoked or were used.
    AUDIT_RETENTION_DAYS: int = Field(default=365, ge=0)
    CONVERSATION_RETENTION_DAYS: int = Field(default=365, ge=0)
    FEEDBACK_RETENTION_DAYS: int = Field(default=365, ge=0)
    AUTH_SESSION_RETENTION_DAYS: int = Field(default=30, ge=0)
    AUTH_LINK_RETENTION_DAYS: int = Field(default=7, ge=0)
    DOCUMENT_INDEX_RUN_RETENTION_DAYS: int = Field(default=180, ge=0)
    # Langfuse traces (when LANGFUSE_ENABLED): questions and answers.
    LANGFUSE_TRACE_RETENTION_DAYS: int = Field(default=90, ge=0)
    # Backups: where they go, how many of each to keep, how often to
    # take one and test a restore, and the address /metrics serves on.
    BACKUP_DIR: str = "/var/backups/nexora"
    BACKUP_KEEP: int = Field(default=14, ge=1)
    BACKUP_INTERVAL_HOURS: float = Field(default=24.0, gt=0)
    RESTORE_DRILL_INTERVAL_DAYS: float = Field(default=7.0, gt=0)
    MAINTENANCE_METRICS_PORT: int = 9109

    # Business dataset facts shared with the domain agents.
    BUSINESS_DATA_START_DATE: str = "2016-08-01"
    BUSINESS_DATA_END_DATE: str = "2018-08-31"
    BUSINESS_CURRENCY: str = "INR"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        secrets_dir=SECRETS_DIR if SECRETS_DIR.is_dir() else None,
    )

    @field_validator("BUSINESS_TIMEZONE")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        # Every sign-in uses it, so a typo should stop the start, not them.
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"unknown time zone {value!r}") from exc
        return value

    @model_validator(mode="after")
    def _database_password(self) -> Self:
        if self.DATABASE_PASSWORD:
            url = make_url(self.DATABASE_URL).set(password=self.DATABASE_PASSWORD)
            self.DATABASE_URL = url.render_as_string(hide_password=False)
        return self


def missing_api_keys(settings: Settings) -> list[str]:
    """Keys the chosen model providers need and don't have."""

    needed = {
        "GROQ_API_KEY": "groq" in (settings.LLM_PROVIDER, settings.SPEECH_PROVIDER),
        "COHERE_API_KEY": "cohere" in (settings.EMBEDDING_PROVIDER, settings.RERANKER_PROVIDER),
    }
    return [name for name, used in needed.items() if used and not getattr(settings, name).strip()]


def check_model_keys(settings: Settings) -> None:
    """Refuse to start without them: every question would fail."""

    if missing := missing_api_keys(settings):
        raise RuntimeError(
            f"Missing {' and '.join(missing)}: add it to .env, or set the *_PROVIDER "
            "settings back to the local models (see .env.example)."
        )


settings = Settings()
