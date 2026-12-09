#!/usr/bin/env bash
# Deploy Scheme Saathi to Google Cloud Run.
#
#   PROJECT_ID=my-project ./deploy.sh
#
# Optional: REGION (default asia-south1), SERVICE (default scheme-saathi),
#           GEMINI_MODEL (default from app/config.py),
#           MIN_INSTANCES (default 1), MAX_INSTANCES (default 3),
#           DAILY_CAP (default 2000).
#
# Secrets live in Secret Manager and are mounted as env vars at runtime.
# They are never baked into the image and never reach the browser.
set -euo pipefail

: "${PROJECT_ID:?Set PROJECT_ID, for example: PROJECT_ID=my-project ./deploy.sh}"
REGION="${REGION:-asia-south1}"
SERVICE="${SERVICE:-scheme-saathi}"
SECRET_NAME="${SECRET_NAME:-gemini-api-key}"
SESSION_SECRET_NAME="${SESSION_SECRET_NAME:-saathi-session-secret}"
MIN_INSTANCES="${MIN_INSTANCES:-1}"
MAX_INSTANCES="${MAX_INSTANCES:-3}"
DAILY_CAP="${DAILY_CAP:-2000}"

echo "==> Project ${PROJECT_ID} / region ${REGION} / service ${SERVICE}"

gcloud config set project "${PROJECT_ID}" >/dev/null

echo "==> Enabling APIs (idempotent)"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com secretmanager.googleapis.com >/dev/null

echo "==> Secret ${SECRET_NAME}"
if ! gcloud secrets describe "${SECRET_NAME}" >/dev/null 2>&1; then
  read -r -s -p "Paste your Gemini API key (input hidden): " GEMINI_KEY
  echo
  printf '%s' "${GEMINI_KEY}" | gcloud secrets create "${SECRET_NAME}" --data-file=- --replication-policy=automatic
  unset GEMINI_KEY
else
  echo "    already exists, leaving it alone"
fi

echo "==> Session secret ${SESSION_SECRET_NAME}"
if ! gcloud secrets describe "${SESSION_SECRET_NAME}" >/dev/null 2>&1; then
  python3 -c 'import secrets; print(secrets.token_hex(32), end="")' | \
    gcloud secrets create "${SESSION_SECRET_NAME}" --data-file=- --replication-policy=automatic
else
  echo "    already exists, leaving it alone"
fi

# Cloud Run's runtime service account needs read access to both secrets only.
PROJECT_NUMBER="$(gcloud projects describe "${PROJECT_ID}" --format='value(projectNumber)')"
RUNTIME_SA="${PROJECT_NUMBER}-compute@developer.gserviceaccount.com"
for sec in "${SECRET_NAME}" "${SESSION_SECRET_NAME}"; do
  gcloud secrets add-iam-policy-binding "${sec}" \
    --member="serviceAccount:${RUNTIME_SA}" \
    --role="roles/secretmanager.secretAccessor" >/dev/null
done

ENV_VARS="SAATHI_MOCK=0,SAATHI_DAILY_CAP=${DAILY_CAP}"
if [[ -n "${GEMINI_MODEL:-}" ]]; then
  ENV_VARS="${ENV_VARS},GEMINI_MODEL=${GEMINI_MODEL}"
fi

echo "==> Building and deploying from source"
gcloud run deploy "${SERVICE}" \
  --source . \
  --region "${REGION}" \
  --allow-unauthenticated \
  --port 8080 \
  --memory 1Gi \
  --cpu 1 \
  --cpu-boost \
  --concurrency 20 \
  --min-instances "${MIN_INSTANCES}" \
  --max-instances "${MAX_INSTANCES}" \
  --timeout 120 \
  --startup-probe="httpGet.path=/api/health,httpGet.port=8080,initialDelaySeconds=2,periodSeconds=10,failureThreshold=3" \
  --set-secrets "GEMINI_API_KEY=${SECRET_NAME}:latest,SAATHI_SESSION_SECRET=${SESSION_SECRET_NAME}:latest" \
  --set-env-vars "${ENV_VARS}"

URL="$(gcloud run services describe "${SERVICE}" --region "${REGION}" --format='value(status.url)')"
PREV_REV="$(gcloud run revisions list --service "${SERVICE}" --region "${REGION}" --sort-by="~metadata.creationTimestamp" --format="value(metadata.name)" | sed -n '2p' || true)"

echo
echo "==> Live at ${URL}"
echo "    Health check: curl -sf ${URL}/api/health"
echo
echo "==> Rollback command:"
if [[ -n "${PREV_REV}" ]]; then
  echo "    gcloud run services update-traffic ${SERVICE} --region ${REGION} --to-revisions ${PREV_REV}=100"
else
  echo "    gcloud run revisions list --service ${SERVICE} --region ${REGION}"
  echo "    gcloud run services update-traffic ${SERVICE} --region ${REGION} --to-revisions <PREVIOUS_REVISION>=100"
fi
echo
echo "==> Recommended production controls (run once on the project):"
echo "    1. Set a Cloud Billing budget alert in Console -> Billing -> Budgets & alerts"
echo "    2. Create a Cloud Monitoring uptime check on ${URL}/api/health and alerts on 5xx / 429 logs"
echo "    3. Put an HTTPS Load Balancer + Cloud Armor rate-limit policy in front of ${SERVICE} for multi-instance edge throttling"
