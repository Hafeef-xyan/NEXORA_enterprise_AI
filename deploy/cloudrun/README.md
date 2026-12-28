# NEXORA on Google Cloud Run

One Cloud Run service with two containers (web and API), and Google's
own services around it:

| Need | Service |
|---|---|
| Images | Artifact Registry, built by Cloud Build |
| Database | Cloud SQL for PostgreSQL 18, with daily backups |
| Documents | Cloud Storage: one bucket for uploads, one for the library |
| Passwords and keys | Secret Manager |
| Setup and migrations | a Cloud Run job, `nexora-setup` |
| Logs, metrics, alerts | Cloud Logging and Cloud Monitoring |
| Models | Groq and Cohere |

Redis, Prometheus, Grafana and Langfuse don't run here. To run them too,
use a server: [deploy/README.md](../README.md).

Run every command in **Cloud Shell** (the `>_` button at the top of the
Google Cloud console), which has `gcloud` and `git` ready.

## 1. Project and settings

Create a project with billing on, then in Cloud Shell:

```sh
git clone https://github.com/Hafeef-xyan/NEXORA_enterprise_AI.git nexora
cd nexora
cp deploy/cloudrun/settings.example.sh deploy/cloudrun/settings.sh
nano deploy/cloudrun/settings.sh
source deploy/cloudrun/settings.sh
gcloud config set project "$PROJECT_ID"
gcloud services enable run.googleapis.com sqladmin.googleapis.com \
  artifactregistry.googleapis.com cloudbuild.googleapis.com \
  secretmanager.googleapis.com storage.googleapis.com
source deploy/cloudrun/settings.sh
```

A new Cloud Shell window forgets the settings: run `cd nexora` and
`source deploy/cloudrun/settings.sh` again.

## 2. Database (start it first: it takes the longest)

```sh
gcloud sql instances create nexora-db --database-version=POSTGRES_18 \
  --edition=enterprise --tier=db-custom-1-3840 --region="$REGION" \
  --backup-start-time=20:00 --enable-point-in-time-recovery
gcloud sql databases create nexora --instance=nexora-db
openssl rand -hex 24 | tr -d '\n' | gcloud secrets create nexora-db-password --data-file=-
gcloud sql users create nexora --instance=nexora-db \
  --password="$(gcloud secrets versions access latest --secret=nexora-db-password)"
```

## 3. Passwords and keys

```sh
openssl rand -hex 48 | tr -d '\n' | gcloud secrets create nexora-jwt-secret --data-file=-
for name in nexora-groq-key nexora-cohere-key nexora-smtp-password nexora-login-password; do
  read -rsp "Value for $name: " value; echo
  printf '%s' "$value" | gcloud secrets create "$name" --data-file=-
done; unset value
```

It asks for four values, and shows nothing while you paste: the Groq key,
the Cohere key, the mail account's password (for Gmail, an app password),
and a password of at least 12 characters for the demo sign-ins.

## 4. Service account and buckets

```sh
gcloud iam service-accounts create nexora-run
gcloud projects add-iam-policy-binding "$PROJECT_ID" --condition=None \
  --member="serviceAccount:$SERVICE_ACCOUNT" --role=roles/cloudsql.client
for name in db-password jwt-secret groq-key cohere-key smtp-password login-password; do
  gcloud secrets add-iam-policy-binding "nexora-$name" \
    --member="serviceAccount:$SERVICE_ACCOUNT" --role=roles/secretmanager.secretAccessor
done
for bucket in "$UPLOADS_BUCKET" "$DOCUMENTS_BUCKET"; do
  gcloud storage buckets create "gs://$bucket" --location="$REGION" \
    --uniform-bucket-level-access --public-access-prevention
  gcloud storage buckets add-iam-policy-binding "gs://$bucket" \
    --member="serviceAccount:$SERVICE_ACCOUNT" --role=roles/storage.objectUser
done
gcloud storage buckets update "gs://$UPLOADS_BUCKET" --versioning
```

## 5. Documents

The setup job sends their full text to Cohere: use only documents you may
share. For the eight fictional samples in the repository:

