# Deploying Clintra (Cloud Run + Neon)

Cost: free tiers cover a demo (Cloud Run scales to zero, Neon free Postgres, Gemini free tier).

## 1. Accounts and keys (once)

1. **Neon**: create a project (region close to Mumbai; Singapore if no Mumbai option) and copy
   the connection string. pgvector is enabled by the first migration.
2. **Gemini**: create a key in Google AI Studio.
3. **NCBI** (optional, recommended): create an API key in your NCBI account settings. It raises
   PubMed's limit from 3 to 10 requests/second, so the Trends tab loads ~3× faster.
4. **GCP**: a project with billing enabled (Cloud Run's free tier still needs it), and the
   `gcloud` CLI logged in (`gcloud auth login`).

Put the values in the repo-root `.env` (gitignored):

```
DATABASE_URL=postgresql://...neon.tech/neondb?sslmode=require
GEMINI_API_KEY=...
NCBI_API_KEY=...
NCBI_EMAIL=you@example.com
```

## 2. Pick model IDs

```bash
cd backend
LLM_PROVIDER=gemini uv run python -m app.cli list-models
```

Set `LLM_MODEL` (a Flash model) and `LLM_FAST_MODEL` (a Flash-Lite model) in `.env` from that
list. Measured on the free tier in December 2026: `gemini-3.6-flash` with
`LLM_THINKING_LEVEL=minimal` gives the first token in about 1 s; `low` takes about 4 s, and
`gemini-3.8-flash` took about 2 minutes per answer, so avoid it on the free tier. Check it
all works:

```bash
LLM_PROVIDER=gemini uv run python -m app.cli llm-smoke
```

## 3. Deploy

```bash
PROJECT_ID=your-gcp-project ./deploy/cloudrun.sh
```

The script builds the image with Cloud Build, stores secrets in Secret Manager, runs database
migrations as a Cloud Run job, deploys the service (max 3 instances), and prints the URL.

## 4. After the first deploy

```bash
# Sign up on the live site, then make yourself admin (uses DATABASE_URL from .env):
cd backend && uv run python -m app.cli make-admin you@example.com

# Pre-load demo topics so demo questions are fast and cheap:
uv run python -m app.cli ingest "metformin colorectal cancer"
uv run python -m app.cli ingest "GLP-1 agonists alcohol use disorder"
```

## Before a demo

Cloud Run and Neon both sleep when idle. Open the site and ask one question a few minutes
before you present, so the first real question is fast.

## Limits you can tune (env vars)

`AI_PER_USER_DAILY` (20), `GLOBAL_DAILY_AI_LIMIT` (300; keep it under your Gemini free-tier
daily quota), `ADMIN_RESERVED_AI` (40), `SIGNUPS_PER_IP_PER_DAY` (3).
