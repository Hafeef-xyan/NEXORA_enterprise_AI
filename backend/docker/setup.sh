#!/bin/sh
# One-shot setup for the Docker stack. Safe to run again: every step
# skips work that is already done, so it runs on each `docker compose up`.
set -eu

echo "[setup] 1/5 ERP sample data"
# The schema came from the database's init script. The generator is
# seeded (the same data every time) and refuses to touch tables that
# already hold rows.
python /nexora/data_generation/generate_python_generator.py

echo "[setup] 2/5 App tables (alembic upgrade head)"
alembic upgrade head

echo "[setup] 3/5 Company documents"
# Copies the documents that match their manifest into the stack's
# library, removes ones the manifest dropped, and indexes what changed.
# The library volume belongs to the stack, so it may be replaced.
if [ -f /nexora/documents-source/manifest.json ]; then
  python -m app.cli.documents sync --from /nexora/documents-source --replace
else
  echo "[setup] No manifest.json in NEXORA_DOCUMENTS_DIR: documents not updated."
  echo "[setup] Create one with: python -m app.cli.documents manifest <folder>"
fi

echo "[setup] 4/5 Reranker model (downloaded once, kept on a volume)"
python -c "from app.core.config import settings; from app.rag.retrieval.reranker import get_reranker; get_reranker(settings.RAG_RERANKER_MODEL)"

echo "[setup] 5/5 Sign-in accounts"
python -m app.cli.dev_logins --out "$NEXORA_STATE_DIR/dev-logins.txt"

echo "[setup] Done."
