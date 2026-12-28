#!/bin/sh
# One-shot setup for the Docker stack. Safe to run again: every step
# skips work that is already done, so it runs on each `docker compose up`.
set -eu

# The data generator reads the database password from DB_PASSWORD; in
# production it is a Docker secret.
if [ -s /run/secrets/DATABASE_PASSWORD ]; then
  DB_PASSWORD=$(cat /run/secrets/DATABASE_PASSWORD)
  export DB_PASSWORD
elif [ -n "${DATABASE_PASSWORD:-}" ]; then
  export DB_PASSWORD="$DATABASE_PASSWORD"
fi

# A managed database (Cloud SQL) starts empty: the Postgres container's
# init scripts, which make the vector extension and the ERP tables, never
# ran there. PREPARE_DATABASE=true does the same, only when they're missing.
if [ "${PREPARE_DATABASE:-false}" = "true" ]; then
  echo "[setup] Preparing the database"
  export PGHOST="$DB_HOST" PGPORT="$DB_PORT" PGDATABASE="$DB_NAME" PGUSER="$DB_USER" PGPASSWORD="$DB_PASSWORD"
  psql -q -v ON_ERROR_STOP=1 -f docker/postgres-init.sql
  if [ "$(psql -tA -v ON_ERROR_STOP=1 -c "select to_regclass('public.users') is null")" = "t" ]; then
    psql -q -v ON_ERROR_STOP=1 --single-transaction -o /dev/null -f /nexora/data_generation/erp_schema.sql
  fi
fi

echo "[setup] 1/6 ERP sample data"
# The schema came from the database's init script. The generator is
# seeded (the same data every time) and refuses to touch tables that
# already hold rows.
python /nexora/data_generation/generate_python_generator.py

echo "[setup] 2/6 App tables (alembic upgrade head)"
alembic upgrade head

echo "[setup] 3/6 Company documents"
# Copies the documents that match their manifest into the stack's
# library, removes ones the manifest dropped, and indexes what changed.
# The library volume belongs to the stack, so it may be replaced.
if [ -f /nexora/documents-source/manifest.json ]; then
  python -m app.cli.documents sync --from /nexora/documents-source --replace
else
  echo "[setup] No manifest.json in NEXORA_DOCUMENTS_DIR: documents not updated."
  echo "[setup] Create one with: python -m app.cli.documents manifest <folder>"
fi

echo "[setup] 4/6 Reranker model (local only: downloaded once, kept on a volume)"
python -c "from app.rag.retrieval.reranker import build_reranker; build_reranker()"

echo "[setup] 5/6 Speech model (local only: downloaded once, kept on a volume)"
# Only for the talk button: without it, the app works and hides that.
python -m app.cli.speech download || echo "[setup] No speech model: the talk button stays hidden."

echo "[setup] 6/6 Sign-in accounts"
if [ "${ENVIRONMENT:-development}" = "production" ]; then
  # No shared accounts in production: each person gets their own.
  echo "[setup] Production: no accounts are made. The first administrator:"
  echo "[setup]   docker compose ... exec api python -m app.cli.manage_users set-password <username>"
else
  python -m app.cli.dev_logins --out "$NEXORA_STATE_DIR/dev-logins.txt"
fi

echo "[setup] Done."
