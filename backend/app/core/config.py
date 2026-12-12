# This loads configuration from .env, rather than hardcoding credentials in your application.

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str
    APP_VERSION: str
    DEBUG: bool

    DATABASE_URL: str

    GEMINI_API_KEY: str = ""
    OLLAMA_BASE_URL: str = "http://localhost:11434"

    SUPERVISOR_PRIMARY_MODEL: str = "qwen3:8b"
    SUPERVISOR_FALLBACK_MODEL: str = "gemini-3.8-flash"

    SALES_PRIMARY_MODEL: str = "qwen3:8b"
    SALES_FALLBACK_MODEL: str = "gemini-3.5-flash"

    FINANCE_PRIMARY_MODEL: str = "qwen3:8b"
    FINANCE_FALLBACK_MODEL: str = "gemini-3.5-flash"

    OPERATIONS_PRIMARY_MODEL: str = "qwen3:8b"
    OPERATIONS_FALLBACK_MODEL: str = "gemini-3.5-flash"

    INVENTORY_PRIMARY_MODEL: str = "qwen3:8b"
    INVENTORY_FALLBACK_MODEL: str = "gemini-3.5-flash"

    RAG_GENERATION_LLM: str = "qwen3:8b"
    RAG_FALLBACK_MODEL: str = "gemini-2.5-flash"
    RAG_NUM_CTX: int = 4096
    RAG_RERANKER_MODEL: str = "BAAI/bge-reranker-v2-m3"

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

    # Safety limits for domain agents and chat requests.
    AGENT_MAX_TOOL_CALLS: int = 8
    AGENT_TIMEOUT_SECONDS: float = 240.0
    CHAT_REQUEST_TIMEOUT_SECONDS: float = 600.0
    # Longer tool results are cut, so one large result cannot fill
    # the context window (or take minutes to summarise).
    TOOL_OUTPUT_MAX_CHARS: int = 12000

    # Authentication (JWT access tokens).
    # JWT_SECRET_KEY must be set in .env: at least 32 random characters.
    # Generate one with: python -c "import secrets; print(secrets.token_urlsafe(48))"
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "nexora"
    JWT_AUDIENCE: str = "nexora-api"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60

    # Account lockout after repeated failed logins.
    AUTH_MAX_FAILED_LOGINS: int = 5
    AUTH_LOCKOUT_MINUTES: int = 15
    PASSWORD_MIN_LENGTH: int = 12

    # Business dataset facts shared with the domain agents.
    BUSINESS_DATA_START_DATE: str = "2016-08-01"
    BUSINESS_DATA_END_DATE: str = "2018-08-31"
    BUSINESS_CURRENCY: str = "INR"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()