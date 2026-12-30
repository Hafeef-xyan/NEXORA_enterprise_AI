# NEXORA

An AI assistant for a company's ERP data. Staff ask questions in plain
language; a supervisor agent plans the work and hands it to specialist
agents (sales, finance, operations, inventory and company documents),
which read the ERP database through MCP tools and search the company's
documents. Every answer shows which agents ran and which documents it
used. What a person can ask about, and see, follows their role.

Administrators get a console: usage, the audit log, answer ratings,
system health and a read-only data browser.

What each version added, and why: [version history](docs/releases/README.md).

## Run it

The whole stack (database, API, web app) starts with one command. This
section runs it on your own machine; for a server, with HTTPS, Docker
secrets and real email, see [deploy/README.md](deploy/README.md).

### Before the first start

1. **Docker** with Compose 2.24 or newer (Docker Desktop includes it).
   The containers use about 1.2 GB of memory; the backend image takes
   about 2.2 GB of disk and the search and speech models it downloads
   about 5 GB.
2. **Ollama**, running on this machine, with the model NEXORA uses for
   routing and for every agent:

   ```sh
   ollama pull qwen3:8b   # 5.2 GB
   ```

   An answer takes about 20 seconds on an 8 GB laptop GPU. The LLM
   evals also use `qwen2.5:14b-instruct-q4_K_M` (9.0 GB) as their judge.
   To use an Ollama elsewhere, set `OLLAMA_BASE_URL` (see Settings).

   **Or no local models at all:** put a Groq and a Cohere API key in
   `.env` and set the four `*_PROVIDER` settings (`.env.example`). Groq
   then runs the supervisor, the agents, document answers and
   hold-to-talk, and Cohere finds and ranks documents. Your questions and
   data are sent to them. Production does this by default.

