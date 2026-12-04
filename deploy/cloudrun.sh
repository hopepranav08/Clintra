#!/usr/bin/env bash
# Deploy Clintra to Google Cloud Run. Reads secrets from your local .env (never committed).
# Usage: PROJECT_ID=my-project ./deploy/cloudrun.sh
set -euo pipefail

: "${PROJECT_ID:?set PROJECT_ID}"
REGION="${REGION:-asia-south1}"
SERVICE="${SERVICE:-clintra}"
REPO="${REPO:-clintra}"
IMAGE="$REGION-docker.pkg.dev/$PROJECT_ID/$REPO/$SERVICE:$(git rev-parse --short HEAD)"

# Read KEY=VALUE pairs from .env without executing anything in it.
while IFS= read -r line || [ -n "$line" ]; do
  line="${line%$'\r'}"
  [[ -z "${line//[[:space:]]/}" || "$line" =~ ^[[:space:]]*# ]] && continue
  key="${line%%=*}"; val="${line#*=}"
  [[ "$key" =~ ^[A-Z_][A-Z0-9_]*$ ]] || continue
  if [[ "$val" =~ ^\"(.*)\"$ || "$val" =~ ^\'(.*)\'$ ]]; then val="${BASH_REMATCH[1]}"; fi
  export "$key=$val"
done < .env
# Prefer Neon's direct (unpooled) endpoint: asyncpg's prepared statements and PgBouncer's
# transaction pooling don't mix, and 3 instances x 10 connections is well within limits.
DATABASE_URL="${DATABASE_URL_UNPOOLED:-${DATABASE_URL:-}}"
: "${DATABASE_URL:?DATABASE_URL (Neon) missing in .env}"
case "$DATABASE_URL" in *localhost*|*127.0.0.1*) echo "DATABASE_URL points at localhost; set the Neon URL" >&2; exit 1;; esac
: "${GEMINI_API_KEY:?GEMINI_API_KEY missing in .env}"
JWT_SECRET="${JWT_SECRET:-$(python3 -c 'import secrets; print(secrets.token_urlsafe(48))')}"

gcloud config set project "$PROJECT_ID" >/dev/null
gcloud services enable run.googleapis.com artifactregistry.googleapis.com cloudbuild.googleapis.com secretmanager.googleapis.com
gcloud artifacts repositories describe "$REPO" --location "$REGION" >/dev/null 2>&1 ||
  gcloud artifacts repositories create "$REPO" --repository-format docker --location "$REGION"

put_secret() {  # name value
  if gcloud secrets describe "$1" >/dev/null 2>&1; then
    printf '%s' "$2" | gcloud secrets versions add "$1" --data-file=- >/dev/null
  else
    printf '%s' "$2" | gcloud secrets create "$1" --data-file=- --replication-policy automatic >/dev/null
  fi
}
put_secret clintra-database-url "$DATABASE_URL"
put_secret clintra-gemini-key "$GEMINI_API_KEY"
put_secret clintra-jwt-secret "$JWT_SECRET"
put_secret clintra-ncbi-key "${NCBI_API_KEY:-}"

SA="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')-compute@developer.gserviceaccount.com"
for s in clintra-database-url clintra-gemini-key clintra-jwt-secret clintra-ncbi-key; do
  gcloud secrets add-iam-policy-binding "$s" --member "serviceAccount:$SA" --role roles/secretmanager.secretAccessor >/dev/null
done

gcloud builds submit --tag "$IMAGE" .

SECRETS="DATABASE_URL=clintra-database-url:latest,GEMINI_API_KEY=clintra-gemini-key:latest,JWT_SECRET=clintra-jwt-secret:latest,NCBI_API_KEY=clintra-ncbi-key:latest"
ENVS="LLM_PROVIDER=gemini,LLM_MODEL=${LLM_MODEL:-gemini-3.6-flash},LLM_FAST_MODEL=${LLM_FAST_MODEL:-gemini-3.5-flash-lite},EMBED_MODEL=${EMBED_MODEL:-gemini-embedding-001},LLM_THINKING_LEVEL=${LLM_THINKING_LEVEL:-minimal},NCBI_EMAIL=${NCBI_EMAIL:-},TRUSTED_PROXY_HOPS=1,COOKIE_SECURE=true"

# Migrations run as a one-off Cloud Run job before the new revision takes traffic.
gcloud run jobs deploy "$SERVICE-migrate" --image "$IMAGE" --region "$REGION" \
  --set-secrets "$SECRETS" --set-env-vars "$ENVS" --command alembic --args upgrade,head --max-retries 0
gcloud run jobs execute "$SERVICE-migrate" --region "$REGION" --wait

gcloud run deploy "$SERVICE" --image "$IMAGE" --region "$REGION" --allow-unauthenticated \
  --min-instances 0 --max-instances 3 --concurrency 40 --memory 1Gi --cpu 1 --timeout 300 \
  --set-secrets "$SECRETS" --set-env-vars "$ENVS,APP_ORIGIN=https://placeholder"

# Cloud Run answers on two hostnames; prefer the deterministic one. CSRF also accepts
# same-origin requests, so either URL works.
NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
URL="https://$SERVICE-$NUMBER.$REGION.run.app"
gcloud run services update "$SERVICE" --region "$REGION" --update-env-vars "APP_ORIGIN=$URL" >/dev/null
echo "Clintra is live at $URL"
