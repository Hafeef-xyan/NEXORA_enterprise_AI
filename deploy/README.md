# Running NEXORA in production

`compose.prod.yaml` runs the same stack as `compose.yaml`, with:

- **HTTPS** in front (Caddy). Certificates come from Let's Encrypt and
  renew themselves. Caddy is the only service reachable from outside:
  ports 80 and 443.
- **Grafana and Langfuse** behind the same proxy, at
  `grafana.<domain>` and `langfuse.<domain>`. Only addresses in
  `ADMIN_NETWORKS` reach them; everyone else gets 403. Both also need
  their own sign-in.
- **Secrets** as Docker secrets: one file each in `deploy/secrets/`,
  mounted at `/run/secrets` and never in an env file, the compose files
  or `docker inspect`.
- **A real mail server** for password resets, invitations and alerts.
  Mailpit doesn't run.
- **`ENVIRONMENT=production`**: the API refuses to start with a
  development-only setting (a well-known password, plain-HTTP links,
  local mail), naming every one.

For Google Cloud Run instead of a server, see
[cloudrun/README.md](cloudrun/README.md).

Alert handling is in [monitoring/RUNBOOK.md](../monitoring/RUNBOOK.md):
one section per alert.

## What the server needs

- Linux with Docker Engine and the Compose plugin (v2.24 or newer).
- Ports 80 and 443 open to the internet, for Let's Encrypt and users.
- DNS: `<domain>`, `grafana.<domain>` and `langfuse.<domain>` pointing
  at the server.
- A Groq API key (chat models and hold-to-talk) and a Cohere API key
  (document search). No GPU or Ollama. Questions, ERP data, document text
  and recordings are sent to them: check their terms, and that the plan's
  limits fit your users, before putting real company data in.
- A mail server that accepts STARTTLS on 587, with an account for NEXORA.
- Memory: the stack used 3.6 GB idle without the model (Langfuse's
  ClickHouse is the largest part). Allow 8 GB for load and the models the
  API loads for document search.

## First deploy

All commands run from the repository root on the server.

1. **Settings.** Copy `deploy/.env.example` to `.env` and fill it in.
   Its first two lines make every `docker compose` command use the
   production files and profiles. Keep `.env` readable only by you:
   `chmod 600 .env`.
2. **Secrets.** `python3 deploy/make_secrets.py` writes a random value
   for each one, into a folder open only to you. Put the mail account's
   password in `deploy/secrets/SMTP_PASSWORD`, and the API keys in
   `deploy/secrets/GROQ_API_KEY` and `deploy/secrets/COHERE_API_KEY`. Copy the folder somewhere
   safe too, such as a password manager: without it, Langfuse's
   encrypted data and the database can't be opened.
3. **Documents.** Put the company documents and their `manifest.json` in
   `NEXORA_DOCUMENTS_DIR` (README, "Company documents").
4. **Start.**

   ```sh
   docker compose build
   docker compose up -d --wait
   ```

   On the first start the setup job loads the ERP data, applies the
   migrations and indexes the documents. That
   takes a few minutes. Caddy gets the certificates once DNS resolves.
5. **The first administrator.** Production makes no shared accounts.
   Pick the administrator's ERP user and give it a password:

   ```sh
   docker compose exec db psql -U nexora -d nexora -c "select username, email from users where role = 'admin'"
   docker compose exec api python -m app.cli.manage_users set-password <username>
   ```

   They sign in at `https://<domain>` and invite everyone else from
   **Users**.
6. **GPU metrics** (on the GPU machine): add `gpu` to `COMPOSE_PROFILES`.
7. **Check:**
   - `https://<domain>`: sign in, ask a question.
   - **System health** shows every dependency ready.
   - `https://grafana.<domain>` from an admin network: user `admin`, the
     password in `deploy/secrets/GRAFANA_ADMIN_PASSWORD`. No alerts firing.
   - `https://langfuse.<domain>`: `LANGFUSE_ADMIN_EMAIL`, the password in
     `deploy/secrets/LANGFUSE_ADMIN_PASSWORD`. The question's trace is there.
   - `docker compose exec maintenance python -m app.cli.maintenance status`
     shows a backup.

Prometheus and Alertmanager listen only on the server's own
127.0.0.1:9090 and :9093. Reach them through an SSH tunnel:
`ssh -L 9090:127.0.0.1:9090 <server>`.

## Copy backups to S3

Backups are made every day, but on the server's own disk. On AWS, copy
them to a private S3 bucket. No access key is stored: the server gets a
role that can add files to this one bucket and can't read or delete them.

1. **S3 → Create bucket**, in the server's region. Keep "Block all public
   access" on. Then in **Management → Lifecycle rules**, expire objects
   after 30 days.
