# Changelog

Every release of NEXORA. Backend and frontend share one version, in
[VERSION](VERSION); a release is the tag `v<version>`, made as described in
[RELEASING.md](RELEASING.md). Each version also has a page saying why it
exists and what it can do: [docs/releases](docs/releases/README.md).

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and versions follow [Semantic Versioning](https://semver.org/). Each
release says whether it has database migrations, which decide how it is
rolled back ([deploy/README.md](deploy/README.md#roll-back)).

## [Unreleased]

## [1.1.0] - 2026-12-31

NEXORA runs without a graphics card, and records staff changes and sales.
Why, and what it can do now: [docs/releases/1.1.0.md](https://github.com/Hafeef-xyan/NEXORA_enterprise_AI/blob/main/docs/releases/1.1.0.md).

**Migrations:** 0014 to 0017, applied by the setup job. Production now
needs the `GROQ_API_KEY` and `COHERE_API_KEY` secrets, unless it is set to
local models.

### Added

- **A full version record with every answer** (database migration 0017):
  NEXORA's version, the prompts, the models chosen and the ones that really
  replied, the document search models and the settings. The Feedback screen
  shows the version and the models.
- **A record of what each version is made of**, `docs/releases/X.Y.Z.json`,
  written from the code by `scripts/release_record.py` and checked before a
  release.
- **Backups off the server**: `deploy/backup-to-s3.sh` copies them to a
  private S3 bucket every day.
- **Cancelling and refunding a sale** (database migration 0016). The sales
  team cancels a sale on the day it was recorded; Finance refunds returned
  goods, all or some, and never a sale they recorded themselves
  (`sales:refund`). Stock, invoice, payment and journal entries follow, and
  revenue is reported less refunds.
- **Sales screen** for the sales team: recording a sale also takes the stock,
  makes the invoice and payment, and posts the journal entries, all or
  nothing. `SALE_MAX_DISCOUNT_PERCENT` limits discounts. The AI still can't
  change anything.
- **Employees screen** for HR: search, add and edit people, record who is
  leaving, and bring someone back.
- **Employee records** (`/api/v1/employees`, database migration 0014): HR adds
  and edits employees in their branches and records who left. Access ends after
  the last working day, or at once, and only an administrator turns it back on
  after a return. HR alone may do this (`employees:manage`); administrators
  still decide who gets access. Headcount leaves out people who left; past
  payroll, attendance and hiring keep them. Emails and usernames are now unique.
  `BUSINESS_TIMEZONE` says when a day is over.
- **Role and email on the Users screen**: an administrator picks a new hire's
  role, with the usual one for their department suggested, then invites them.
  Changing an email cancels links already sent and tells the old address.
- **Dottie**, NEXORA's character: she acts out what the assistant is
  doing, beside the question box and on empty and error screens. Shown in
  full, quiet (a still face) or off, on the Account page. She says a few
  words from a fixed script, and nothing beside HR answers, contact
  details, errors or refusals. A dot flies from her to each agent as it
  starts, and back when it delivers.
- **Groq and Cohere**: every model can run at an external API instead of
  on this machine, chosen by `LLM_PROVIDER`, `EMBEDDING_PROVIDER`,
  `RERANKER_PROVIDER` and `SPEECH_PROVIDER`. Production uses them by
  default and needs the `GROQ_API_KEY` and `COHERE_API_KEY` secrets. The
  first start re-indexes every document. When Cohere can't answer,
  search falls back to keywords or to unranked results.
- **Google Cloud Run**: NEXORA runs there with Cloud SQL, Cloud Storage and
  Secret Manager (`deploy/cloudrun/`). The web container's API address is a
  setting (`API_UPSTREAM`), and `PREPARE_DATABASE=true` sets up an empty
  managed database.
- **Small talk**: greetings, thanks and "what can you do?" get an instant
  reply from fixed text, with no model, agent or business data. The list
  of what to ask shows only what the person's role allows.
- **Read aloud**: a button that reads an answer, off until the person
  turns it on (Account page). It uses only voices on the person's device,
  so answers are never sent away to be read, and asks first for answers
  about people.
- **Hold to talk**: hold the microphone button (or tap it, and tap again)
  and say a question. The words go to the question box to check, never
  sent by themselves, and the recording is not kept. The server turns
  speech into text (`SPEECH_PROVIDER`), locally for now with a model
  fetched once by `python -m app.cli.speech download`; without it the
  button is not shown.
- **Daily briefing**: the month so far for each area the person's role
  covers, in their branches, compared with the month before, in a few
  sentences to read or hear. Fixed sentences around the figures the
  agents use, with no model involved and no pay figures.
- **Welcome tour**: a short, skippable introduction on first sign-in that
  shows only what the person's role can use. Replay it on the Account page.
- **Alerts**: low stock, late production, orders kept waiting, invoices
  newly overdue and bills due soon, for the areas and branches a person
  may see. Checked by fixed rules every half hour while the app is open.
  Each person picks what to watch and can put an alert off.
- Answers refused for the person's role are marked `denied` in the chat
  API (`strategy`), so the screen can tell them apart.

### Fixed

- The backup model now takes over when Ollama is running but can't serve
  a model (missing, out of memory or a broken install). Before, every
  question failed.
- When no model is available, the reply says so instead of asking the
  person to rephrase.

## [1.0.0] - 2026-12-23

The first production release. More: [docs/releases/1.0.0.md](docs/releases/1.0.0.md).

**Migrations:** 0001 to 0013, all applied by the setup job on first start.

### Added

- **Assistant:** questions in plain language about the ERP data. A
  supervisor agent plans the work and hands it to specialist agents for
  sales, finance, operations, inventory and company documents. They read
  the database through MCP tools. Every answer shows the agents and
  documents it used, and streams as it is written.
- **Company documents:** search with reranking, uploads, and a manifest
  of fingerprints that decides what gets indexed.
- **Access:** email and password sign-in, invitations, password reset,
  and roles with branch-level access to data and documents.
- **Administration:** usage, the audit log, answer ratings with a review
  queue, system health and a read-only data browser.
- **Monitoring:** Prometheus, Grafana, Alertmanager and Loki. Dashboards
  cover the service, the models and the infrastructure, and every alert
  has a runbook section.
- **LLMOps:** self-hosted Langfuse traces. Every answer records the
  prompt and model versions that produced it. The routing, retrieval and
  document-answer evals act as a release gate, and quality is measured
  live from ratings and grounding checks.
- **Capacity:** one limit across all users on concurrent model use, with
  a queue and a "busy, try again" reply. k6 load tests, run against a
  fake model and the real one.
- **Data lifecycle:** retention rules with a daily cleanup, daily backups
  of the database and uploaded documents, and a weekly test restore.
  Alerts fire when any of these fails or goes stale.
- **Production deployment:** `compose.prod.yaml` with HTTPS (Caddy) and
  Docker secrets. Grafana and Langfuse are for admin networks only. A
  runbook covers deploying, rolling back, migrations and rotating secrets.
- **Supply chain:** Dependabot, CodeQL, gitleaks, pip-audit, npm audit
  and Trivy in CI, plus an SBOM for every release.

### Security

- In production the API refuses to start with any setting that is only
  safe for development, and it hides its API documentation.
- Strict security headers. The refresh token goes only in an httpOnly,
  Secure cookie.
- NEXORA's own images run as unprivileged users, with no known fixable
  HIGH or CRITICAL vulnerability. Every image in the stack is pinned by
  version and digest.

[Unreleased]: https://github.com/Hafeef-xyan/NEXORA_enterprise_AI/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/Hafeef-xyan/NEXORA_enterprise_AI/releases/tag/v1.1.0
