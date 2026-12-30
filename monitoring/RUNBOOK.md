# NEXORA alert runbook

Each alert in `prometheus/rules/nexora.yml` points to a section here.
Every section says what the alert means and what to check first.

- **Critical** alerts mean users are affected now. They are emailed at once
  and repeated every hour.
- **Warning** alerts mean someone should look today. They are grouped and
  repeated every 12 hours.

Locally the emails arrive in Mailpit (http://localhost:8025). In
production they go to `ALERT_EMAIL_TO`, and Grafana and Langfuse are at
`https://grafana.<domain>` and `https://langfuse.<domain>` (from an admin
network). Deploying, rolling back and rotating secrets:
[deploy/README.md](../deploy/README.md).

Useful everywhere:

- **Dashboards** at http://localhost:3000, in the NEXORA folder:
  - _Service overview_: traffic, errors, chat turns.
  - _Models (LLMOps)_: model latency, tokens, fallback.
  - _Infrastructure_: containers, GPU, database, backups, logs.
- **Logs** in Grafana → Explore → Loki:
  - `{service="api", level="ERROR"}` shows the API's errors.
  - `{service="api"} |= "<request id>"` shows every line of one request.
  - The request ID is in the `X-Request-ID` response header, in each JSON
    log line, and in the audit log.
- **Container state:** `docker compose ps` and `docker compose logs --tail 100 <service>`.
- **Readiness:** sign in as an administrator and open **System health**,
  which shows each dependency's status and latency.
- **Traces** (with `--profile llmops`) in Langfuse at http://localhost:3100:
  every chat turn step by step, filterable by user, conversation and the
  prompt and model versions in its metadata. An answer's trace ID is
  `app_answer_details.trace_id`.

## NexoraServiceDown

Prometheus can't reach `api`, `postgres` (its exporter), `redis` (its
exporter) or `nginx` (its exporter) for 2 minutes.

1. Run `docker compose ps`. Is the container running, restarting, or
   unhealthy?
2. Run `docker compose logs --tail 200 <service>`. For the API, a failed
   startup check names its reason. Examples: a production setting, the
   JWT secret, or migrations not run.
3. If the exporter is down but the service is fine, the monitoring is
   wrong, not the app. Restart the exporter.

## NexoraPostgresDown

The exporter can't connect to PostgreSQL. Sign-ins, chat and every ERP
question fail.

1. Run `docker compose logs --tail 200 db`. Look for a full disk,
   corruption, or an out-of-memory kill.
2. Check disk space on the Docker host. The database volume is
   `nexora_db`.
3. After it's back, the API reconnects by itself, because the pool checks
   each connection before use.

## NexoraRedisDown

Rate limits and sign-in throttling are shared through Redis. With
`REDIS_URL` set, the API refuses to start without it, and running
requests see errors.

1. Run `docker compose logs --tail 100 redis` and `docker compose restart redis`.

## NexoraMonitoringTargetDown

A part of the monitoring stack isn't being scraped: Prometheus,
Alertmanager, Grafana, Loki, Alloy, or cAdvisor. The app is unaffected,
but dashboards or alerts may be incomplete. Restart the component and
check its logs.

## NexoraHighErrorRate

More than 5% of API requests answered 5xx for 5 minutes.

1. _Service overview_ → **Errors by route** shows which route is failing.
2. Logs: `{service="api", level="ERROR"}`. The exception and its request
   ID are there.
3. Check whether a dependency is down: database, Ollama, or MCP (**System
   health**).
4. If it started with a deploy, roll back (see the deployment runbook, P8).

## NexoraSlowApi

A route's 95th percentile has been over 2 seconds for 10 minutes. Chat,
document answers and uploads aren't counted here: they wait for a model
or for indexing, and have their own alerts.

1. Look at **Database connections in use**. A full pool makes every
   route slow.
2. Check _Infrastructure_ → container CPU and memory for `api` and `db`.
3. For the data browser and insights routes, look for slow SQL. Each
   statement is cut off at `DB_STATEMENT_TIMEOUT_MS`, and the cut-off
   statements appear in the API's error log.

## NexoraDbPoolNearlyFull

The API has used over 80% of `DB_POOL_SIZE + DB_MAX_OVERFLOW` for 5
minutes. When the pool is full, requests wait `DB_POOL_TIMEOUT_SECONDS`
and then fail.

1. Is traffic higher than usual (**Requests / s**)? If so, raise the
   pool, but keep it under PostgreSQL's `max_connections`.
