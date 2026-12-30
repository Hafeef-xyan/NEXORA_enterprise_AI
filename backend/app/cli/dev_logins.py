"""Create one sign-in account per role for a new local stack.

Used by the Docker setup job. On a database where nobody can sign in
yet, it picks the first ERP user of each role, gives each a random
password and writes the list to a file only the stack can read:

    python -m app.cli.dev_logins --out /var/lib/nexora/dev-logins.txt

If any account can already sign in, it changes nothing: passwords are
then managed with `python -m app.cli.manage_users`.

For local development and demos only. A shared or production database
gets its accounts from an administrator, one person at a time.
"""

import argparse
import os
import secrets
import sys
from pathlib import Path

from sqlalchemy import func, select, text

from app.auth import service
from app.core.config import settings
from app.database.connection import SessionLocal
from app.database.migrations import SchemaOutOfDateError, check_schema_current
from app.database.models import UserCredential

# The roles NEXORA knows, in the order the file lists them.
ROLES = ("admin", "sales", "fin", "ops", "buyer", "cs", "hr")

_FIRST_USER_OF_ROLE = text(
    "SELECT username FROM users u WHERE lower(role) = :role"
    " AND NOT EXISTS (SELECT 1 FROM app_employee_departures dep WHERE dep.user_id = u.id)"
    " ORDER BY id LIMIT 1"
)


def _any_credentials() -> bool:
    with SessionLocal() as db:
        return (db.scalar(select(func.count()).select_from(UserCredential)) or 0) > 0


def _first_users() -> list[tuple[str, str]]:
    with SessionLocal() as db:
        found = [(role, db.execute(_FIRST_USER_OF_ROLE, {"role": role}).scalar()) for role in ROLES]
    return [(role, username) for role, username in found if username]


def _write_private(path: Path, content: str) -> None:
    """Write `content` readable by this user only, replacing `path` whole."""

    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as file:
        file.write(content)
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="dev_logins")
    parser.add_argument("--out", required=True, type=Path, help="File to write the logins to.")
    args = parser.parse_args(argv)

    if settings.ENVIRONMENT == "production":
        print(
            "Refusing in production: give each person an account with\n"
            "  python -m app.cli.manage_users set-password <username>\n"
            "or an invitation from the admin screens.",
            file=sys.stderr,
        )
        return 1

    try:
        check_schema_current()
    except SchemaOutOfDateError as exc:
        print(exc, file=sys.stderr)
        return 1

    if _any_credentials():
        print("Sign-in accounts already exist; leaving them as they are.")
        return 0

    users = _first_users()
    if not users:
        print("Error: the ERP users table has no users to give accounts to.", file=sys.stderr)
        return 1

    logins = [(role, username, secrets.token_urlsafe(15)) for role, username in users]
    lines = [
        "# NEXORA sign-in accounts for this local stack, one per role.",
        "# Made on first start. Change one with:",
        "#   docker compose exec api python -m app.cli.manage_users set-password <username>",
        "",
        *(f"{role:<6} {username:<24} {password}" for role, username, password in logins),
        "",
    ]
    # The file first: if it can't be written, no password is set that
    # nobody could read.
    _write_private(args.out, "\n".join(lines))
    for _role, username, password in logins:
        service.set_password(username, password)

    print(
        f"Created sign-in accounts for {len(logins)} roles: " + ", ".join(r for r, _, _ in logins)
    )
    print(f"Their passwords are in {args.out}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
