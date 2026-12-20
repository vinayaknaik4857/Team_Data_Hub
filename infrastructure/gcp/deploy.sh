#!/usr/bin/env bash
# ==============================================================================
# NEXUS — Google Cloud Platform Deployment Blueprint
# Provision managed Cloud SQL (PostgreSQL 16), Secret Manager, Cloud Run
# (API + Frontend), Cloud Scheduler, and Budget Alerts.
# ==============================================================================
set -euo pipefail

PROJECT_ID="${GCP_PROJECT_ID:?Set GCP_PROJECT_ID}"
REGION="${GCP_REGION:-us-central1}"
SQL_INSTANCE="nexus-postgres-16"
BILLING_ACCOUNT="${GCP_BILLING_ACCOUNT:-}"

echo "==> Setting active GCP project: ${PROJECT_ID}"
gcloud config set project "${PROJECT_ID}"

echo "==> Enabling required GCP APIs"
gcloud services enable \
  run.googleapis.com \
  sqladmin.googleapis.com \
  secretmanager.googleapis.com \
  cloudscheduler.googleapis.com \
  artifactregistry.googleapis.com \
  logging.googleapis.com \
  monitoring.googleapis.com

echo "==> Creating Artifact Registry repository"
gcloud artifacts repositories create nexus \
  --repository-format=docker \
  --location="${REGION}" \
  --description="NEXUS container images" || true

echo "==> Creating Cloud SQL PostgreSQL 16 instance (automated daily backups)"
gcloud sql instances create "${SQL_INSTANCE}" \
  --database-version=POSTGRES_16 \
  --tier=db-f1-micro \
  --region="${REGION}" \
  --backup-start-time=02:00 \
  --retained-backups-count=7 || true

gcloud sql databases create nexus --instance="${SQL_INSTANCE}" || true

echo "==> Storing secrets in Secret Manager (populate values securely via CLI/Console)"
for SECRET in nexus-database-url nexus-session-secret nexus-credential-key nexus-google-client-secret; do
  gcloud secrets create "${SECRET}" --replication-policy="automatic" || true
done

echo "==> Deploying FastAPI Backend to Cloud Run"
gcloud run deploy nexus-api \
  --source=./backend \
  --region="${REGION}" \
  --allow-unauthenticated \
  --add-cloudsql-instances="${PROJECT_ID}:${REGION}:${SQL_INSTANCE}" \
  --set-env-vars="NEXUS_ENV=production,SESSION_COOKIE_SECURE=true,ENABLE_DEV_AUTH=false" \
  --set-secrets="DATABASE_URL=nexus-database-url:latest,SESSION_SECRET=nexus-session-secret:latest,CREDENTIAL_ENCRYPTION_KEY=nexus-credential-key:latest"

echo "==> Deploying React Frontend to Cloud Run"
gcloud run deploy nexus-web \
  --source=./frontend \
  --region="${REGION}" \
  --allow-unauthenticated

if [[ -n "${BILLING_ACCOUNT}" ]]; then
  echo "==> Creating \$50/month budget alert (50%, 80%, 100%)"
  gcloud billing budgets create \
    --billing-account="${BILLING_ACCOUNT}" \
    --display-name="NEXUS Monthly Budget" \
    --budget-amount=50USD \
    --threshold-rule=percent=0.5 \
    --threshold-rule=percent=0.8 \
    --threshold-rule=percent=1.0 || true
fi

echo "==> Deployment blueprint complete."
