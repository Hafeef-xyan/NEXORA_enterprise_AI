# syntax=docker/dockerfile:1.7
#
# NEXORA backend: the API and the one-shot setup job share this image.
# Build from the repository root (the setup job needs data_generation/):
#   docker build -f backend/Dockerfile .
#
# Base images are pinned by version and digest, so a rebuild gets the
# same bytes; update them deliberately (tag and digest together).
FROM python:3.14.11-slim-trixie@sha256:b58447f075a003c52493253cf319b4aec87abe91ac6903a524e761afa7466338

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    # Model downloads (embeddings, reranker) live on a volume, not in the image.
    HF_HOME=/var/cache/huggingface \
    NEXORA_STATE_DIR=/var/lib/nexora

WORKDIR /nexora/backend

# pg_dump and pg_restore for the maintenance service's backups, the same
# major version as the database (PostgreSQL 18), from the PostgreSQL
# project's own Debian repository (Debian's is older).
RUN --mount=type=cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,target=/var/lib/apt,sharing=locked \
    apt-get update \
    && apt-get install -y --no-install-recommends postgresql-common ca-certificates \
    && /usr/share/postgresql-common/pgdg/apt.postgresql.org.sh -y \
    && apt-get install -y --no-install-recommends postgresql-client-18 \
    && pg_dump --version

# CPU-only torch first: the default wheel also bundles CUDA (several GB).
# Its dependencies come from PyPI. requirements.txt pins torch==2.14.1,
# which this 2.14.1+cpu build satisfies.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install torch==2.14.1+cpu \
      --index-url https://download.pytorch.org/whl/cpu \
      --extra-index-url https://pypi.org/simple

COPY backend/requirements.txt /tmp/backend-requirements.txt
COPY data_generation/requirements.txt /tmp/data-requirements.txt
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install -r /tmp/backend-requirements.txt -r /tmp/data-requirements.txt

# A fixed, unprivileged user. These directories are volume mount
# points (compose.yaml): a new volume copies their ownership, so the
# user can write to it. Without them a fresh volume is root's.
RUN useradd --system --uid 10001 --create-home nexora \
    && mkdir -p "$HF_HOME" "$NEXORA_STATE_DIR" /var/backups/nexora \
        /nexora/knowledge_base/raw /nexora/knowledge_base/uploads \
    && chown nexora:nexora "$HF_HOME" "$NEXORA_STATE_DIR" /var/backups/nexora \
        /nexora/knowledge_base/raw /nexora/knowledge_base/uploads

COPY data_generation/erp_schema.sql data_generation/generate_python_generator.py /nexora/data_generation/
# The release version, shared with the frontend (VERSION, CHANGELOG.md).
COPY VERSION /nexora/VERSION
COPY backend/ /nexora/backend/
RUN chmod +x docker/entrypoint.sh docker/setup.sh docker/set-logins.sh

USER nexora
EXPOSE 8000
ENTRYPOINT ["docker/entrypoint.sh"]
# Behind the web container: trust its X-Forwarded-For (FORWARDED_ALLOW_IPS),
# so sign-in throttling and the audit log see the real client address.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
