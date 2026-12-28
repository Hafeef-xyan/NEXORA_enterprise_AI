"""Startup checks for ENVIRONMENT=production.

The defaults are made for a developer's machine: a well-known database
password, email caught by Mailpit, plain-HTTP links. In production the
API refuses to start while any of them is still in place, and names
every problem at once, so one restart fixes them all.

Some settings are a policy choice rather than a mistake (sending data
to a cloud model, tracing to Langfuse's cloud). Those are logged as
warnings, not refused.
"""

import logging
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from app.core.config import Settings

logger = logging.getLogger(__name__)

# Passwords from the examples and the local stack: never in production.
WELL_KNOWN_DB_PASSWORDS = frozenset(
    {"", "nexora", "nexora-ci", "change_me", "postgres", "password"}
)

# Mail hosts that only catch mail locally.
LOCAL_MAIL_CATCHERS = frozenset({"mailpit", "mailhog", "maildev"})

# The Langfuse project keys of the local stack (llmops/compose.yaml).
LOCAL_LANGFUSE_KEYS = frozenset({"pk-lf-nexora-local", "sk-lf-nexora-local"})

# Langfuse's hosted service: traces would leave your infrastructure.
LANGFUSE_CLOUD_SUFFIX = "cloud.langfuse.com"


class UnsafeProductionSettingsError(RuntimeError):
    """ENVIRONMENT=production with settings only safe for development."""


def production_problems(settings: Settings) -> list[str]:
    """Every setting that is unsafe in production, as readable sentences."""

    problems: list[str] = []

    if settings.DEBUG:
        problems.append("DEBUG is on: it logs every SQL statement and shows debug details.")

    try:
        password = make_url(settings.DATABASE_URL).password or ""
    except Exception:
        password = ""
    if password.lower() in WELL_KNOWN_DB_PASSWORDS:
        problems.append(
            "DATABASE_URL uses an empty or well-known password: set a strong, "
            "unique database password."
        )

    if urlsplit(settings.APP_PUBLIC_URL).scheme != "https":
        problems.append(
            "APP_PUBLIC_URL is not https://: links in password-reset and "
            "invitation emails would travel in plain text."
        )

    for origin in settings.CORS_ORIGINS:
        if origin == "*" or urlsplit(origin).scheme != "https":
            problems.append(
                f"CORS_ORIGINS allows {origin!r}: list only the app's own https:// "
                "origins (or none, when the web server serves app and API together)."
            )

    if not settings.REFRESH_COOKIE_SECURE:
        problems.append("REFRESH_COOKIE_SECURE is off: the sign-in cookie could be sent over HTTP.")

    smtp_host = settings.SMTP_HOST.strip().lower()
    if not smtp_host:
        problems.append(
            "SMTP_HOST is empty: password resets and invitations can't be sent. "
            "Set a real mail server."
        )
    elif smtp_host in LOCAL_MAIL_CATCHERS:
        problems.append(
            f"SMTP_HOST is {settings.SMTP_HOST!r}, a local mail catcher: no email "
            "would reach anyone. Set a real mail server."
        )

    if settings.LANGFUSE_ENABLED and (
        {settings.LANGFUSE_PUBLIC_KEY, settings.LANGFUSE_SECRET_KEY} & LOCAL_LANGFUSE_KEYS
    ):
        problems.append(
            "LANGFUSE_PUBLIC_KEY / LANGFUSE_SECRET_KEY are the local stack's keys: "
            "anyone who reads the repository could write to or read your traces."
        )

    return problems


def production_warnings(settings: Settings) -> list[str]:
    """Allowed in production, but someone should have decided it."""

    warnings: list[str] = []

    if settings.LLM_PROVIDER == "groq":
        warnings.append(
            "LLM_PROVIDER is groq: questions, ERP data, document passages and "
            "personal details are sent to Groq."
        )

    if settings.SPEECH_PROVIDER == "groq":
        warnings.append("SPEECH_PROVIDER is groq: voice recordings are sent to Groq.")

    if "cohere" in (settings.EMBEDDING_PROVIDER, settings.RERANKER_PROVIDER):
        warnings.append(
            "Document search uses Cohere: questions and the text of every indexed "
            "document are sent to Cohere."
        )

    if settings.LLM_PROVIDER == "ollama" and settings.GEMINI_API_KEY.strip():
        warnings.append(
            "GEMINI_API_KEY is set: when a local model fails, questions, ERP data "
            "and personal details are sent to Google's Gemini API."
        )

    langfuse_host = (urlsplit(settings.LANGFUSE_HOST).hostname or "").lower()
    if settings.LANGFUSE_ENABLED and langfuse_host.endswith(LANGFUSE_CLOUD_SUFFIX):
        warnings.append(
            "LANGFUSE_HOST is Langfuse's cloud: questions, ERP data and answers "
            "are sent there. Use the self-hosted Langfuse (llmops/compose.yaml)."
        )

    if settings.LANGFUSE_ENABLED and not settings.LANGFUSE_MASK_CONTACT_DETAILS:
        warnings.append(
            "LANGFUSE_MASK_CONTACT_DETAILS is off: customer email addresses and "
            "phone numbers are stored in traces."
        )

    if settings.SMTP_HOST.strip() and not settings.SMTP_STARTTLS:
        warnings.append(
            "SMTP_STARTTLS is off: password-reset links travel to the mail server "
            "unencrypted unless it is on this host or network."
        )

    return warnings


def check_production_settings(settings: Settings) -> None:
    """Refuse to start in production with development-only settings."""

    if settings.ENVIRONMENT != "production":
        return

    for warning in production_warnings(settings):
        logger.warning("Production setting: %s", warning)

    problems = production_problems(settings)
    if problems:
        listed = "\n".join(f"  - {problem}" for problem in problems)
        raise UnsafeProductionSettingsError(
            f"ENVIRONMENT=production, but these settings are only safe for development:\n{listed}"
        )
