# Clintra v2 — Rebuild Design

Date: 2026-12-04 · Status: draft, awaiting owner approval

## 1. Intent and why

Clintra is a biomedical research assistant built for a hackathon: ask a question, get an
answer grounded in PubMed papers and ClinicalTrials.gov studies, generate hypotheses, look
up compounds and protein structures, view them in 3D, analyze uploaded papers, and share
findings with a team.

The hackathon build was never usable. The owner has been shortlisted for an internship
interview and may be asked to demo the project and walk through its code. Clintra v2 must
be something they can open live, use without anything breaking, and defend line by line.

The current state, found on inspection:

- Five real API keys (2 Cerebras, 2 Pinecone, 1 OpenAI) are in the public repo's history.
  `/api/debug-env` returns the Pinecone key to anyone. Most endpoints have no auth.
- When PubMed, PubChem or PDB calls fail, the code returns invented records (PMID
  12345678, author "Doe, J."). This is fabricated evidence.
- The "RAG" retrieves nothing; it inserts a placeholder string. Each chat message makes
  3+ sequential LLM calls (spell check, classify, answer).
- `backend/app/api.py` is 3,835 lines. Frontend `App.jsx` is ~1,300 lines with generic UI.
- Sponsor tech (Cerebras, Pinecone, Docker MCP Gateway) is wired in but mostly not working.

## 2. Goals, non-goals, anti-goals

**Goals**
- Every feature in the inventory (§5) works end to end, on real data.
- Safe to deploy on the public internet: no leaked secrets, real auth and authorization,
  rate limits and per-user AI quotas so a stranger can't run up the bill.
- Fast: first streamed token of a research answer in ~4 s on a typical query.
- A distinctive retro pixel-art UI (§8), not a generic dashboard.
- Code small and clear enough to explain in an interview; tests for the parts that matter.
- An honest README: what it does, how it works, how to run and deploy it.

**Non-goals**
- Medical advice. Clintra summarizes literature for researchers; the UI says so.
- Real-time collaborative editing (workspaces are share-and-comment, not live co-editing).
- Email sending (invites go to existing accounts by email; no verification mails).
- Supporting LLM providers other than Gemini at launch (the LLM layer is one module, so a
  swap is a single file, but only Gemini and a test fake are built).

**Anti-goals (failure even if it "works")**
- Any fabricated citation, paper, trial, compound or structure. If a source is down, say so.
- Any secret in the repo, the frontend bundle, logs or an API response.
- Features that exist only as a button that does nothing, or an endpoint the UI never uses.
- Marketing hype in the UI or README ("revolutionary", "10x", fake stats).

## 3. Constraints

- Owner supplies new keys: a Gemini API key (Google AI Studio), optionally a free NCBI
  API key. Leaked old keys must be revoked by the owner in each provider's dashboard;
  rewriting git history does not undo a public leak, so history is not rewritten.
- Free or near-free hosting: Cloud Run (owner already deploys there) + Neon Postgres
  free tier. Gemini free tier rate limits apply, so caching and quotas matter.
- External data sources are free public APIs and stay: NCBI E-utilities (PubMed),
  ClinicalTrials.gov API v2, PubChem PUG-REST, RCSB PDB Data/Search APIs, AlphaFold DB
  API, PubTator3 API. NCBI policy: ≤3 req/s without key, ≤10 req/s with key; send `tool`
  and `email` params.
- Commits must not contain AI attribution lines.

## 4. Approaches

1. **Fresh rewrite on the same stack (chosen).** FastAPI backend split into small
   modules; React + TypeScript frontend written from scratch. Connector knowledge from
   the old code is reused as reference; old code is deleted (git history keeps it).
   Trade-off: most work up front, but every line is new, tested and explainable.
2. **Refactor in place.** Split `api.py`, fix bugs one by one. Keeps the old structure and
   its hidden bugs; slower to reach "nothing broken"; harder to explain. Rejected.