3. **Company documents (optional).** Without them the stack indexes
   eight fictional sample documents from `knowledge_base/samples/`. To
   index the real ones, set `NEXORA_DOCUMENTS_DIR` in `.env` to their
   folder; see [Company documents](#company-documents).

### Start

```sh
docker compose up -d --wait
```

The first start takes 15 minutes or more: it builds the images, loads
the ERP sample data, indexes the documents and downloads the search
models. Later starts take about a minute, because each step skips work
already done.

Then open **http://localhost:8080**.

### Sign in

The first start creates one account per role (admin, sales, fin, ops,
buyer, cs, hr) with random passwords, kept inside the stack:

```sh
docker compose exec api cat /var/lib/nexora/dev-logins.txt
```

To set a password of your choice:

```sh
docker compose exec api python -m app.cli.manage_users set-password <username>
```

These accounts are for local use and demos. There is no sign-up. An
administrator opens **Users**, finds the person (everyone in the ERP is
listed) and sends an invitation; the person chooses their own password
from the emailed link. "Forgot your password?" on the sign-in page sends
a reset link the same way. Both links work once, and expire (30
minutes for a reset, 72 hours for an invitation).

The stack's email goes to **Mailpit**, a local inbox at
**http://localhost:8025**: nothing leaves the machine.

### Stop, or start over

```sh
docker compose down       # stop; data, models and logins are kept
docker compose down -v    # stop and delete everything
```

### Backups and data retention

The `maintenance` service, part of the stack:

- **Backs up** the database (pg_dump) and the uploaded documents every
  day, keeping the newest 14, in `NEXORA_BACKUP_DIR` or the `backups`
  volume. Each backup has a manifest with checksums and the row count of
  every table.
- **Tests a restore** every week: the newest backup goes into a scratch
  database and folder, and every table must come back with its row count.
- **Deletes** what is past its retention: audit events, conversations and
  feedback after a year, ended sessions after 30 days, used or expired
  email links after 7, Langfuse traces after 90 (`*_RETENTION_DAYS`).

```sh
docker compose exec maintenance python -m app.cli.maintenance status
docker compose exec maintenance python -m app.cli.maintenance backup
docker compose exec maintenance python -m app.cli.maintenance cleanup --dry-run
```

Grafana's _Infrastructure_ dashboard shows the last backup and drill, and
alerts fire when either fails or goes stale. Restoring, and copying
backups off this machine: [monitoring/RUNBOOK.md](monitoring/RUNBOOK.md#backups).

### Settings

Every setting has a default. To change one, copy `.env.example` to
`.env` and edit it: the port (`NEXORA_PORT`, default 8080), the database
password, where Ollama runs, and any backend setting from
`backend/.env.example`. Without `JWT_SECRET_KEY` the stack makes a
random secret on first start and keeps it.

The stack serves plain HTTP for use on this machine. Before anyone else
can reach it, put it behind HTTPS and change `POSTGRES_PASSWORD`.

Set `ENVIRONMENT=production` there. The API then refuses to start while
any development-only setting is left (a well-known database password,
Mailpit, plain-HTTP links or CORS origins, `DEBUG`), and lists every one
it found. It also hides the interactive API docs. The web container
sends a strict Content-Security-Policy and the other security headers
from `frontend/security-headers.conf`, and HSTS on HTTPS requests.
`/api/v1/health/ready` gives load balancers only `ok` or `unavailable`.
The details per component are for administrators, on the System health
screen.

### Monitoring

Prometheus, Grafana, Alertmanager and Loki run with the stack when asked
for:

```sh
docker compose --profile monitoring up -d --wait
docker compose --profile monitoring --profile gpu up -d --wait   # + NVIDIA GPU metrics
```

| Open                  | What                                                                                                       |
| --------------------- | ---------------------------------------------------------------------------------------------------------- |
| http://localhost:3000 | Grafana. User `admin`, password `GRAFANA_ADMIN_PASSWORD` (Grafana asks for a new one while it is `admin`). |
| http://localhost:9090 | Prometheus: metrics, targets, alert rules.                                                                 |
| http://localhost:9093 | Alertmanager. Alerts are emailed to Mailpit (http://localhost:8025).                                       |

Grafana's NEXORA folder has four dashboards:

- **Service overview**: traffic, errors, chat turns, agents, tools and
  sign-ins.
- **Models (LLMOps)**: model capacity (running, waiting, turned away),
  model latency per agent role, time to first token, tokens, errors and
  cloud fallback.
- **Infrastructure**: containers, GPU, PostgreSQL, Redis, nginx, and every
  service's logs.
- **Load test**: k6 runs, users at once against answer time, with what
  the model slots and the GPU did meanwhile
  ([loadtest/README.md](loadtest/README.md)).

The API's own metrics are at `/metrics` inside the stack's network. The
web container never forwards that path. Each alert has a section in
[monitoring/RUNBOOK.md](monitoring/RUNBOOK.md) saying what to check.
Dashboards, rules and configs live in `monitoring/` and are checked in
CI. Metrics are kept 15 days and logs 14 days.

The GPU profile needs an NVIDIA GPU and the NVIDIA Container Toolkit (on
Windows, Docker Desktop with WSL 2).

### LLMOps (Langfuse)

A self-hosted [Langfuse](https://langfuse.com) traces every chat turn:
the supervisor's routing, each agent, every tool and model call, with
tokens and timings. It runs with the stack when asked for:

```sh
LANGFUSE_ENABLED=true docker compose --profile llmops up -d --wait
```

Open http://localhost:3100 and sign in with `LANGFUSE_ADMIN_EMAIL` and
`LANGFUSE_ADMIN_PASSWORD` (defaults in `.env.example`). It needs about
4 GB of memory for its own PostgreSQL, ClickHouse, Redis and object
storage.

- **Traces stay here.** They hold questions, ERP figures and answers, so
  they go only to this Langfuse. Email addresses and phone numbers are
  replaced with `[contact]` before they leave the API.
- **Versions.** Every answer records the prompt set (a hash of every
  prompt's text) and each role's model with its Ollama digest. They are
  stored with the answer (`app_answer_details.versions`), and kept on its
  trace and in Grafana (**Running versions**). To pin the models, put the
  output of `python -m app.cli.llmops versions` ("pin") in
  `OLLAMA_MODEL_DIGESTS`. The readiness check then fails if a model is
  re-pulled and changes.
- **Feedback.** A thumbs up or down scores the answer's trace
  (`user_feedback`), and Grafana charts the share of thumbs down and of
  answers with figures the data does not back. Both have alerts.
  `python -m app.cli.llmops export-feedback` turns thumbs-down answers
  into eval-case drafts in `backend/evaluation/candidates/`. That folder
  is git-ignored, because the drafts are real questions. `--push` also
  adds them to the Langfuse dataset `nexora-feedback`.
- **Retrieval.** Each document search is a `retriever` step in the
  trace, with the reranking under it: which documents and pages, and
  their scores (never the text).
- **Quality metrics.** Prometheus counts the grounding check's results
  (also a `grounded` score on each trace), guardrails that acted
  (flagged prompt injection, personal data masked, contacts confirmed,
  data the user may not read), clarifying questions and agent tool loops
  stopped by the safety limits. _Models (LLMOps)_ in Grafana charts them,
  with alerts when they drift.
- **Document index.** Every chunk records the embedding model that wrote
  it, so a model change re-embeds every document. Every reindex
  (`documents sync`, the setup job) is recorded with its outcome and is
  followed by the retrieval eval over the indexed documents; Grafana
  shows the latest run and alerts when it failed or retrieval dropped.
- **Review.** The admin **Feedback** screen shows which prompt set and
  models wrote a rated answer and links its Langfuse trace
  (`LANGFUSE_UI_URL`).
- **Release gate.** The evals must pass before a release. See
  [Test](#test).

Change every `LANGFUSE_*` secret in `.env` before anyone else can reach
the stack. In production, the API refuses to start with the local
Langfuse keys.

### Model capacity

All users share the GPU. At most `MODEL_MAX_CONCURRENT_TURNS` chat
turns and document questions use the models at once; the rest wait, in
order, up to `MODEL_QUEUE_MAX` of them for at most
`MODEL_QUEUE_MAX_WAIT_SECONDS`. Past that, the API answers 503 with
`Retry-After`, and the app shows "NEXORA is busy" with a countdown,
keeping the question. Each user also has their own limits
(`CHAT_MAX_CONCURRENT_PER_USER`, `CHAT_RATE_LIMIT_PER_MINUTE`, 429).

How many to allow depends on the GPU and the models. Measure it with the
k6 load test in [loadtest/README.md](loadtest/README.md), which also
covers `OLLAMA_NUM_PARALLEL` and `OLLAMA_KEEP_ALIVE` on the Ollama host.

## Company documents

Real company documents never go into git. Keep them in secure storage,
in a folder laid out like this, where the folder name decides who may
read a document:

```text
<folder>/nexora_internal/<area>/<file>.pdf
<folder>/manifest.json
```

`<area>` is one of `company`, `employee_handbook`, `hr` or `it` (anyone
with document access), or `sales`, `finance`, `inventory` or
`procurement` (people with that area's data permission). A document in
any other folder is restricted to administrators.

`manifest.json` lists each PDF with its SHA-256 fingerprint. Make it on
the trusted side whenever the documents change, from the `backend`
folder:

```sh
python -m app.cli.documents manifest <folder>
```

A sync copies only the files that match their fingerprint into the
document library, removes the ones the manifest no longer lists, and
re-indexes only what changed. If any file fails its check, nothing is
copied.

**Docker stack:** set `NEXORA_DOCUMENTS_DIR=<folder>` in `.env` and run
`docker compose up -d --wait`. The setup job syncs on every start.

**Local development:**

```sh
python -m app.cli.documents sync --from <folder>   # or --samples
python -m app.cli.documents status                 # library vs index
python -m app.cli.documents verify <folder>        # check only
```

The local library is `knowledge_base/raw/` (or `DOCUMENTS_LIBRARY_DIR`).
A sync never deletes PDFs it didn't copy there itself; add `--replace`
to make the source the library's only content.
Documents uploaded in the app are kept apart, in `knowledge_base/uploads/`:
a sync never touches them, and re-indexing keeps them in the index.

**Restoring on a new machine:** copy the folder from secure storage,
then run the sync. The manifest proves it arrived intact, and the index
is rebuilt from it.

The samples come from `data_generation/build_sample_documents.py`;
rerun it after editing their text, and commit the PDFs with the new
manifest.

## How it fits together

| Part               | What it is                                                                                                                     |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------ |
| `frontend/`        | The web app: React 19, TypeScript, Vite, TanStack Router and Query. Served by nginx, which also forwards `/api` to the API.    |
| `backend/`         | The API: FastAPI, with the agents on LangGraph and their database tools on an MCP server.                                      |
| `data_generation/` | The ERP schema and a seeded generator for the sample data.                                                                     |
| `knowledge_base/`  | `samples/`: fictional documents, in git. `raw/`: the library, filled by `app.cli.documents`. `uploads/`: added in the app.     |
| `compose.yaml`     | The stack: PostgreSQL with pgvector, Redis, Mailpit (local email), a one-time `setup` job, the API and the web app.            |
| `monitoring/`      | Prometheus, Grafana, Alertmanager, Loki and Alloy (profile `monitoring`): configs, alert rules and tests, dashboards, runbook. |

The browser talks only to nginx, so the API and the web app share one
address and the sign-in cookie needs no cross-site settings. The API
streams answers as server-sent events; nginx passes them through
without buffering.

## Develop

Day to day, run the two parts outside Docker, against a local
PostgreSQL with the pgvector extension.

**Backend** (Python 3.14, see `backend/.python-version`), from `backend/`:

```sh
python -m venv ../env
..\env\Scripts\Activate.ps1                         # macOS/Linux: source ../env/bin/activate
pip install -r requirements-dev.txt                 # the app, tests and code checks
cp .env.example .env                               # then set DATABASE_URL
alembic upgrade head
uvicorn app.main:app --reload                      # http://localhost:8000/docs
```

For email (password reset, invitations), start only Mailpit from the
stack: `docker compose up -d mailpit`. `backend/.env.example` already
points `SMTP_HOST` at it; read the mail at http://localhost:8025.

**Frontend** (Node 26, see `frontend/.nvmrc`), from `frontend/`:

```sh
npm ci
npm run dev        # http://localhost:5173, with /api sent to :8000
```

After an API change, `npm run api:sync` regenerates the frontend's API
types, with the database running. It uses the virtual environment at
`env/` (or `backend/.venv/`) when there is one; set `NEXORA_PYTHON` to
use another Python. CI fails if the types fall behind.

## Test

**Backend**, from `backend/`:

```sh
pytest                    # all tests; those marked db need the seeded database
pytest -m "not slow"      # without the tests that load the search models
```

**Code standards.** The backend is linted and formatted with ruff and
type-checked with mypy (settings in `backend/pyproject.toml`); CI fails
on any finding. From `backend/`, with `requirements-dev.txt` installed:

```sh
ruff check --fix .        # lint
ruff format .             # format
mypy                      # type check
```

Git hooks run the same checks for you: `pre-commit install` once, from
the repository root. Ruff and file hygiene run on each commit, mypy on
each push (with the backend's virtual environment active).

**Frontend**, from `frontend/`:

```sh
npm test                  # unit and screen tests (Vitest, with axe checks)
npm run lint && npm run typecheck && npm run format:check
npm run build
npm run size              # the performance budget, after a build
npm run e2e               # smoke tests in a real browser, after a build
```

The smoke tests (Playwright) run the production build against a fake
API, so they need no backend. They check that every screen opens and
passes WCAG 2.2 AA checks in both themes, that answers stream, and that
phones and the keyboard work. Before the first run,
`npx playwright install chromium` downloads the browser.

**LLM evals and the release gate.** The evals run the real models, so
they need Ollama, the seeded database and the indexed documents. From
`backend/`:

```sh
python -m app.cli.llmops evals            # routing, retrieval, document answers; ~30 min
python -m app.cli.llmops evals --push     # and record the run in Langfuse
```

It runs the routing (36 questions), retrieval (17) and document-answer
(88) evals, writes each report to `backend/evaluation/reports/`
(git-ignored: the reports quote the documents), then checks them against
[backend/evaluation/release_gate.json](backend/evaluation/release_gate.json).
The gate fails when a metric misses its threshold, when any search
returns a document the role may not read, or when a report measured
other prompts or models than the code about to ship. `--push` records
every metric as a score on one Langfuse trace, so runs can be compared
across prompt and model versions. On GitHub, the **LLM evals** workflow
runs the same command by hand on a self-hosted runner labelled `gpu`.
Only the metrics leave that machine, never the answers.

The performance budget limits what the first page downloads: 180 KB
of JavaScript and 14 KB of CSS, gzipped, and 55 KB for any screen
loaded later. Frontend CI runs all of these on every pull request;
backend CI runs the tests not marked slow, against a fresh database.
