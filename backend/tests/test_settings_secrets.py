"""Settings from Docker secrets (compose.prod.yaml): one file per setting."""

from sqlalchemy.engine import make_url

from app.core.config import Settings

URL = "postgresql+psycopg://nexora@db:5432/nexora"


def test_secret_files_are_read_and_the_environment_wins(tmp_path, monkeypatch):
    (tmp_path / "JWT_SECRET_KEY").write_text("s" * 48)
    (tmp_path / "SMTP_PASSWORD").write_text("from-the-file")
    # CI sets JWT_SECRET_KEY; only SMTP_PASSWORD is in the environment here.
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    monkeypatch.setenv("SMTP_PASSWORD", "from-the-environment")

    settings = Settings(_secrets_dir=tmp_path, _env_file=None, DATABASE_URL=URL)

    assert settings.JWT_SECRET_KEY == "s" * 48
    assert settings.SMTP_PASSWORD == "from-the-environment"


def test_database_password_goes_into_the_url(tmp_path):
    # Hex, and also characters a URL would need escaped.
    (tmp_path / "DATABASE_PASSWORD").write_text("p@ss/w:rd")

    settings = Settings(_secrets_dir=tmp_path, _env_file=None, DATABASE_URL=URL)

    url = make_url(settings.DATABASE_URL)
    assert url.password == "p@ss/w:rd"
    assert (url.username, url.host, url.database) == ("nexora", "db", "nexora")


def test_without_a_database_password_the_url_is_unchanged():
    settings = Settings(_env_file=None, DATABASE_URL=URL + "?sslmode=disable")

    assert settings.DATABASE_URL == URL + "?sslmode=disable"


def test_the_version_is_the_repository_version():
    # One version for backend and frontend: VERSION at the root
    # (scripts/release.py checks the frontend's against it).
    from app.core.config import VERSION_FILE

    settings = Settings(_env_file=None, DATABASE_URL=URL)

    assert VERSION_FILE.read_text(encoding="utf-8").strip() == settings.APP_VERSION
    assert settings.APP_VERSION.count(".") == 2