2. If traffic is normal, something is holding connections. Look for slow
   SQL and stuck requests (**Requests in progress**).

## NexoraPostgresConnectionsHigh

PostgreSQL is above 80% of `max_connections`. New connections will soon
be refused. Check which application holds them: in `pg_stat_activity`,
the API's connections are named `nexora-api` and the checkpointer's
`nexora-checkpointer`.

## NexoraChatTurnsFailing

More than 20% of chat turns errored or timed out in 15 minutes.

1. _Models (LLMOps)_ → **Errors by provider**. If the local model is
   failing, see [NexoraModelErrors](#nexoramodelerrors).
2. **Agent runs** shows which agent fails. Its errors are in the API log,
   tagged with the request ID.
3. Timeouts: compare **Chat answer time** with
   `CHAT_REQUEST_TIMEOUT_SECONDS`, and check whether the GPU is
   overloaded.

## NexoraSlowChatTurns

The 95th percentile of chat answers has been over 2 minutes for 15
minutes.

1. Check **Time to first token** and **Call time by role** for which
   model step is slow.
2. Check GPU memory. A model that no longer fits on the GPU runs on the
   CPU and is many times slower.
3. Check concurrency. Several users at once queue on one GPU. Admission
   limits come in P6.

## NexoraModelBusy

For 10 minutes, more than 5% of questions (at least 5) were answered
"NEXORA is busy" (503): every model slot was taken and the queue was
full, or a question waited longer than `MODEL_QUEUE_MAX_WAIT_SECONDS`.

1. _Models (LLMOps)_ → **Capacity** shows running turns against the
   limit, the queue, and who was turned away.
2. A short spike (a meeting, a report deadline) needs nothing: users
   see a countdown and ask again.
3. Sustained: the GPU is too small for the load. Check
   `loadtest/README.md` for the measured capacity. Options:
   - raise `MODEL_MAX_CONCURRENT_TURNS` only if the load test showed
     the GPU has room (and `OLLAMA_NUM_PARALLEL` on the Ollama host
     allows as many). On a small GPU, flash attention and the q8_0
     context cache are what make room (`loadtest/README.md`), or
   - add GPU capacity, or a smaller model for the busiest roles.
4. Make sure the cloud fallback is not hiding a local model failure:
   _Models (LLMOps)_ → **Cloud calls (24h)**.

## NexoraModelQueueSlow

For 15 minutes, the 95th percentile wait for a model slot was over 15
seconds, before the model even starts on a question.

1. _Models (LLMOps)_ → **Capacity**: is the queue always full, or are a
   few turns taking very long (**Chat turns** p95 on _Overview_)?
2. Long turns: a model may be swapping (GPU memory, _Infrastructure_ →
   **GPU memory**) or a tool keeps failing (**Tool loops stopped**).
3. Steady load: see NexoraModelBusy, step 3.

## NexoraModelErrors

More than 10% of calls to Groq or Ollama fail. The alert says which.

**Groq**

1. **System health** says whether the key is refused or a model is gone.
2. Over a limit (`429` in the API log)? The Groq console shows the limits
   and today's use. Limits are per model: move a role to another one with
   the `GROQ_*_MODEL` settings, or raise the plan.
3. Otherwise check Groq's status page.

**Ollama**

1. Is Ollama running on the host? Run `ollama ps`. Can the containers
   reach `OLLAMA_BASE_URL`?
2. Are the models pulled? Run `ollama list` and compare it with the
   `*_MODEL` settings. **System health** names any missing model.
3. Is GPU memory full? Check _Infrastructure_ → **GPU memory**.

## NexoraCloudFallbackInUse

Model calls went to Gemini. Every such call sends a question and the ERP
data behind it to Google. It means the local model failed (see above),
and it may also be a policy problem.

1. Fix the local model.
2. If no data should leave the building, remove `GEMINI_API_KEY` and
   restart the API.

## NexoraSlowFirstToken

Users wait over 20 seconds (p95) before an answer starts to appear.
Usually the GPU is busy or the model is being loaded. Check
`OLLAMA_KEEP_ALIVE` on the Ollama host, and whether several models
compete for GPU memory.

## NexoraSlowDocumentSearch

Document search (hybrid search plus rerank) has been over 5 seconds
(p95) for 10 minutes.

1. A local reranker runs on the API's CPU: check the API container's
   CPU. With Cohere, look for "Documents were not ranked" or "Searching
   by keywords only" in the API log.
2. A very large document library makes the vector search slower. Check
   **Database size** and run `ANALYZE` on the chunk table.

## NexoraAnswersRatedDown

More than 30% of today's answer ratings (at least 10) are thumbs down.

1. Did the prompts or models change? _Models (LLMOps)_ → **Running
   versions** shows the current prompt set and model digests. Compare
   with the last release gate run.
2. In Langfuse, filter traces by the `user_feedback` score (0 = thumbs
   down) and read a few: wrong agent, wrong tool arguments, or a wrong
   reading of correct data.
3. Turn them into eval cases:
   `python -m app.cli.llmops export-feedback --since <date>`, write the
   expected answers, add them to the datasets and re-run the evals.
4. If a change caused it, roll back the prompt or model and re-run the
   release gate.

## NexoraUngroundedAnswers

For 30 minutes, more than 20% of the answers the grounding check read
have figures or citations that the data or documents do not back.

1. Open a few flagged answers' traces in Langfuse and compare the figure
   with the tool results in the trace.
2. A model change makes this likely: check **Running versions** and
   whether an Ollama model was re-pulled (the readiness check fails if a
   model pinned in `OLLAMA_MODEL_DIGESTS` changed).
3. Very long tool results that Ollama truncates also cause it: check
   `AGENT_NUM_CTX` against the prompt sizes in the trace.

## NexoraManyClarifications

For 30 minutes, more than 30% of chat turns (at least 20 an hour) were a
clarifying question instead of an answer.

1. In Langfuse, filter traces by the `clarification` tag and read the
   questions. Are they really unclear?
2. If not, the Supervisor's routing changed: check **Running versions**
   for a new prompt set or model, and run the routing eval
   (`python -m app.cli.llmops evals`).
3. Roll back the prompt or model if a change caused it.

## NexoraToolLoopsStopped

An agent's tool loop was cut off 5 or more times in an hour: it called
too many tools, or kept calling one that failed.

1. _Models (LLMOps)_ → **Tool loops stopped by agent** shows which
   agent; _Overview_ → **Tool calls** shows which tool is failing.
2. A failing tool: open the turn's trace in Langfuse and read the tool's
   error. Fix the tool or the data it reads.
3. No failures, just many calls: the model is misusing the tools. Check
   for a model or prompt change in **Running versions**.

## NexoraDocumentIndexFailed

The latest reindex could not index at least one document.

1. The indexer's output (the setup job's log in Loki, or the terminal
   that ran `python -m app.cli.documents sync`) names each failed file
   and why.
