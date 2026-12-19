"""Administrator command line for branch access levels.

Levels: super_admin, ceo, regional_manager, branch_manager, employee
(app/auth/branch_access.py). A user with no level set gets the default:
ERP admins are Super Admins, everyone else an Employee of their own
branch.

Run from the backend folder:

    python -m app.cli.manage_access list [--all-users]
    python -m app.cli.manage_access show <username or email>
    python -m app.cli.manage_access set <login> ceo
    python -m app.cli.manage_access set <login> regional_manager --region Kerala
    python -m app.cli.manage_access set <login> branch_manager --branch Kochi
    python -m app.cli.manage_access set <login> employee --branch Kochi --branch Kozhikode
    python -m app.cli.manage_access reset <login>
    python -m app.cli.manage_access regions

Changes apply from the user's next request. Each one is audited.
"""

import argparse
import sys

from sqlalchemy import text

from app.auth.branch_access import ACCESS_LEVELS, LEVEL_LABELS
from app.database.connection import SessionLocal
from app.database.migrations import SchemaOutOfDateError, check_schema_current
from app.services import access_service
from app.services.access_service import AccessSummary


def _line(summary: AccessSummary) -> str:
    branches = (
        "all branches" if summary.all_branches else (", ".join(summary.branches) or "no branch")
    )
    region = f" ({summary.region})" if summary.region else ""
    default = "" if summary.explicit else "  [default]"
    level = LEVEL_LABELS.get(summary.level, summary.level)
    return f"{summary.username:24} {summary.role:6} {level + region:28} {branches}{default}"


def _regions() -> None:
    query = text(
        """
        SELECT r.name, string_agg(b.name, ', ' ORDER BY b.id) AS branches
        FROM app_regions r
        LEFT JOIN app_region_branches rb ON rb.region_id = r.id
        LEFT JOIN branches b ON b.id = rb.branch_id
        GROUP BY r.name ORDER BY r.name
        """
    )
    with SessionLocal() as db:
        for row in db.execute(query).all():
            print(f"{row.name:12} {row.branches or '-'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="manage_access")
    commands = parser.add_subparsers(dest="command", required=True)

    listing = commands.add_parser("list")
    listing.add_argument("--all-users", action="store_true", help="include users without a login")
    commands.add_parser("show").add_argument("login")
    setter = commands.add_parser("set")
    setter.add_argument("login")
    setter.add_argument("level", choices=ACCESS_LEVELS)
    setter.add_argument("--region")
    setter.add_argument("--branch", action="append", default=[])
    commands.add_parser("reset").add_argument("login")
    commands.add_parser("regions")

    args = parser.parse_args(argv)
    try:
        check_schema_current()
    except SchemaOutOfDateError as exc:
        print(exc, file=sys.stderr)
        return 1

    try:
        if args.command == "list":
            for summary in access_service.list_access(only_with_login=not args.all_users):
                print(_line(summary))
        elif args.command == "show":
            print(_line(access_service.get_access(args.login)))
        elif args.command == "set":
            summary = access_service.set_access(
                args.login, args.level, region=args.region, branches=args.branch
            )
            print(_line(summary))
        elif args.command == "reset":
            print(_line(access_service.reset_access(args.login)))
        else:
            _regions()
    except (LookupError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