2. **IAM → Policies → Create policy → JSON** (put your bucket's name in):

   ```json
   {
     "Version": "2012-10-17",
     "Statement": [
       {
         "Effect": "Allow",
         "Action": "s3:ListBucket",
         "Resource": "arn:aws:s3:::BUCKET"
       },
       {
         "Effect": "Allow",
         "Action": "s3:PutObject",
         "Resource": "arn:aws:s3:::BUCKET/backups/*"
       }
     ]
   }
   ```

3. **IAM → Roles → Create role**: AWS service, EC2, with that policy. Then
   **EC2 → the instance → Actions → Security → Modify IAM role**.
4. On the server, from the repository folder:

   ```sh
   sudo snap install aws-cli --classic
   sudo ./deploy/backup-to-s3.sh BUCKET
   echo "30 3 * * * root $PWD/deploy/backup-to-s3.sh BUCKET 2>&1 | logger -t nexora-s3" | sudo tee /etc/cron.d/nexora-s3
   ```

   The second command copies now; the third repeats it every day at 03:30.
   `journalctl -t nexora-s3` shows how it went.

To restore on a new server, download the three files of one backup from
the bucket into the backup folder, then follow
[Restore from a backup](../monitoring/RUNBOOK.md#restore-from-a-backup).

## Deploy a new version

1. Read the release notes (CHANGELOG.md) for steps of their own.
2. Take a backup, so the deploy can be undone even after migrations:

   ```sh
   docker compose exec maintenance python -m app.cli.maintenance backup
   ```

3. Switch to the version and start it:

   ```sh
   git fetch --tags
   git checkout vX.Y.Z
   docker compose build
   docker compose up -d --wait
   ```

   The setup job applies new migrations before the API starts. The API
   refuses to start against a database whose migrations don't match its
   code, so a half-applied deploy doesn't serve users.
4. Check as in step 7 above.

Users are signed in by tokens, so they stay signed in across a deploy.
A chat answer that is streaming while the API restarts is cut off; deploy
when few people are using it.

## Roll back

**No migration in the release** (CHANGELOG says so, or
`git diff vOLD vNEW -- backend/migrations` is empty): check out the old
version and start it.

```sh
git checkout vOLD
docker compose build
docker compose up -d --wait
```

**The release had migrations.** Two ways:

- **Downgrade the schema, keep the data written since.** Run with the
  *new* version still checked out, because only it knows how to undo its
  own migrations, then switch:

  ```sh
  docker compose run --rm --no-deps api alembic downgrade <old revision>
  git checkout vOLD
  docker compose build
  docker compose up -d --wait
  ```

  The old revision is the newest file in `backend/migrations/versions` of
  the old version. A downgrade drops what the migration added: columns
  and tables, and their data.
- **Restore the backup taken before the deploy.** Everything written
  since is lost: check out the old version, then follow
  [Restore from a backup](../monitoring/RUNBOOK.md#restore-from-a-backup).

## Migrations

- They live in `backend/migrations/versions`. The setup job applies them
  on every start (`alembic upgrade head`), and running them again
  changes nothing.
- See where the database is:
  `docker compose run --rm --no-deps api alembic current`.
- Apply them by hand:
  `docker compose run --rm --no-deps api alembic upgrade head`.
- Every migration has a downgrade. CI takes the database all the way
  down and up again.

## Rotate a secret

`python3 deploy/make_secrets.py --rotate NAME` writes a new value. A
container reads its secrets when it starts, so each one that uses the
secret is then recreated. The script names the secrets that need more
than that. Never print a secret: the commands below read it inside the
containers.

| Secret | After `--rotate` |
|---|---|
| `JWT_SECRET_KEY` | `docker compose up -d --wait --force-recreate api maintenance`. Everyone signs in again. |
| `POSTGRES_PASSWORD` | See below. |
| `GRAFANA_ADMIN_PASSWORD` | `docker compose up -d --wait --force-recreate grafana`, then `docker compose exec grafana sh -c 'grafana cli admin reset-admin-password --password-from-stdin < /run/secrets/GRAFANA_ADMIN_PASSWORD'` |
| `SMTP_PASSWORD` | Change it at the mail provider, write it to the file, then `docker compose up -d --wait --force-recreate api maintenance alertmanager`. |
| `GROQ_API_KEY`, `COHERE_API_KEY` | Make a new key at the provider, write it to the file, `docker compose up -d --wait --force-recreate api maintenance`, then delete the old key. |
| `LANGFUSE_REDIS_PASSWORD` | `docker compose up -d --wait --force-recreate langfuse-redis langfuse-web langfuse-worker` |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` | Make a new key pair in Langfuse (project settings, API keys), write both files, then `docker compose up -d --wait --force-recreate api maintenance` and delete the old pair in Langfuse. |
| `LANGFUSE_ADMIN_PASSWORD` | Change it in Langfuse, signed in, and write it to the file for the next person. |
| `LANGFUSE_SALT`, `LANGFUSE_ENCRYPTION_KEY` | Don't. Langfuse's stored API keys and encrypted settings depend on them. Change them only with a new, empty Langfuse. |
| `LANGFUSE_DB_PASSWORD`, `LANGFUSE_CLICKHOUSE_PASSWORD`, `LANGFUSE_MINIO_PASSWORD` | Internal to Langfuse's own containers, which nothing outside the Docker network reaches. Rotate them only when one may have leaked. Each service keeps the password it was first given, so treat a change like `POSTGRES_PASSWORD`: change it in the service, then recreate Langfuse. |

**`POSTGRES_PASSWORD`.** The database keeps the password it was created
with, so change it there too, then restart everything that connects:

```sh
python3 deploy/make_secrets.py --rotate POSTGRES_PASSWORD
docker compose up -d --wait --force-recreate --no-deps db
docker compose exec db sh -c 'printf "ALTER USER nexora PASSWORD '"'"'%s'"'"';\n" "$(cat /run/secrets/POSTGRES_PASSWORD)" | psql -q -U nexora -d nexora'
docker compose up -d --wait --force-recreate --no-deps api maintenance postgres-exporter
```

## What protects what

| Threat | What stops it |
|---|---|
| Someone reads the server's files | `.env` holds no secret; `deploy/secrets/` and `.env` are open only to their owner. |
| A container is compromised | It holds only the secrets it needs: Grafana's holds no database password. |
| Someone on the internet | Only Caddy listens. Grafana and Langfuse refuse non-admin networks before their sign-in page. The API needs a signed-in user; repeated failed sign-ins lock the account and slow the address down. |
| A stolen cookie or token | HTTPS only (HSTS), httpOnly and Secure refresh cookie, short-lived access tokens, sign-out everywhere from **Account**. |
| A mistake in settings | The API refuses to start in production with a development-only setting. |
