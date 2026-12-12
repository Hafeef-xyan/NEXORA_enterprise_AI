"""Administrator command line for NEXORA sign-in accounts.

Users come from the ERP users table; this only manages their NEXORA
credentials. There is no self sign-up.

Run from the backend folder:

    python -m app.cli.manage_users set-password <username or email>
    python -m app.cli.manage_users disable <username or email>
    python -m app.cli.manage_users enable <username or email>
    python -m app.cli.manage_users list

set-password prompts for the password. To script it, pipe it in with
--password-stdin. Passwords are never accepted as an argument, so
they do not end up in shell history.
"""

import argparse
import getpass
import sys

from sqlalchemy import text

from app.auth import service
from app.database.connection import SessionLocal
from app.database.migrations import SchemaOutOfDateError, check_schema_current


def _read_password(from_stdin: bool) -> str:
    if from_stdin:
        return sys.stdin.readline().rstrip("\r\n")

    first = getpass.getpass("New password: ")
    second = getpass.getpass("Repeat password: ")

    if first != second:
        raise ValueError("Passwords do not match.")

    return first


def _list_accounts() -> None:
    query = text(
        """
        SELECT u.username, u.role, c.is_active, c.locked_until,
               c.last_login_at
        FROM app_user_credentials c
        JOIN users u ON u.id = c.user_id
        ORDER BY u.role, u.username
        """
    )

    with SessionLocal() as db:
        rows = db.execute(query).all()

    if not rows:
        print("No accounts have credentials yet.")
        return

    for row in rows:
        state = "active" if row.is_active else "disabled"
        if row.locked_until:
            state += f", locked until {row.locked_until:%Y-%m-%d %H:%M}"
        print(
            f"{row.username:28} {row.role:8} {state:30} "
            f"last login: {row.last_login_at or '-'}"
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="manage_users")
    commands = parser.add_subparsers(dest="command", required=True)

    set_pw = commands.add_parser("set-password")
    set_pw.add_argument("login")
    set_pw.add_argument("--password-stdin", action="store_true")

    commands.add_parser("disable").add_argument("login")
    commands.add_parser("enable").add_argument("login")
    commands.add_parser("list")

    args = parser.parse_args(argv)
    try:
        check_schema_current()
    except SchemaOutOfDateError as exc:
        print(exc, file=sys.stderr)
        return 1

    try:
        if args.command == "set-password":
            password = _read_password(args.password_stdin)
            user = service.set_password(args.login, password)
            print(f"Password set for {user.username} (role {user.role}).")
        elif args.command in ("disable", "enable"):
            user = service.set_active(args.login, args.command == "enable")
            print(f"{user.username} is now {args.command}d.")
        else:
            _list_accounts()
    except (LookupError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
