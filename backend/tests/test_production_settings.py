"""ENVIRONMENT=production refuses development-only settings."""

import pytest
from fastapi.testclient import TestClient

from app.core import production
from app.core.config import Settings
from app.core.production import (
    UnsafeProductionSettingsError,
    check_production_settings,
    production_problems,
    production_warnings,
)
from app.database.connection import connect_args
from app.main import create_app
from tests.test_api import no_runtime

SAFE = {
    "ENVIRONMENT": "production",
    "DATABASE_URL": "postgresql+psycopg://nexora:k3J9-long-random@db:5432/nexora",
    "JWT_SECRET_KEY": "x" * 48,
    "APP_PUBLIC_URL": "https://nexora.example.com",
    "CORS_ORIGINS": [],
    "SMTP_HOST": "smtp.example.com",
    "SMTP_PORT": 587,
    "SMTP_STARTTLS": True,
    "GEMINI_API_KEY": "",
    "LANGFUSE_ENABLED": False,
}

# Tracing on, to the self-hosted Langfuse, with the project's own keys.
TRACED = {
    "LANGFUSE_ENABLED": True,
    "LANGFUSE_HOST": "http://langfuse-web:3000",
    "LANGFUSE_PUBLIC_KEY": "pk-lf-1f0c7a",
    "LANGFUSE_SECRET_KEY": "sk-lf-93be2d",
}


def settings(**changes) -> Settings:
    # _env_file=None: only these values, not the developer's .env.
    return Settings(_env_file=None, **{**SAFE, **changes})


def test_safe_production_settings_start():
    assert production_problems(settings()) == []
    assert production_warnings(settings()) == []
    check_production_settings(settings())


def test_self_hosted_tracing_is_safe():
    assert production_problems(settings(**TRACED)) == []
    assert production_warnings(settings(**TRACED)) == []


def test_development_is_never_checked():
    check_production_settings(settings(ENVIRONMENT="development", DEBUG=True, SMTP_HOST=""))


@pytest.mark.parametrize(
    ("change", "mentions"),
    [
        ({"DEBUG": True}, "DEBUG"),
        ({"DATABASE_URL": "postgresql+psycopg://nexora:nexora@db:5432/nexora"}, "DATABASE_URL"),
        ({"DATABASE_URL": "postgresql+psycopg://nexora@db:5432/nexora"}, "DATABASE_URL"),
        ({"APP_PUBLIC_URL": "http://nexora.example.com"}, "APP_PUBLIC_URL"),
        ({"CORS_ORIGINS": ["*"]}, "CORS_ORIGINS"),
        ({"CORS_ORIGINS": ["http://localhost:5173"]}, "CORS_ORIGINS"),
        ({"REFRESH_COOKIE_SECURE": False}, "REFRESH_COOKIE_SECURE"),
        ({"SMTP_HOST": ""}, "SMTP_HOST"),
        ({"SMTP_HOST": "mailpit"}, "SMTP_HOST"),
        ({**TRACED, "LANGFUSE_SECRET_KEY": "sk-lf-nexora-local"}, "LANGFUSE"),
    ],
)
def test_each_unsafe_setting_is_named(change, mentions):
    problems = production_problems(settings(**change))
    assert len(problems) == 1
    assert mentions in problems[0]


def test_every_problem_is_reported_at_once():
    unsafe = settings(DEBUG=True, SMTP_HOST="mailpit", APP_PUBLIC_URL="http://localhost:8080")
    with pytest.raises(UnsafeProductionSettingsError) as error:
        check_production_settings(unsafe)
    message = str(error.value)
    assert all(name in message for name in ("DEBUG", "SMTP_HOST", "APP_PUBLIC_URL"))


@pytest.mark.parametrize(
    ("change", "mentions"),
    [
        ({"GEMINI_API_KEY": "key"}, "Gemini"),
        ({"LLM_PROVIDER": "groq"}, "sent to Groq"),
        ({"SPEECH_PROVIDER": "groq"}, "voice recordings"),
        ({"EMBEDDING_PROVIDER": "cohere"}, "sent to Cohere"),
        ({**TRACED, "LANGFUSE_HOST": "https://cloud.langfuse.com"}, "Langfuse's cloud"),
        ({**TRACED, "LANGFUSE_MASK_CONTACT_DETAILS": False}, "MASK_CONTACT"),
        ({"SMTP_STARTTLS": False}, "STARTTLS"),
    ],
)
def test_policy_choices_are_warnings_not_refusals(change, mentions, caplog):
    choice = settings(**change)
    check_production_settings(choice)
    assert any(mentions in record.getMessage() for record in caplog.records)


def test_production_hides_the_api_docs(monkeypatch):
    monkeypatch.setattr(production, "check_production_settings", lambda _: None)
    monkeypatch.setattr("app.main.settings.ENVIRONMENT", "production")
    with TestClient(create_app(no_runtime)) as client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            assert client.get(path).status_code == 404
        assert "docs" not in client.get("/").json()


def test_development_serves_the_api_docs():
    with TestClient(create_app(no_runtime)) as client:
        assert client.get("/openapi.json").status_code == 200


def test_api_connections_have_a_statement_timeout():
    assert connect_args(30000)["options"] == "-c statement_timeout=30000"
    assert "options" not in connect_args(0)
    assert connect_args(0)["application_name"] == "nexora-api"