2. Usually a PDF without extractable text (scanned) or a damaged file:
   replace it and run the sync again. The other documents are indexed
   and searchable meanwhile.

## NexoraStaleEmbeddings

Some document chunks were embedded by a different model from the one
search uses, so search can't match them.

1. _Models (LLMOps)_ → **Chunks by embedding model** shows how many.
2. Run `python -m app.cli.documents sync`: the indexer re-embeds every
   document whose chunks have another model. `unknown` means chunks
   indexed before the model was recorded; they are re-embedded too.

## NexoraRetrievalDropped

The retrieval eval run right after the latest reindex found the expected
document in the top 5 for fewer than 80% of its questions.

1. _Models (LLMOps)_ → **Latest reindex: documents** shows what changed:
   removed or replaced documents are the usual cause.
2. Run the full retrieval eval to see which questions now miss:
   `python -m app.rag.evaluation.retrieval_evaluator`.
3. If the chunker or embedding model changed, roll it back or update
   the eval's expected sources.

## NexoraFailedLoginSpike

More than 30 failed sign-ins in 10 minutes. Someone may be guessing
passwords.

1. Open the **Audit log** in the app, filtered to `login`, `failure`, to
   see which accounts and which IP addresses.
2. Throttling per account and per IP is already on (`AUTH_MAX_FAILED_*`).
   If it's one source, block it at the firewall or proxy.
3. If one account is targeted, tell its owner and consider resetting its
   password.

## NexoraPromptInjectionSpike

