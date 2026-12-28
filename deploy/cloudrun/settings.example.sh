# Copy to settings.sh, fill in the first part, then load it in every new
# terminal:  source deploy/cloudrun/settings.sh
# Nothing here is secret: passwords and keys are in Secret Manager.

export PROJECT_ID=your-project-id
export REGION=asia-south1
export TAG=1.0.0

# The mail server for invitations and password resets.
export SMTP_HOST=smtp.gmail.com
export SMTP_PORT=587
export SMTP_USERNAME=you@gmail.com
export MAIL_FROM="NEXORA <you@gmail.com>"

# Worked out from the above: leave as they are.
export PROJECT_NUMBER=$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')
export REPO=$REGION-docker.pkg.dev/$PROJECT_ID/nexora
export SQL_INSTANCE=$PROJECT_ID:$REGION:nexora-db
export SERVICE_ACCOUNT=nexora-run@$PROJECT_ID.iam.gserviceaccount.com
export UPLOADS_BUCKET=$PROJECT_ID-nexora-uploads
export DOCUMENTS_BUCKET=$PROJECT_ID-nexora-documents
export APP_URL=https://nexora-$PROJECT_NUMBER.$REGION.run.app