3. **Switch to Next.js full-stack.** One language, but discards the Python side, which fits
   the data/AI work better, and adds more unfamiliar surface to defend. Rejected.

The owner chose scope option **B: keep every feature, rebuilt properly** (over a trimmed
core), and left the technical choices to the builder. The choices below are the builder's
calls, stated to the owner: Gemini (LLM + embeddings), pgvector in Postgres instead of
Pinecone, Cloud Run + Neon for hosting, a `rebuild` branch merged to `main` when complete.

## 5. Feature inventory (old → new)

Every feature that existed in the old UI or backend, and what it becomes. "Old: backend
only" means an endpoint existed but the UI never called it; v2 gives each one a real UI.

| # | Feature | Old | v2 |
|---|---------|-----|----|
| 1 | Accounts | register/login/me, JWT in localStorage | Register, login, logout, me, change password, delete account. Cookie sessions (§7). |
| 2 | Research chat (literature mode) | `/smart-chat`, OpenAI classify + Cerebras | Streamed, cited answers from live PubMed + trials (§6). Detects small talk and replies without retrieval. |
| 3 | Hypothesis mode | `/hypothesis` | Same retrieval; structured output: 3–5 hypotheses, each with rationale, cited support, confidence (low/med/high + why), and a suggested experiment. |
| 4 | Data mode ("download") | `/download`, regex name extraction | Entity extraction in the planner call. Compound card from PubChem (formula, MW, SMILES, InChIKey, XLogP, TPSA, H-bond donors/acceptors, synonyms, 2D image) with downloads (SDF 2D/3D, JSON). Protein card from RCSB PDB (top structures, method, resolution) with PDB/mmCIF downloads, plus AlphaFold model when a UniProt accession is known. "Open in 3D" button. |
| 5 | 3D molecule viewer | custom three.js, partly broken | 3Dmol.js. Load by name, PubChem CID or PDB ID. Styles: stick, ball-and-stick, sphere, cartoon (proteins). Spin, reset, screenshot, atom hover label. A "retro" toggle renders at low resolution with `image-rendering: pixelated`. Deep link `/molecules/:source/:id`. |
| 6 | File analysis | `/analyze-file`, OpenAI vision | Upload PDF, DOCX, TXT/MD or image (PNG/JPG/WebP), ≤10 MB, PDFs ≤50 pages. Text is extracted, chunked, embedded and stored scoped to that chat session; an image goes to Gemini multimodal. Clintra returns a summary, and later questions in that session retrieve from the file's chunks alongside PubMed ("chat with your paper"). The original file is not stored. |
| 7 | Chat sessions | create/list/rename | Create, list, rename, delete, auto-title from the first question. Messages persist with their sources. |
| 8 | Message search | client-side, current chat only | Server-side full-text search across all the user's sessions (Postgres `tsvector`), with jump-to-message. |
| 9 | Export / import | JSON chat export/import; backend-only PDF/CSV | Export a session as Markdown, JSON or PDF; export its citations as BibTeX, RIS or CSV. Import a Clintra JSON export as a new session (validated, size-capped). |
| 10 | Team workspaces | create/list/invite (modal) | Workspaces page: create, rename, delete (owner); invite an existing user by email; remove member; leave. Share any assistant answer into a workspace (snapshot of question, answer, sources + note). |
| 11 | Comments | backend only | Comment threads on shared items; author can edit/delete own comment; owner can delete any. |
| 12 | Research trends | backend only | "Trends" tab: PubMed publications per year for the query's search (last 15 years), real counts from E-utilities, pixel bar chart, cached 24 h. |
| 13 | Knowledge graph | backend only, matplotlib images | "Graph" tab: genes, chemicals, diseases and variants annotated by PubTator3 across the answer's papers; co-occurrence graph drawn interactively (d3-force), nodes link to the papers that mention them. |
| 14 | Semantic search | backend only | "Library" page: semantic search over every paper and trial Clintra has ingested, plus the user's own uploaded files. |
| 15 | ETL + data quality | backend only, partly mock | Ingestion pipeline every search runs through: normalize → validate → dedupe (PMID, NCT ID, DOI) → upsert → embed. Admin-only CLI to bulk-ingest a topic, and an admin stats endpoint/page (documents by source, validation rejects, runs). |
| 16 | Query enhancement | backend only + 2 extra LLM calls | Inside the single planner call: typo correction, synonym/MeSH-style expansion. Shown to the user as "Searched PubMed for: …". |
| 17 | Smart analysis | backend only | Folded into research answers: each answer ends with an evidence-strength note (study types, recency, gaps). |
| 18 | Pages and chrome | homepage, about, theme toggle, offline banner, profile menu | Landing, About, Settings (account, today's AI quota, delete account), 404 ("GAME OVER"), light/dark themes, offline banner, profile menu. |

## 6. AI pipeline

**Provider.** Google Gemini via the `google-genai` SDK, behind `app/llm/` with an
interface (`generate_json`, `stream_text`, `embed`, `describe_image`) and two
implementations: `gemini` and `fake` (deterministic, for tests and keyless demos). Model
IDs come from settings: `LLM_MODEL` (Flash class, answers), `LLM_FAST_MODEL`
(Flash-Lite class, planning and titles), `EMBED_MODEL` (Gemini embedding, 768-dim via
`output_dimensionality`). Default IDs are set at implementation time after listing the
models available to the owner's key; model names have changed often in 2026.

**One research message, step by step** (`POST /api/chat/sessions/{id}/messages`,
response is Server-Sent Events):

1. **Plan** (fast model, JSON schema output, ~1 s): `intent` (`smalltalk` | `research` |
   `hypothesis` | `data`), `corrected_query`, `pubmed_query` (Boolean, synonyms
   expanded), `trials_query`, `entities` {compounds, targets/genes, diseases}. The mode
   chosen in the UI is a hint, not overridden except for small talk. Small talk → stream a
   short reply and stop.
2. **Retrieve in parallel** (`asyncio.gather`, shared `httpx.AsyncClient`, 8 s timeout,
   2 retries with backoff, per-host rate limiter): PubMed ESearch (relevance, 25 IDs) →
   EFetch abstracts; ClinicalTrials.gov v2 (10 studies); in data/hypothesis modes also
   PubChem and RCSB for extracted entities; session file chunks if any. Search results
   are cached 24 h in Postgres keyed by normalized query.
3. **Ingest**: new records pass the ingestion pipeline (§5 #15) and get embedded in one
   batched call. Known records are reused, not re-embedded.
4. **Rank**: cosine similarity in pgvector between the query embedding and candidates;
   keep top 8 papers, top 4 trials, top 4 file chunks.
5. **Generate** (main model, streamed): sources are passed as numbered, delimited data
   blocks. The prompt requires citing only those numbers, saying plainly when evidence is
   thin or conflicting, and not giving medical advice. After streaming, citation numbers
   that don't map to a source are removed and reported in `meta`.
6. **Persist** the user message, assistant message, sources JSON, planner output and
   timings.

**SSE events**: `status` (stage + human text, e.g. "Searching PubMed…", "Found 25
papers"), `plan` (corrected/expanded queries), `sources` (list), `token`, `done`
(message id, usage), `error` (user-safe message). The frontend shows `status` as a
retro progress bar.

**Failure honesty**: if a source fails or times out, the answer is generated from the
sources that did return, and the UI shows "PubMed unavailable" (or similar). If nothing
returns, Clintra says it couldn't retrieve evidence; it never answers from nothing while
looking cited.

**Cost and latency**: 2 LLM calls per research message (plan + answer) plus one
embedding batch, versus 3–5 before. Titles use the fast model once per session.

## 7. Security (public deployment)

- **Secrets**: only in environment / Google Secret Manager. `.env.example` has
  placeholders. `gitleaks` runs in CI and as a pre-commit hook. Debug endpoints removed.
- **Passwords**: Argon2id (`pwdlib`), min length 10, max 128.
- **Sessions**: short-lived JWT access token (15 min) and a rotating refresh token
  (7 days, stored hashed in DB, revocable on logout/password change), both in
  `HttpOnly; Secure; SameSite=Lax` cookies. Nothing auth-related in localStorage.
- **CSRF**: double-submit token (readable `csrf` cookie echoed in `X-CSRF-Token`) on all
  state-changing requests, plus `Origin` check.
- **Brute force**: login limited per IP and per account; generic error messages.
- **Sign-up** (owner chose open sign-up so interviewers can register on the spot): no
  email verification, so account creation is limited per IP (default 3 per day) and the
  global daily AI budget below is the real cost cap.
- **Authorization**: every query scoped to the owner or workspace membership in one
  shared dependency; tests try cross-user access (IDOR) for every resource type.
- **Abuse and cost**: per-IP request rate limit and per-user daily AI quota (default 20
  AI requests/day, configurable), both stored in Postgres so they hold across Cloud Run
  instances. Cloud Run max instances capped (3).
- **Free-tier capacity** (owner confirmed Gemini stays on the free tier, no billing):
  free-tier limits are per Google project and shared by all users, so a per-user quota
  alone can't protect the demo. Builder's calls:
  - A global daily AI budget (`GLOBAL_DAILY_AI_LIMIT`, set below the key's free-tier
    daily limit) counted in Postgres. When it's used up, the UI shows a clear
    "Clintra's daily capacity is used up, back at HH:MM" state instead of errors.
  - A reserved slice of that budget only admin accounts can use, so the owner can always
    demo.
  - On a 429 from the main model, the answer step falls back to the fast model once
    before failing.
  - Embeddings are cached per document forever, and the admin CLI pre-ingests demo
    topics, so demo questions mostly need no new embedding calls.
  - The planner call is skipped for small talk caught by a tiny local check (greetings,
    thanks) to save calls.
- **Input limits**: pydantic models with length caps (question ≤ 2,000 chars, comment ≤
  2,000, names ≤ 100); uploads checked by size and magic bytes, not the client's MIME
  type; PDF page cap; import JSON size-capped and schema-validated.
- **No SSRF surface**: the server only calls a fixed allowlist of hosts; identifiers are
  validated by regex before use (PDB `^[0-9][A-Za-z0-9]{3}$`, CID digits, NCT
  `^NCT\d{8}$`, UniProt accession pattern). Users can't make the server fetch a URL.
- **Output safety**: answers render through `react-markdown` without raw HTML; external
  links get `rel="noopener noreferrer"` and must be http(s).
- **Prompt injection**: retrieved text is passed as delimited data; the model has no tools
  or side effects; its output is treated as untrusted text.
- **Headers**: CSP, HSTS, `X-Content-Type-Options`, `frame-ancestors 'none'`,
  `Referrer-Policy`, `Permissions-Policy`. Production is same-origin (SPA served by the
  API container), so no CORS is opened.
- **Errors and logs**: user-safe error bodies with a request ID; structured JSON logs
  without secrets, passwords or tokens; queries truncated in logs.
- **Supply chain**: pinned and locked dependencies (`uv.lock`, `package-lock.json`),
  Dependabot, `pip-audit` and `npm audit` in CI. Non-root container.
- **Database**: migrations via Alembic (no `create_all` at startup); TLS to Neon; the
  app's DB role has no superuser rights.
- **Privacy**: users can delete their account and all their data. Gemini free tier may use
  inputs to improve Google products; the About page and README say so.

## 8. Frontend and visual design

**Stack**: React 19, Vite, TypeScript, React Router, TanStack Query, `react-markdown` +
`remark-gfm`, 3Dmol.js, d3-force. Plain `fetch` wrapper (handles CSRF, refresh-on-401,
SSE parsing). Styling: Tailwind CSS v4 with design tokens as CSS variables, plus a small
set of hand-written component classes for pixel effects.

**Routes**: `/` landing · `/about` · `/login` · `/signup` · `/app` and `/app/c/:id`
(chat) · `/molecules` and `/molecules/:source/:id` · `/library` · `/workspaces` and
`/workspaces/:id` · `/settings` · `/admin` (admin role only) · `*` 404.

**Look: "Pixel Paper"**, retro pixel art on the owner's Punyat Kay palette.
- Light theme: paper `#faf7ec`, surface `#fff`, ink `#111`, sun `#ffe14d`, accents cyan
  `#0a7ea4`, lime `#2c8a3c`, lavender `#6a5acd`, red `#d23a3a`. Dark theme "Night
  Arcade": `#0c0c10` background, `#f4f1e8` text, sun as the solid fill.
- Type: a pixel display font for headings, labels, buttons and numbers; a clean sans
  (Inter Tight / Inter) for body text and answers so long reading stays easy; a pixel
  mono for IDs and data.
- Shapes: 2–3 px ink borders, stepped pixel corners, hard offset shadows (`4px 4px 0
  ink`) that collapse when a button is pressed. Custom 16×16 pixel icon set (SVG,
  `shape-rendering: crispEdges`). A pixel mascot (a small lab-flask creature) idles with
  a bob and reacts to thinking / found / error states.
- Motion: marquee ticker band in sun yellow with ink borders (data sources, tips);
  floating cards; bobbing typing dots and a blinking cursor while streaming; an 8-bit
  segmented progress bar driven by SSE `status`; pixel-dissolve page transitions;
  `steps()` timing for sprite animation. All motion respects
  `prefers-reduced-motion`.

**Chat layout** (desktop): left sidebar of sessions; center conversation with a
cartridge-style mode switch (RESEARCH / HYPOTHESIS / DATA) and composer with file
upload; right "Evidence" panel with tabs Sources · Trends · Graph. Citations `[n]` in the
answer highlight the matching source card. Mobile: sidebar becomes a drawer and Evidence
a bottom sheet.

```
┌───────────┬──────────────────────────────┬──────────────┐
│ ▓ CLINTRA │ [RESEARCH][HYPOTHESIS][DATA] │ SOURCES│TRND│G│
│ + NEW     │                              │ [1] Paper …  │
│ ▸ chat 1  │  you> metformin + cancer?    │ [2] Trial …  │
│ ▸ chat 2  │  ▓▓▓▓▓░░░ RANKING 25 PAPERS  │ [3] Paper …  │
│           │  clintra> Evidence suggests… │              │
│ ☺ mascot  │  [ ask anything…      ] [⇪]  │              │
└───────────┴──────────────────────────────┴──────────────┘
```

**Accessibility**: WCAG AA contrast in both themes, visible thick focus outlines, full
keyboard use, `aria-live` region for streaming status, alt text on structure images.

## 9. Backend layout and data model

```
backend/
  app/
    main.py            # app factory, middleware, static SPA serving
    config.py          # pydantic-settings; all env in one place
    db.py              # async SQLAlchemy engine/session
    models/            # ORM models
    schemas/           # pydantic request/response models
    api/               # routers: auth, chat, data, molecules, files, library,
                       #          workspaces, comments, export, trends, graph, admin
    services/          # pipeline, ingestion, ranking, quotas, exporters
    connectors/        # pubmed, trials, pubchem, pdb, alphafold, pubtator (async)
    llm/               # interface, gemini, fake, prompts
    security/          # passwords, tokens, csrf, rate limits, headers
  migrations/          # Alembic
  tests/
```

Tables (Postgres 17 + pgvector): `users` (role user/admin), `refresh_tokens`,
`chat_sessions`, `chat_messages` (content, mode, `sources` jsonb, `meta` jsonb,
`tsvector`), `documents` (source pubmed/ctgov/upload, external_id unique per source,
title, authors, journal, year, url, text, meta jsonb, `embedding vector(768)`, owner and
session for uploads), `document_chunks` (uploads), `query_cache`, `usage_counters`
(user, day, ai_requests), `rate_limit_hits`, `workspaces`, `workspace_members`
(owner/member), `shared_items` (snapshot jsonb + note), `comments`, `ingestion_runs`.

## 10. Deployment

- One Docker image: Node stage builds the SPA; Python stage (slim, non-root) serves
  `/api/*` and the static SPA with history fallback.
- Cloud Run (region asia-south1), min instances 0, max 3, secrets from Secret Manager.
- Neon Postgres free tier with `vector` extension. `alembic upgrade head` runs as a
  Cloud Run job (or a one-off command) before each deploy.
- Local dev: `docker compose up` runs `pgvector/pgvector:pg17` + backend with reload +
  Vite dev server proxying `/api`. `LLM_PROVIDER=fake` works with no keys at all.
- CI (GitHub Actions): ruff, pytest (Postgres service), frontend lint + typecheck + vitest
  + build, gitleaks, pip-audit, npm audit. Deployment is a documented `gcloud` script;
  automated deploy from CI is optional and left until the owner's GCP setup is known.

## 11. Testing

- Backend: pytest with an async test client; external APIs mocked with `respx` from
  recorded fixtures; LLM via the `fake` provider. Must cover: auth flows, CSRF, cross-user
  access for every resource, rate limit and quota, upload validation, ingestion
  validation/dedupe, citation mapping (no citation without a source), SSE event order,
  source-failure honesty (no fabricated records).
- Frontend: vitest + Testing Library for SSE parsing, citation rendering, auth flow.
- One Playwright smoke test against the local stack with the fake LLM: sign up → ask →
  see streamed answer and sources → open 3D viewer.

## 12. Repo cleanup and migration

- Old code removed: `backend/app/*` (old), `frontend/app/*` (old), `db/schema.sql`
  (replaced by Alembic), old Dockerfiles. Git history keeps it.
- Owner's uncommitted work was saved to local branch `backup/pre-rebuild-wip`.
- Untracked `clintra-logo-simple.html` and `logo-generator.html` are left untouched.
- Work happens on branch `rebuild`, pushed regularly, merged to `main` once the full app
  works end to end and CI is green. Old branches `dev`, `dev-clean` are left alone.
- README rewritten: honest description, architecture diagram, screenshots/GIF, local
  setup, deploy guide, security notes, data-source credits, "not medical advice".
  Credits (owner's choice): "v1 was built at a hackathon by Pranav Swami, Neha Sharma,
  Vedant Sankpal and Swadha Lonkar; v2 is a ground-up rebuild by Pranav Swami," with the
  existing GitHub/LinkedIn links kept.
- `.env.example` with placeholders only; `LICENSE` kept.

## 13. Decided vs. left to the builder

**Decided by the owner**: full scope (option B); drop sponsor tech; retro pixel-art UI
inspired by Punyat Kay; must be publicly deployable and secure; direct commits allowed;
no AI attribution in commits; Gemini free tier only; open sign-up; README credits as in
§12.

**Delivery** (owner): there is time before the interview, so build layer by layer
(foundation → backend features → frontend → deploy), at a brisk pace. `rebuild` merges
to `main` once the whole app works end to end. Before the interview, the owner needs
time to read the code, and the live URL should be warmed up shortly before the demo
(Cloud Run and Neon both scale to zero).

**Builder's calls (stated, owner can override)**: fresh rewrite on FastAPI + React/TS;
Gemini + pgvector; Cloud Run + Neon; Argon2id + cookie JWT; 60 AI requests/day default
quota; feature mapping in §5; `rebuild` branch workflow; no history rewrite.

**Left to the builder**: exact Gemini model IDs (verified against the owner's key); exact
pixel fonts and mascot design; chart and graph styling; quota and rate-limit numbers;
chunk sizes and ranking cut-offs; file/component naming; test fixture recording.

**Needed from the owner** (confirmed 2026-12-04 they will provide all of these, placed in
the gitignored `.env`, never pasted into chat): free-tier Gemini API key; Neon connection
string; NCBI API key and contact email; GCP project for Cloud Run. Owner will revoke the
five leaked keys.