5 or more questions in an hour matched the prompt-injection signals.
They are answered (with the user's own permissions only), and each is
in the audit log.

1. Open the **Audit log**, filtered to `prompt_injection_suspected`, to
   see who asked what.
2. One user testing the assistant is likely harmless; many users or an
   automated pattern is not. Disable the account if needed.

## NexoraAccessDeniedSpike

More than 50 requests were denied in 15 minutes: someone keeps asking
for data outside their role or branch. The audit log, filtered to
`denied`, shows who and what. It may be a misconfigured role, after an
access change, or deliberate probing.

## NexoraContainerMemoryHigh

A container has used over 90% of its memory limit for 10 minutes. Once
it reaches the limit it is killed and restarted. This only fires once
containers have limits, which the production compose file sets (P8).
Raise the limit or find what grew, using _Infrastructure_ → **Memory by
service**.

## NexoraGpuHot

The GPU has been above 85 °C for 10 minutes. Check cooling and airflow.
Sustained heat throttles the GPU and slows every answer.

## NexoraGpuMemoryFull

GPU memory has been over 95% full for 10 minutes. Models that don't fit
spill to the CPU. Run `ollama ps` to see what is loaded. Use smaller or
fewer models, or set `OLLAMA_MAX_LOADED_MODELS`.

## NexoraBackupFailed

The maintenance service's last backup failed. The previous backups are
still there; nothing new has been saved since.

1. Why: `docker compose exec maintenance python -m app.cli.maintenance status`,
   and `docker compose logs --tail 50 maintenance`.
2. Common causes: the disk is full (`df -h` on the backup folder), the
   database is down (NexoraPostgresDown), or the backup folder is not
   writable by uid 10001.
3. Fix it, then take one now: `docker compose exec maintenance python -m app.cli.maintenance backup`.

## NexoraBackupStale

No backup has succeeded for over 26 hours: either they fail
(NexoraBackupFailed) or the maintenance service is not running
(`docker compose ps maintenance`; NexoraMonitoringTargetDown names it).
Start it, or take a backup by hand as above.

## NexoraRestoreDrillFailed

The weekly test restore of the newest backup failed. **Treat the backups
as unusable until a drill passes.**

1. The reason: `python -m app.cli.maintenance status` and the service log.
   - "does not match its checksum": the file was damaged after it was
     written (disk, copy). Take a new backup and check the disk.
   - "N rows instead of M": the dump is incomplete. Take a new backup and
     drill it: `... backup` then `... restore-drill`.
   - "pg_restore failed": the message names the object. A PostgreSQL
     version mismatch between the image's pg_restore and the server is
     the usual cause after an upgrade.
2. The drill needs the database user to create and drop the
   `nexora_restore_drill` database (CREATEDB).

## NexoraRestoreDrillStale

No drill has passed for over 8 days. Run one:
`docker compose exec maintenance python -m app.cli.maintenance restore-drill`.

## NexoraCleanupFailed

The retention cleanup failed for at least one kind of record (the log
names it); the others were still cleaned. Old records are kept until it
passes: nothing is lost. Usual causes are the database being down or, for
`langfuse_traces`, Langfuse being unreachable. Try again with
`python -m app.cli.maintenance cleanup`.

## Backups

What is backed up, every `BACKUP_INTERVAL_HOURS` (24): the whole database
(ERP data, users, audit log, conversations, document index) and the
uploaded documents. Not backed up here: the company document library
(it comes from `NEXORA_DOCUMENTS_DIR`, which you keep), downloaded
models (downloaded again), metrics, logs and Langfuse traces
(observability, not records).

**Copy backups off this machine.** A backup on the same disk as the
database does not survive losing the disk. Point `NEXORA_BACKUP_DIR` at
a folder that is synced elsewhere (a NAS, an encrypted cloud drive), or
copy the files every day: on AWS, `deploy/backup-to-s3.sh` does
([how to set it up](../deploy/README.md#copy-backups-to-s3)). Each backup is three files with the same name:
`.dump`, `.tar.gz` and `.json`. They hold personal data: keep the copy
encrypted and access-controlled like the database itself.

## Restore from a backup

1. Pick the backup: `docker compose exec maintenance python -m app.cli.maintenance status`
   names the newest; `ls` the backup folder for the others. Drill it first
   if it is not the newest: `... restore-drill --backup nexora-YYYYMMDDTHHMMSSZ`.
2. Stop everything that writes: `docker compose stop api web`.
3. Restore (replaces the database and the uploaded documents):
   `docker compose exec maintenance python -m app.cli.maintenance restore --backup nexora-YYYYMMDDTHHMMSSZ --yes`
4. Bring the schema up to the running code and start again:
   `docker compose run --rm setup` (applies migrations), then
   `docker compose up -d`.
5. Check: sign in, open a conversation, and **System health**.

On a new machine: start the stack once (empty database), copy the
backup files into the backup folder, then follow the steps above.

