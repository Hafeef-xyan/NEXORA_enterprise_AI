"""Create the secret files compose.prod.yaml reads (deploy/secrets/).

    python deploy/make_secrets.py            # create the missing ones
    python deploy/make_secrets.py --rotate NAME [NAME ...]

Every secret is random hex (URL-safe, so it can go inside a connection
URL) except the ones you are given: SMTP_PASSWORD, GROQ_API_KEY and
COHERE_API_KEY. An empty file is created for you to fill in. Existing files are never changed
unless named with --rotate. Values are never printed.

The folder is open only to you (0700). The files inside are 0644: the
containers run as their own users and must read them, and a file
mounted as a secret keeps its mode.
See deploy/README.md, "Rotate a secret", before rotating.
"""

import argparse
import os
import secrets
import sys
from pathlib import Path

SECRETS_DIR = Path(__file__).resolve().parent / "secrets"

# name -> how to make it. None: supplied by you.
GENERATED = {
    "POSTGRES_PASSWORD": lambda: secrets.token_hex(24),
    "JWT_SECRET_KEY": lambda: secrets.token_hex(32),
    "GRAFANA_ADMIN_PASSWORD": lambda: secrets.token_hex(16),
    "LANGFUSE_ADMIN_PASSWORD": lambda: secrets.token_hex(16),
    "LANGFUSE_DB_PASSWORD": lambda: secrets.token_hex(24),
    "LANGFUSE_CLICKHOUSE_PASSWORD": lambda: secrets.token_hex(24),
    "LANGFUSE_REDIS_PASSWORD": lambda: secrets.token_hex(24),
    "LANGFUSE_MINIO_PASSWORD": lambda: secrets.token_hex(24),
    "LANGFUSE_SALT": lambda: secrets.token_hex(24),
    # Langfuse requires exactly 64 hex characters.
    "LANGFUSE_ENCRYPTION_KEY": lambda: secrets.token_hex(32),
    "LANGFUSE_NEXTAUTH_SECRET": lambda: secrets.token_hex(32),
    "LANGFUSE_PUBLIC_KEY": lambda: "pk-lf-" + secrets.token_hex(16),
    "LANGFUSE_SECRET_KEY": lambda: "sk-lf-" + secrets.token_hex(24),
}
# name -> what to put in the file.
SUPPLIED = {
    "SMTP_PASSWORD": "your mail server's password",
    "GROQ_API_KEY": "your Groq API key",
    "COHERE_API_KEY": "your Cohere API key",
}

# Changing these after first start needs more than a restart: the data
# was created or encrypted with the old value (deploy/README.md,
# "Rotate a secret").
NEEDS_STEPS = {
    "POSTGRES_PASSWORD",
    "GRAFANA_ADMIN_PASSWORD",
    "LANGFUSE_DB_PASSWORD",
    "LANGFUSE_CLICKHOUSE_PASSWORD",
    "LANGFUSE_MINIO_PASSWORD",
    "LANGFUSE_ENCRYPTION_KEY",
    "LANGFUSE_SALT",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_ADMIN_PASSWORD",
}


def write(path: Path, value: str) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.unlink(missing_ok=True)
    tmp.write_text(value, encoding="utf-8")
    tmp.chmod(0o644)
    os.replace(tmp, path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--rotate",
        nargs="+",
        metavar="NAME",
        default=[],
        help="replace these generated secrets with new values",
    )
    args = parser.parse_args()

    unknown = sorted(set(args.rotate) - set(GENERATED))
    if unknown:
        parser.error(f"not a generated secret: {', '.join(unknown)}")

    SECRETS_DIR.mkdir(exist_ok=True)
    SECRETS_DIR.chmod(0o700)

    for name, make in GENERATED.items():
        path = SECRETS_DIR / name
        if path.exists() and name not in args.rotate:
            continue
        action = "rotated" if path.exists() else "created"
        write(path, make())
        note = " (follow the RUNBOOK steps before restarting)" if (
            action == "rotated" and name in NEEDS_STEPS
        ) else ""
        print(f"{action:8} {name}{note}")

    for name, what in SUPPLIED.items():
        path = SECRETS_DIR / name
        if not path.exists():
            write(path, "")
            print(f"created  {name} (empty: put {what} in it)")

    print(f"Secrets are in {SECRETS_DIR}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