```sh
gcloud storage cp -r knowledge_base/samples/* "gs://$DOCUMENTS_BUCKET/"
```

For your own library instead, make its manifest on your computer, from
the `backend` folder:

```sh
python -m app.cli.documents manifest ../knowledge_base/raw
```

Then open the documents bucket in the console and upload `manifest.json`
and the folders inside `knowledge_base/raw`. The manifest must be at the
top of the bucket.

## 6. Build the images

```sh
gcloud artifacts repositories create nexora --repository-format=docker --location="$REGION"
gcloud projects add-iam-policy-binding "$PROJECT_ID" --condition=None \
  --member="serviceAccount:$PROJECT_NUMBER-compute@developer.gserviceaccount.com" \
  --role=roles/cloudbuild.builds.builder
gcloud builds submit --config=deploy/cloudrun/cloudbuild.yaml \
  --substitutions="_REPO=$REPO,_TAG=$TAG" .
```

## 7. Set up the database

```sh
envsubst < deploy/cloudrun/setup-job.yaml > /tmp/setup-job.yaml
gcloud run jobs replace /tmp/setup-job.yaml --region="$REGION"
gcloud run jobs execute nexora-setup --region="$REGION" --wait
```

It creates the tables, fills in the sample ERP data, applies the
migrations and indexes the documents. If it fails, the last lines say why:

```sh
gcloud logging read 'resource.type="cloud_run_job"' --limit=40 --order=desc --format='value(textPayload,jsonPayload.message)'
```

## 8. Start NEXORA

```sh
envsubst < deploy/cloudrun/service.yaml > /tmp/service.yaml
gcloud run services replace /tmp/service.yaml --region="$REGION"
gcloud run services add-iam-policy-binding nexora --region="$REGION" \
  --member=allUsers --role=roles/run.invoker
echo "$APP_URL"
```

The last line is NEXORA's address. `allUsers` lets people reach the
sign-in page; NEXORA still needs an account. The address must be the same
as `gcloud run services describe nexora --region="$REGION" --format='value(status.url)'`.
If it isn't, set `APP_URL` in `settings.sh` to that one and repeat this step.

## 9. Sign-in accounts for the demo

```sh
gcloud run jobs execute nexora-setup --region="$REGION" --wait --args=docker/set-logins.sh
gcloud logging read 'resource.type="cloud_run_job" AND textPayload:"Password set for"' --limit=7 --format='value(textPayload)'
```

This gives one person of each role the demo password from step 3, and
lists their usernames. Use it only with the sample data: everyone with
the password can sign in as any of them, the administrator included.
For real users, sign in as the administrator and invite each person from
**Users**.

## 10. Check

- Sign in, ask a data question and a document question, use hold-to-talk.
- As the administrator: upload a PDF, ask about it, replace it, delete it.
- **System health** shows every dependency ready.
- **Audit log**: the sign-in shows your own IP address.
- Send yourself a password reset.

## Monitoring

Cloud Run's **Metrics** tab has requests, errors, response time, CPU and
memory; its **Logs** tab has NEXORA's logs, filtered by severity or
request ID. Nothing warns you until you add it, under **Monitoring**:

1. An **uptime check** on `/api/v1/health`, with an alert.
2. An **alert** on the service's 5xx responses.
3. An **alert** on Cloud SQL's disk and connections.

And under **Billing**, a budget with an alert.

## A new version

Change `TAG` in `settings.sh`, load it, then repeat the last command of
step 6, step 7 and step 8. To go back, send the traffic to the previous
revision in the service's **Revisions** tab. If the new version had
migrations, read [Roll back](../README.md#roll-back) first.

## Good to know

- **One instance only.** Request limits and the model queue are in the
  API's memory. More instances need Redis: set `REDIS_URL`.
- **Old records** aren't cleaned up by themselves here. The command is
  `python -m app.cli.maintenance cleanup`, for a daily job from Cloud
  Scheduler.
- **Stop paying:** delete the whole project once you no longer need it.
  The database and the always-on service cost money even when unused.
