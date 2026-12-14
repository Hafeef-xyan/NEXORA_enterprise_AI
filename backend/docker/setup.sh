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
if find /nexora/knowledge_base/raw -name '*.pdf' 2>/dev/null | grep -q .; then
  python -m app.rag.ingestion.pipeline
else
  echo "[setup] No PDFs in knowledge_base/raw: document search will find nothing."
fi

echo "[setup] 4/5 Reranker model (downloaded once, kept on a volume)"
python -c "from app.core.config import settings; from app.rag.retrieval.reranker import get_reranker; get_reranker(settings.RAG_RERANKER_MODEL)"

echo "[setup] 5/5 Sign-in accounts"
python -m app.cli.dev_logins --out "$NEXORA_STATE_DIR/dev-logins.txt"

echo "[setup] Done."
