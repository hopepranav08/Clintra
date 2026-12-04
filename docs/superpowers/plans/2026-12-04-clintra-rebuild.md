# Clintra v2 Rebuild Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rebuild Clintra from scratch: every feature in the spec's inventory working on real data, secure enough for a public Cloud Run deployment, with a retro pixel-art React UI.

**Architecture:** One FastAPI service (async SQLAlchemy + Postgres/pgvector) exposes `/api/*` and serves the built React SPA from the same origin. A research message runs plan → parallel retrieval (PubMed, ClinicalTrials.gov, PubChem, RCSB, uploaded files) → ingest/embed → pgvector rank → streamed Gemini answer over SSE. Frontend is React 19 + TypeScript + Vite + Tailwind v4 with a hand-built pixel component kit.

**Tech Stack:** Python 3.12, uv, FastAPI, SQLAlchemy 2 (asyncio) + asyncpg, Alembic, pgvector, httpx, google-genai, pwdlib[argon2], PyJWT, defusedxml, pypdf, python-docx, filetype, fpdf2, pytest + respx · React 19, TypeScript, Vite, Tailwind CSS v4, React Router 7, TanStack Query 5, react-markdown + remark-gfm, 3dmol, d3-force, Vitest, Playwright · Docker, Cloud Run, Neon Postgres, GitHub Actions.

**Spec:** `docs/superpowers/specs/2026-12-04-clintra-rebuild-design.md`

## Global Constraints

- Never fabricate a paper, trial, compound, structure or citation. A failed source raises `SourceUnavailable`; the UI says which source failed.
- No secrets in code, tests, logs, API responses or the frontend bundle. `.env` is gitignored; `.env.example` has placeholders only.
- Commit messages: conventional style, no AI attribution or co-author trailers.
- No hype copy anywhere ("revolutionary", "10x", invented metrics). UI states Clintra is not medical advice.
- Limits (all in `app/config.py`, env-overridable): question ≤ 2,000 chars; comment ≤ 2,000; names/titles ≤ 100; upload ≤ 10 MB; PDF ≤ 50 pages; import JSON ≤ 2 MB; password 10–128 chars; access token 15 min; refresh token 7 days; per-user AI 20/day; signup 3/IP/day; login 10/IP/15 min and 5 failures/account/15 min; general 120 requests/IP/min.
- Retrieval: PubMed retmax 25; trials pageSize 10; keep top 8 papers, 4 trials, 4 file chunks; HTTP timeout 8 s, 2 retries with backoff; search cache TTL 24 h; trends window 15 years.
- Embeddings: 768 dimensions, L2-normalized.
- Python ≥ 3.12; Node 24; Postgres 17 with `vector` extension.
- Every endpoint except `/api/health`, `/api/auth/register|login|refresh|csrf` requires auth. Every state-changing request requires CSRF.
- Data model, SSE event names and route paths below are fixed; frontend and backend must match them exactly.

## Review Focus

1. **Zero results** (PubMed returns no IDs, or trials empty): answer states no evidence was found, cites nothing, `sources` is empty. → Task 9 `test_zero_results_answers_honestly`.
2. **Double send** (user submits twice in one session while a reply streams): second request gets HTTP 409 `session_busy`, no interleaved messages. → Task 9 `test_concurrent_send_rejected`.
3. **Gemini 429 / free-tier exhaustion mid-request**: main model 429 → retry once on fast model → else `error` event `capacity` and the AI quota unit is refunded. → Task 9 `test_rate_limited_llm_falls_back_then_refunds`.
4. **Access token expires while several requests are in flight**: the frontend performs exactly one refresh and replays the others. → Task 17 `api.test.ts › refreshes once for parallel 401s`.
5. **Odd input** (whitespace-only, 2,001 chars, emoji-only, non-English question): 422 for empty/too long; emoji/non-English flow through the planner without crashing. → Task 9 `test_question_validation`, `test_non_english_question_streams`.

---

## File Structure

```
backend/
  pyproject.toml, uv.lock, alembic.ini, Dockerfile (dev only)
  app/
    main.py              create_app(); mounts routers, middleware, SPA static
    config.py            Settings (pydantic-settings)
    db.py                engine, async_session, get_db
    logging.py           JSON logging, request-id contextvar
    errors.py            AppError hierarchy + handlers
    models.py            all ORM models (one file; ~15 small classes)
    schemas.py           shared pydantic schemas (split per domain if >400 lines)
    security/            passwords.py, tokens.py, csrf.py, headers.py, ratelimit.py, deps.py (current_user, require_admin, client_ip)
    llm/                 base.py, fake.py, gemini.py, prompts.py, factory.py
    connectors/          http.py (shared client, host limiter, retry), pubmed.py, trials.py, pubchem.py, pdb.py, alphafold.py, uniprot.py, pubtator.py
    services/            ingestion.py, ranking.py, retrieval.py, pipeline.py, citations.py, quotas.py, files.py, exporters.py, trends.py, graph.py, search.py
    api/                 health.py, auth.py, chat.py, files.py, molecules.py, trends.py, graph.py, library.py, workspaces.py, export.py, usage.py, admin.py
    cli.py               ingest, make-admin, list-models, llm-smoke
  migrations/            env.py, versions/0001_initial.py
  tests/                 conftest.py, fixtures/ (recorded API payloads), test_*.py
frontend/
  package.json, vite.config.ts, tsconfig.json, index.html, playwright.config.ts
  src/
    main.tsx, App.tsx (routes)
    styles/              tokens.css, pixel.css, index.css
    lib/                 api.ts, sse.ts, types.ts, format.ts
    components/pixel/    Button, Panel, Tabs, Badge, Input, Modal, Toast, Marquee, ProgressBar, Mascot, Icon (+ icons.ts sprite data), Spinner
    components/          AppShell, Markdown, ThemeToggle, OfflineBanner, ProfileMenu
    features/            landing/, auth/, chat/, molecules/, library/, workspaces/, settings/, admin/
  e2e/smoke.spec.ts
Dockerfile               production multi-stage (SPA + API)
docker-compose.yml       dev: db (pgvector/pgvector:pg17) + backend + frontend
.github/workflows/ci.yml, .github/dependabot.yml, .gitleaks.toml, .pre-commit-config.yaml
deploy/cloudrun.sh, docs/DEPLOY.md, README.md, .env.example
```

---

## Phase 0 — Foundation

### Task 1: Repo reset and backend skeleton

**Files:**
- Delete: `backend/app/**` (old), `backend/requirements.txt`, `backend/Dockerfile`, `frontend/**` (old), `db/schema.sql`, `docker-compose.yml`, `.env.example`
- Create: `backend/pyproject.toml`, `backend/app/{__init__,main,config,db,logging,errors}.py`, `backend/app/api/health.py`, `backend/tests/conftest.py`, `backend/tests/test_health.py`, `docker-compose.yml` (db service only for now), `.env.example`, `.gitignore` (rewrite)

**Interfaces:**
- Produces: `Settings` (fields: `database_url`, `llm_provider: Literal["gemini","fake"]`, `gemini_api_key`, `llm_model`, `llm_fast_model`, `embed_model`, `ncbi_api_key`, `ncbi_email`, `jwt_secret`, `app_origin`, `cookie_secure: bool`, `trusted_proxy_hops: int`, all limits from Global Constraints, `global_daily_ai_limit=300`, `admin_reserved_ai=40`); `get_settings() -> Settings` (lru_cached); `create_app(settings: Settings | None = None) -> FastAPI`; `get_db() -> AsyncIterator[AsyncSession]`; `AppError(status: int, code: str, message: str)` with subclasses `NotFound`, `Forbidden`, `Conflict`, `RateLimited(retry_after: int)`, `QuotaExceeded(kind: str, resets_at: datetime)`, `SourceUnavailable(source: str)`; error body `{"error": {"code", "message", "request_id"}}`.
- Test fixtures: `db_session`, `client` (httpx `AsyncClient` on ASGI app, base_url `http://testserver`), `settings` (fake LLM, test DB `clintra_test` on `localhost:5433`).

- [ ] **Step 1:** Delete old code; create `pyproject.toml` (deps from Tech Stack; dev group: pytest, pytest-asyncio, respx, ruff, pip-audit) and `uv sync`.
- [ ] **Step 2:** `docker-compose.yml` with `db: pgvector/pgvector:pg17`, port `5433:5432`, user/db `clintra`, healthcheck; `docker compose up -d db`.
- [ ] **Step 3: Write failing tests** `test_health_ok` (GET `/api/health` → 200 `{"status":"ok","database":"ok"}`), `test_unknown_api_route_is_json_404` (GET `/api/nope` → 404, body has `error.code == "not_found"` and `error.request_id`), `test_response_has_request_id_header` (`X-Request-ID` present).
- [ ] **Step 4:** Implement config/db/logging/errors/main/health. JSON log formatter; request-id middleware sets contextvar + header; handlers map `AppError`, `RequestValidationError` (→ 422 `validation_error`), and unhandled `Exception` (→ 500 `internal_error`, logged with traceback, generic message).
- [ ] **Step 5:** `uv run pytest -q` → all pass; `uv run ruff check .` clean.
- [ ] **Step 6: Commit** `chore: replace hackathon code with new backend skeleton`

### Task 2: Data model and initial migration

**Files:**
- Create: `backend/app/models.py`, `backend/alembic.ini`, `backend/migrations/env.py`, `backend/migrations/versions/0001_initial.py`, `backend/tests/test_migrations.py`

**Interfaces:**
- Produces ORM models (exact table/column names):
  - `User` `users`: id (int pk), email (unique, lowercased), username (unique), full_name, password_hash, role (`user`|`admin`), created_at, last_login_at
  - `RefreshToken` `refresh_tokens`: id, user_id (fk cascade), token_hash (unique), expires_at, revoked_at, created_at
  - `ChatSession` `chat_sessions`: id (uuid pk), user_id (fk cascade), title, mode, created_at, updated_at, busy_until (timestamptz null; send lock)
  - `ChatMessage` `chat_messages`: id (uuid), session_id (fk cascade), role (`user`|`assistant`), content, mode, sources (jsonb list), meta (jsonb), created_at, search_vector (generated `tsvector` from content, GIN index)
  - `Document` `documents`: id (uuid), source (`pubmed`|`ctgov`|`upload`), external_id, title, authors (jsonb list), journal, year (int null), url, text, meta (jsonb), embedding (`vector(768)` null), owner_id (fk null, cascade), session_id (fk null, cascade), created_at; unique (source, external_id); HNSW index `vector_cosine_ops` on embedding
  - `DocumentChunk` `document_chunks`: id, document_id (fk cascade), chunk_index, text, embedding vector(768)
  - `QueryCache` `query_cache`: key (text pk, sha256), payload (jsonb), expires_at
  - `Counter` `counters`: key (text), window_start (timestamptz), count (int); pk (key, window_start)
  - `Workspace` `workspaces`: id, name, description, owner_id (fk cascade), created_at
  - `WorkspaceMember` `workspace_members`: workspace_id, user_id (both fk cascade, pk), role (`owner`|`member`), joined_at
  - `SharedItem` `shared_items`: id, workspace_id (fk cascade), shared_by (fk users cascade), snapshot (jsonb: question, answer, sources, mode), note, created_at
  - `Comment` `comments`: id, shared_item_id (fk cascade), user_id (fk cascade), content, created_at, updated_at
  - `IngestionRun` `ingestion_runs`: id, topic, trigger (`search`|`cli`), started_at, finished_at, status, stats (jsonb: fetched, valid, rejected, new, duplicates, embedded)

- [ ] **Step 1: Write failing test** `test_upgrade_head_on_empty_db`: creates a scratch database, runs `alembic upgrade head`, asserts `vector` extension exists and all 14 tables above exist; `downgrade base` leaves no tables.
- [ ] **Step 2:** Write models + migration (`CREATE EXTENSION IF NOT EXISTS vector` first). conftest builds the test schema with `alembic upgrade head` once per session and truncates tables between tests.
- [ ] **Step 3:** `uv run pytest -q` passes.
- [ ] **Step 4: Commit** `feat(db): add data model and initial migration`

### Task 3: Security primitives

**Files:**
- Create: `backend/app/security/{passwords,tokens,csrf,headers,ratelimit,deps}.py`, `backend/tests/test_security.py`

**Interfaces:**
- `hash_password(pw: str) -> str`, `verify_password(pw: str, hashed: str) -> bool` (Argon2id via pwdlib).
- `create_access_token(user_id: int, role: str) -> str` (HS256, `sub`, `role`, `exp` 15 min, `type="access"`); `decode_access_token(token: str) -> AccessClaims | None`.
- `new_refresh_token() -> tuple[str, str]` (raw, sha256 hex); `async issue_refresh(db, user) -> str`; `async rotate_refresh(db, raw) -> tuple[User, str] | None` (revokes old; reuse of a revoked token revokes all of that user's tokens).
- Cookies: `clintra_access` (path `/`), `clintra_refresh` (path `/api/auth`), both HttpOnly, SameSite=Lax, Secure=`settings.cookie_secure`; `clintra_csrf` (not HttpOnly, path `/`). `set_auth_cookies(response, access, refresh)`, `clear_auth_cookies(response)`.
- `CSRFMiddleware`: sets `clintra_csrf` (32-byte urlsafe) if missing; for POST/PUT/PATCH/DELETE under `/api/` requires header `X-CSRF-Token` == cookie (constant-time) and, when `Origin` is present, `Origin == settings.app_origin`; failure → 403 `csrf_failed`.
- `SecurityHeadersMiddleware`: CSP `default-src 'self'; img-src 'self' data: https://pubchem.ncbi.nlm.nih.gov https://cdn.rcsb.org; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; font-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'`, HSTS (only when cookie_secure), `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
- `client_ip(request) -> str` (nth-from-right of `X-Forwarded-For` when `trusted_proxy_hops > 0`, else `request.client.host`).
- `IPRateLimitMiddleware`: in-memory sliding window, 120/min/IP on `/api/*` → 429 `rate_limited` with `Retry-After`.
- `async hit(db, key: str, window: timedelta, limit: int) -> int` (Postgres upsert on `counters`, returns new count, raises `RateLimited` when > limit); `async peek(db, key, window) -> int`; `async refund(db, key, window) -> None`.
- `current_user` dependency (reads `clintra_access` cookie → `User`, else 401 `not_authenticated`); `require_admin`.

- [ ] **Step 1: Write failing tests:** `test_password_roundtrip_and_wrong_password`, `test_access_token_expired_rejected` (freeze time +16 min), `test_refresh_rotation_and_reuse_detection`, `test_csrf_blocks_post_without_header` (403), `test_csrf_blocks_foreign_origin`, `test_csrf_allows_matching_header`, `test_security_headers_present`, `test_client_ip_uses_trusted_hop` (`X-Forwarded-For: 6.6.6.6, 1.2.3.4` with hops=1 → `1.2.3.4`), `test_ip_rate_limit_returns_429`, `test_counter_hit_limit_and_refund`.
- [ ] **Step 2:** Implement modules; register middleware in `create_app` (order outermost→inner: request-id, security headers, IP limit, CSRF).
- [ ] **Step 3:** Tests pass.
- [ ] **Step 4: Commit** `feat(security): passwords, tokens, csrf, headers, rate limits`

### Task 4: Auth API

**Files:**
- Create: `backend/app/api/auth.py`, `backend/tests/test_auth.py`, `backend/tests/helpers.py` (`async signup(client, email=..., password=...) -> dict` that also sets CSRF header)

**Interfaces:**
- Routes (prefix `/api/auth`): `GET /csrf` → `{"csrf": token}`; `POST /register` {email, username (3–30, `^[a-zA-Z0-9_]+$`), password, full_name?} → 201 `UserOut` + cookies; `POST /login` {identifier (email or username), password} → `UserOut` + cookies; `POST /refresh` → 204 + rotated cookies; `POST /logout` → 204, revokes refresh, clears cookies; `GET /me` → `UserOut`; `POST /change-password` {current, new} → 204, revokes all refresh tokens, issues new cookies; `DELETE /me` {password} → 204, deletes user (cascades all data), clears cookies.
- `UserOut`: id, email, username, full_name, role, created_at.

- [ ] **Step 1: Write failing tests:** `test_register_sets_httponly_cookies`, `test_register_duplicate_email_conflict` (409 `email_taken`), `test_register_weak_password_422`, `test_signup_limited_per_ip` (4th from same IP in a day → 429), `test_login_by_email_and_username`, `test_login_wrong_password_generic_error` (401 `invalid_credentials`, same message for unknown user), `test_login_lockout_after_5_failures`, `test_me_requires_auth`, `test_refresh_rotates`, `test_logout_revokes_refresh`, `test_change_password_revokes_other_sessions`, `test_delete_account_removes_data` (user's sessions/messages/workspaces gone).
- [ ] **Step 2:** Implement router; emails lowercased; usernames case-insensitive unique.
- [ ] **Step 3:** Tests pass.
- [ ] **Step 4: Commit** `feat(auth): cookie-based auth with rotation and limits`

---

## Phase 1 — AI core

### Task 5: LLM layer

**Files:**
- Create: `backend/app/llm/{base,fake,gemini,prompts,factory}.py`, `backend/tests/test_llm_fake.py`

**Interfaces:**
- `class LLMClient(Protocol)`: `async generate_json(system: str, prompt: str, schema: type[T], *, fast: bool = True) -> T`; `stream_text(system: str, prompt: str, *, fast: bool = False) -> AsyncIterator[str]`; `async embed(texts: list[str], *, kind: Literal["query","document"]) -> list[list[float]]` (768-dim, L2-normalized, batches of 100); `async describe_image(data: bytes, mime: str, prompt: str) -> str`.
- Exceptions: `LLMRateLimited`, `LLMUnavailable`.
- `get_llm(settings) -> LLMClient` (factory, cached).
- `Plan` (pydantic): `intent: Literal["smalltalk","research","hypothesis","data"]`, `corrected_query: str`, `pubmed_query: str`, `trials_query: str`, `compounds: list[str]`, `targets: list[str]`, `diseases: list[str]`.
- `HypothesisSet` (pydantic): `hypotheses: list[Hypothesis]` (3–5); `Hypothesis`: title, rationale, citations (list[int]), confidence (`low|medium|high`), confidence_reason, experiment.
- `prompts.py` (ANSWER_SYSTEM must: cite only given source numbers, say when evidence is thin/conflicting, end with a one-paragraph **Evidence strength** note (study types, recency, gaps), and never give medical advice): `PLANNER_SYSTEM`, `ANSWER_SYSTEM`, `HYPOTHESIS_SYSTEM`, `DATA_SYSTEM`, `SMALLTALK_SYSTEM`, `TITLE_SYSTEM`, `render_sources(sources: list[SourceRef]) -> str` (numbered `<source id="n">…</source>` blocks).
- Fake: embeddings = hashed bag-of-words → 768 dims normalized (same text → same vector; shared words → higher cosine); plan = heuristics (greeting words → smalltalk; otherwise mode hint; queries = input); stream = deterministic text citing `[1]` and `[2]` when sources exist, else "No sources were retrieved…"; `FakeLLM.fail_next: Literal["rate_limit","unavailable"] | None` for tests.
- Gemini: `google-genai` async client; JSON via `response_mime_type="application/json"` + `response_schema`; maps 429 → `LLMRateLimited`, other API errors → `LLMUnavailable`; embedding `task_type` `RETRIEVAL_QUERY`/`RETRIEVAL_DOCUMENT`, `output_dimensionality=768`, normalize.

- [ ] **Step 1: Write failing tests:** `test_fake_embeddings_deterministic_and_normalized`, `test_fake_similar_texts_rank_higher`, `test_fake_plan_detects_greeting`, `test_fake_stream_cites_sources`, `test_render_sources_numbering`.
- [ ] **Step 2:** Implement. Gemini adapter has no unit test; it is exercised by `cli llm-smoke` (Task 16) with the real key.
- [ ] **Step 3:** Tests pass.
- [ ] **Step 4: Commit** `feat(llm): provider interface with gemini and fake clients`

### Task 6: Literature connectors

**Files:**
- Create: `backend/app/connectors/{http,pubmed,trials}.py`, `backend/tests/fixtures/{esearch.json,efetch.xml,ctgov_studies.json}`, `backend/tests/test_connectors_literature.py`

**Interfaces:**
- `http.py`: `get_http() -> httpx.AsyncClient` (shared, 8 s timeout, UA `Clintra/2.0`); `async request_json(method, url, *, source: str, **kw) -> Any` and `request_text(...) -> str` with 2 retries (backoff 0.5 s, 1.5 s) on timeouts/5xx/429, raising `SourceUnavailable(source)`; `HostLimiter` (pubmed: 9 req/s with key else 3; others 5 req/s).
- `Paper` (dataclass): pmid, title, abstract, authors (list[str], max 10), journal, year, doi, url (`https://pubmed.ncbi.nlm.nih.gov/{pmid}/`), publication_types (list[str]).
- `Trial`: nct_id, title, status, phase, conditions, interventions, summary, start_date, url (`https://clinicaltrials.gov/study/{nct_id}`).
- `async pubmed.search(query: str, retmax: int = 25) -> list[str]`; `async pubmed.fetch(pmids: list[str]) -> list[Paper]` (defusedxml parse; structured abstracts joined with labels); `async pubmed.count(query: str, year: int) -> int`. All add `api_key`, `tool=clintra`, `email` params when set.
- `async trials.search(query: str, page_size: int = 10) -> list[Trial]` (v2 `/studies`, `query.term`, `fields` limited to needed modules).

- [ ] **Step 1: Record fixtures** by calling the real APIs once (`metformin cancer`) and saving trimmed responses.
- [ ] **Step 2: Write failing tests (respx):** `test_pubmed_search_returns_ids`, `test_pubmed_fetch_parses_structured_abstract`, `test_pubmed_sends_tool_email_key`, `test_pubmed_5xx_retries_then_source_unavailable`, `test_pubmed_empty_result_is_empty_list`, `test_trials_search_parses_studies`, `test_trials_timeout_source_unavailable`, `test_no_fallback_data_anywhere` (grep-style test: connectors return [] or raise, never synthetic records).
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Tests pass.
- [ ] **Step 5: Commit** `feat(connectors): async pubmed and clinicaltrials.gov clients`

### Task 7: Ingestion and ranking

**Files:**
- Create: `backend/app/services/{ingestion,ranking}.py`, `backend/tests/test_ingestion.py`

**Interfaces:**
- `validate_paper(p: Paper) -> str | None` (reason when invalid: missing title, non-digit pmid, year outside 1800..now+1); `validate_trial(t: Trial) -> str | None` (NCT regex).
- `async ingest(db, llm, papers: list[Paper], trials: list[Trial], *, topic: str, trigger: str) -> IngestResult(documents: list[Document], stats: dict)`: validate → dedupe by (source, external_id) and DOI → upsert → embed only rows with null embedding (text = title + abstract/summary, truncated 2,000 chars) → write `IngestionRun`.
- `async rank_documents(db, query_vec: list[float], doc_ids: list[UUID], source: str, k: int) -> list[Document]` (pgvector `cosine_distance` order).
- `async rank_chunks(db, query_vec, session_id: UUID, k: int) -> list[DocumentChunk]`.
- `SourceRef` (pydantic, used in SSE and persisted): n (int), kind (`paper|trial|file`), id (str), title, url (str|None), year, journal|status, snippet (≤ 400 chars), authors (list[str] ≤ 3).

- [ ] **Step 1: Write failing tests:** `test_ingest_rejects_invalid_and_counts`, `test_ingest_dedupes_existing_and_skips_reembedding` (second ingest makes 0 embed calls), `test_ingest_records_run_stats`, `test_rank_documents_orders_by_similarity`.
- [ ] **Step 2:** Implement.
- [ ] **Step 3:** Tests pass.
- [ ] **Step 4: Commit** `feat(ingest): validate, dedupe, embed and rank documents`

### Task 8: AI quotas and usage endpoint

**Files:**
- Create: `backend/app/services/quotas.py`, `backend/app/api/usage.py`, `backend/tests/test_quotas.py`

**Interfaces:**
- `async consume_ai(db, user: User) -> QuotaTicket`: per-user key `ai:user:{id}` daily window (UTC day) limit `ai_per_user_daily`; global key `ai:global` limit `global_daily_ai_limit`, where non-admins are refused once global count ≥ `global_daily_ai_limit - admin_reserved_ai`; raises `QuotaExceeded(kind="user"|"global", resets_at=next UTC midnight)`. Admins have no per-user limit.
- `async refund_ai(db, ticket: QuotaTicket) -> None`.
- `GET /api/me/usage` → `{used, limit, global_remaining_pct, resets_at}`.

- [ ] **Step 1: Write failing tests:** `test_user_quota_exhausts_at_limit`, `test_global_cap_blocks_users_but_not_admin_reserve`, `test_refund_restores_unit`, `test_usage_endpoint_shape`.
- [ ] **Step 2:** Implement. **Step 3:** Pass. **Step 4: Commit** `feat(quota): per-user and global daily AI budgets`

### Task 9: Chat sessions and research pipeline (SSE)

**Files:**
- Create: `backend/app/services/{retrieval,pipeline,citations}.py`, `backend/app/api/chat.py`, `backend/tests/test_chat_sessions.py`, `backend/tests/test_pipeline.py`

**Interfaces:**
- Routes (prefix `/api/chat`): `GET /sessions` (user's, newest first); `POST /sessions` {title?, mode?} → 201; `PATCH /sessions/{id}` {title}; `DELETE /sessions/{id}` → 204; `GET /sessions/{id}/messages`; `POST /sessions/{id}/messages` {content (1–2,000, stripped), mode: `research|hypothesis|data`} → `text/event-stream`. Another user's session → 404 (not 403).
- SSE event names and payloads (exact): `status` {stage: `planning|searching|ranking|writing|saving`, text}; `plan` {corrected_query, pubmed_query, trials_query, intent}; `sources` {sources: SourceRef[], failures: string[]}; `cards` {compounds: CompoundCard[], proteins: ProteinCard[]} (Task 11); `hypotheses` {items: Hypothesis[]} (Task 10); `token` {text}; `done` {message_id, user_message_id, title?, timings_ms}; `error` {code: `capacity|quota|sources_unavailable|internal`, message}.
- `async run_message(db, llm, user, session, content, mode) -> AsyncIterator[Event]`: lock session (`busy_until = now()+120s` via conditional UPDATE; else 409 `session_busy` before streaming starts) → consume quota → smalltalk fast path (local regex for greetings/thanks skips planner) → plan → `retrieve()` → `sources` → stream answer (on `LLMRateLimited` retry once with `fast=True`; on second failure emit `error capacity` and refund) → `clean_citations` → persist both messages (assistant `sources`, `meta` = plan, failures, invalid_citations, timings) → auto-title on first message (fast model, ≤ 60 chars; fallback: first 60 chars of question) → `done` → release lock (always, in `finally`).
- `async retrieve(db, llm, plan, session_id) -> Retrieval(papers: list[SourceRef], trials: list[SourceRef], chunks: list[SourceRef], failures: list[str])`: parallel pubmed + trials (+ file chunks); query cache by sha256 of normalized query; ingest; rank; number sources 1..n papers first, then trials, then chunks.
- `clean_citations(text: str, n_sources: int) -> tuple[str, list[int]]` removes `[k]` where k ∉ 1..n (also inside `[1, 7]` lists).
- Prior turns: last 6 messages of the session passed as conversation context (truncated 1,500 chars each).

- [ ] **Step 1: Write failing tests (fake LLM, respx-mocked connectors):** `test_session_crud`, `test_other_users_session_404` (GET/PATCH/DELETE/messages/stream), `test_question_validation` (empty, whitespace, 2,001 chars → 422), `test_stream_event_order` (status… plan, sources, token+, done), `test_messages_persisted_with_sources`, `test_smalltalk_skips_retrieval` (no connector calls), `test_pubmed_down_reports_failure_and_uses_trials`, `test_all_sources_down_no_fake_citations` (error `sources_unavailable` or answer with zero citations; `sources` empty), `test_zero_results_answers_honestly`, `test_invalid_citations_removed`, `test_concurrent_send_rejected`, `test_rate_limited_llm_falls_back_then_refunds`, `test_quota_exhausted_returns_error_event`, `test_first_message_sets_title`, `test_non_english_question_streams`.
- [ ] **Step 2:** Implement (SSE via `StreamingResponse`, `Cache-Control: no-cache`, `X-Accel-Buffering: no`; heartbeat comment every 15 s).
- [ ] **Step 3:** Tests pass.
- [ ] **Step 4: Commit** `feat(chat): streamed research answers with real citations`

---

## Phase 2 — Features

### Task 10: Hypothesis mode

**Files:** Modify `backend/app/services/pipeline.py`; Test `backend/tests/test_hypothesis.py`

**Interfaces:** mode `hypothesis` → after `sources`, `generate_json(HYPOTHESIS_SYSTEM, …, HypothesisSet, fast=False)`; citations filtered to valid numbers; emits `hypotheses` event, then streams a short markdown summary as `token`s; persists `meta.hypotheses`.

- [ ] **Step 1: Failing tests:** `test_hypothesis_event_has_3_to_5_items`, `test_hypothesis_invalid_citations_filtered`, `test_hypothesis_persisted_in_meta`.
- [ ] **Step 2:** Implement. **Step 3:** Pass. **Step 4: Commit** `feat(chat): structured hypothesis mode`

### Task 11: Data mode and molecule endpoints

**Files:**
- Create: `backend/app/connectors/{pubchem,pdb,alphafold,uniprot}.py`, `backend/app/api/molecules.py`, fixtures (`pubchem_*.json`, `rcsb_search.json`, `rcsb_graphql.json`, `alphafold.json`, `uniprot.json`), `backend/tests/test_molecules.py`

**Interfaces:**
- Validators: `CID_RE = ^\d{1,10}$`, `PDB_RE = ^[0-9][A-Za-z0-9]{3}$`, `UNIPROT_RE = ^([OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9]([A-Z][A-Z0-9]{2}[0-9]){1,2})$`, names ≤ 100 chars.
- `CompoundCard`: cid, name, iupac_name, formula, molecular_weight, smiles, inchikey, xlogp, tpsa, hbd, hba, synonyms (≤ 8), image_url (`https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/cid/{cid}/PNG`), pubchem_url, downloads {sdf_2d, sdf_3d, json} (PubChem URLs).
- `ProteinCard`: query, uniprot (accession|None), structures: [{pdb_id, title, method, resolution, organism, url, download_pdb, download_cif}] (≤ 5), alphafold {pdb_url, cif_url, plddt}|None.
- `async pubchem.compound(name_or_cid) -> CompoundCard | None` (properties request includes `SMILES,ConnectivitySMILES`; accept either key). `async pdb.search(text) -> list[dict]` (RCSB full-text search + GraphQL details). `async uniprot.accession(gene_or_name) -> str | None` (human first). `async alphafold.model(accession) -> dict | None`.
- Pipeline data mode: plan entities → cards (≤ 3 compounds, ≤ 2 proteins) → `cards` event → short streamed explanation citing nothing it didn't retrieve.
- Routes: `GET /api/molecules/resolve?q=` → `{compounds: CompoundCard[], proteins: ProteinCard[]}`; `GET /api/molecules/structure?source=pubchem|pdb|alphafold&id=` → structure text (`chemical/x-mdl-sdfile` or `chemical/x-pdb`), `Cache-Control: public, max-age=86400`; invalid id → 422; upstream 404 → 404 `not_found`.

- [ ] **Step 1: Record fixtures** (aspirin CID 2244, EGFR / PDB 1M17, UniProt P00533).
- [ ] **Step 2: Failing tests:** `test_compound_card_from_name`, `test_unknown_compound_returns_none`, `test_protein_card_with_alphafold`, `test_structure_proxy_validates_ids` (`../etc`, `1M17;`, 11-digit CID → 422), `test_structure_proxy_pdb`, `test_data_mode_emits_cards_event`.
- [ ] **Step 3:** Implement. **Step 4:** Pass. **Step 5: Commit** `feat(data): compound and protein cards, structure proxy`

### Task 12: File analysis

**Files:** Create `backend/app/services/files.py`, `backend/app/api/files.py`, fixtures (`sample.pdf`, `sample.docx`, `sample.png`, `fake.pdf` = PNG bytes renamed), Test `backend/tests/test_files.py`

**Interfaces:**
- `POST /api/chat/sessions/{id}/files` (multipart `file`) → 201 `{document_id, title, kind: pdf|docx|text|image, pages, chunks}`; `GET /api/chat/sessions/{id}/files`; `DELETE /api/chat/sessions/{id}/files/{document_id}`.
- `detect_kind(data: bytes, filename: str) -> str` (magic bytes via `filetype`; text only if UTF-8 decodable and `.txt/.md`); reject others → 415 `unsupported_file`; > 10 MB → 413; PDF > 50 pages → 422 `too_many_pages`; PDF with no extractable text → 422 `no_text`.
- `chunk_text(text: str, size: int = 1200, overlap: int = 150) -> list[str]` (paragraph-aware).
- Images: `describe_image` (consumes 1 AI unit) → description stored as the single chunk.
- Retrieval (Task 9) includes `rank_chunks` for sessions with files; file sources have kind `file`, title = filename, snippet = chunk.

- [ ] **Step 1: Failing tests:** `test_upload_pdf_creates_chunks`, `test_upload_docx`, `test_upload_spoofed_extension_rejected`, `test_upload_too_large_413`, `test_upload_other_users_session_404`, `test_chunks_used_as_sources_in_followup`, `test_image_upload_describes`.
- [ ] **Step 2:** Implement (stream upload into memory with a hard cap; never write to disk). **Step 3:** Pass. **Step 4: Commit** `feat(files): upload, extract, and chat with documents`

### Task 13: Message search, export and import

**Files:** Create `backend/app/services/{search,exporters}.py`, `backend/app/api/export.py`; Test `backend/tests/test_export.py`, `backend/tests/test_search.py`

**Interfaces:**
- `GET /api/chat/search?q=` (2–200 chars) → `[{session_id, session_title, message_id, role, snippet (ts_headline), created_at}]` ≤ 30, user-scoped.
- `GET /api/chat/sessions/{id}/export?format=md|json|pdf` → attachment `clintra-{slug}-{date}.{ext}`; JSON schema `{"clintra_export": 1, "title", "exported_at", "messages": [{role, content, mode, sources, created_at}]}`.
- `GET /api/chat/sessions/{id}/citations?format=bibtex|ris|csv` → unique sources across the session.
- `POST /api/chat/import` (multipart JSON ≤ 2 MB, schema-validated, ≤ 500 messages, each content ≤ 20,000) → 201 new session.
- PDF via fpdf2 with bundled DejaVu font (Unicode).

- [ ] **Step 1: Failing tests:** `test_search_finds_own_messages_only`, `test_export_markdown_contains_citations`, `test_export_pdf_is_pdf` (starts `%PDF`), `test_citations_bibtex_and_ris`, `test_import_roundtrip`, `test_import_rejects_bad_schema_and_oversize`.
- [ ] **Step 2:** Implement. **Step 3:** Pass. **Step 4: Commit** `feat(chat): search, export and import`

### Task 14: Workspaces, sharing and comments

**Files:** Create `backend/app/api/workspaces.py`; Test `backend/tests/test_workspaces.py`

**Interfaces:**
- `GET/POST /api/workspaces`; `GET/PATCH/DELETE /api/workspaces/{id}` (PATCH/DELETE owner only); `GET /api/workspaces/{id}/members`; `POST /api/workspaces/{id}/members` {email} (owner only; unknown email → 404 `user_not_found`; already member → 409); `DELETE /api/workspaces/{id}/members/{user_id}` (owner removes anyone but self; member removes self = leave); `GET /api/workspaces/{id}/items`; `POST /api/workspaces/{id}/items` {message_id, note ≤ 500} (message must be an assistant message in the caller's own session; snapshot includes the preceding user question); `DELETE /api/workspaces/{id}/items/{item_id}` (sharer or owner); `GET/POST /api/workspaces/{id}/items/{item_id}/comments`; `PATCH/DELETE /api/comments/{id}` (author; owner may delete).
- Shared dependency `async workspace_for(db, user, workspace_id, *, owner: bool = False) -> Workspace` (non-member → 404).

- [ ] **Step 1: Failing tests:** `test_create_and_list_workspaces`, `test_invite_by_email_and_member_sees_workspace`, `test_non_member_gets_404_everywhere` (parametrized over every route), `test_member_cannot_rename_or_delete`, `test_share_requires_own_assistant_message`, `test_comment_edit_delete_permissions`, `test_leave_workspace`, `test_owner_delete_cascades`.
- [ ] **Step 2:** Implement. **Step 3:** Pass. **Step 4: Commit** `feat(workspaces): teams, shared answers and comments`

### Task 15: Research trends and knowledge graph

**Files:** Create `backend/app/connectors/pubtator.py`, `backend/app/services/{trends,graph}.py`, `backend/app/api/{trends,graph}.py`, fixtures (`pubtator.json`); Test `backend/tests/test_trends_graph.py`

**Interfaces:**
- `GET /api/trends?q=` (PubMed query ≤ 500) → `{query, years: [{year, count}]}` for the last 15 complete+current years, cached 24 h in `query_cache`; per-user limit 30/hour.
- `GET /api/graph?pmids=1,2,…` (1–20 digit IDs) → `{nodes: [{id, label, type: Gene|Chemical|Disease|Variant|Species, count}], edges: [{source, target, weight, pmids}]}`; node id = `{type}:{identifier or lowercased text}`; drop Species unless < 3 other nodes; keep top 40 nodes by count, edges between kept nodes only.

- [ ] **Step 1: Failing tests:** `test_trends_counts_per_year` (respx: 15 esearch calls), `test_trends_cached`, `test_graph_builds_cooccurrence`, `test_graph_validates_pmids`, `test_pubtator_down_source_unavailable`.
- [ ] **Step 2:** Implement. **Step 3:** Pass. **Step 4: Commit** `feat(insights): publication trends and entity graph`

### Task 16: Library search, admin and CLI

**Files:** Create `backend/app/api/{library,admin}.py`, `backend/app/cli.py`; Test `backend/tests/test_library_admin.py`

**Interfaces:**
- `GET /api/library/search?q=&source=all|pubmed|ctgov|files` → `[{kind, id, title, url, year, snippet, score}]` ≤ 20 (papers/trials global; files only the caller's); per-user limit 60/hour (embedding calls, not AI quota).
- `GET /api/admin/stats` (admin) → `{documents_by_source, embedded, users, sessions, messages_today, ai_used_today, global_limit, recent_runs: IngestionRun[10]}`.
- CLI (`uv run python -m app.cli …`): `ingest "<topic>" [--max 100]`, `make-admin <email>`, `list-models` (Gemini models available to key, filtered to generateContent/embedContent), `llm-smoke` (one plan + one embed + one short stream).

- [ ] **Step 1: Failing tests:** `test_library_returns_ranked_docs`, `test_library_files_scoped_to_owner`, `test_admin_stats_requires_admin` (user → 403), `test_cli_make_admin`, `test_cli_ingest_records_run`.
- [ ] **Step 2:** Implement. **Step 3:** Pass. **Step 4: Commit** `feat: library search, admin stats and cli`

---

## Phase 3 — Frontend

### Task 17: Frontend foundation and pixel kit

**Files:** Create `frontend/` per File Structure (package.json, vite.config.ts with `/api` proxy → `http://localhost:8000`, tsconfig, index.html, `src/main.tsx`, `src/App.tsx`, `src/styles/*`, `src/lib/{api,sse,types}.ts`, `src/components/pixel/*`, `src/components/{ThemeToggle,OfflineBanner}.tsx`), tests `src/lib/api.test.ts`, `src/lib/sse.test.ts`, `src/components/pixel/Button.test.tsx`

**Interfaces:**
- `api<T>(path: string, init?: RequestInit & {json?: unknown}) -> Promise<T>`: `credentials: "same-origin"`, adds `X-CSRF-Token` from cookie (fetching `/api/auth/csrf` if absent) on unsafe methods; on 401 `not_authenticated` calls `/api/auth/refresh` once (shared in-flight promise) then replays; throws `ApiError {status, code, message, requestId}`.
- `streamSSE(path: string, body: unknown, onEvent: (e: {event: string, data: any}) => void, signal?: AbortSignal) -> Promise<void>` (fetch + ReadableStream parser; handles chunk boundaries, comments, multi-line `data:`).
- `types.ts` mirrors backend schemas: `User`, `ChatSession`, `ChatMessage`, `SourceRef`, `CompoundCard`, `ProteinCard`, `Hypothesis`, `Workspace`, `SharedItem`, `Comment`, `Usage`, SSE event union.
- Tokens (`tokens.css`) exactly the spec §8 palette for `[data-theme=light]` and `[data-theme=dark]`; fonts self-hosted via `@fontsource` (pixel display, pixel mono, Inter Tight body).
- Pixel kit props: `Button {variant: "solid"|"sun"|"ghost"|"danger", size: "sm"|"md"|"lg"}` (hard shadow, pressed state translates 4px), `Panel {title?, tone?}`, `Tabs`, `Badge {tone}`, `Input`/`Textarea`, `Modal` (focus trap, Esc), `Toast` provider, `Marquee {items: string[]}`, `ProgressBar {stage}` (8 segments, `steps()` fill), `Mascot {state: "idle"|"thinking"|"found"|"error"}` (SVG pixel sprite, crispEdges), `Icon {name}` (16×16 sprite set: flask, molecule, dna, search, upload, send, plus, trash, share, download, chart, graph, users, cog, sun, moon, close, menu, chevron, logout, book, spark).
- `prefers-reduced-motion` disables marquee/float/dissolve.

- [ ] **Step 1:** Scaffold Vite React TS; install deps; Tailwind v4 via `@tailwindcss/vite`.
- [ ] **Step 2: Failing tests:** `sse.test.ts › parses events split across chunks`, `› ignores comments/heartbeats`; `api.test.ts › sends csrf header on POST`, `› refreshes once for parallel 401s`, `› throws ApiError with code`; `Button.test.tsx › renders and fires onClick`.
- [ ] **Step 3:** Implement lib + kit + a `/kit` dev-only route showing every component in both themes.
- [ ] **Step 4:** `npm run test`, `npm run typecheck`, `npm run lint`, `npm run build` all pass.
- [ ] **Step 5: Commit** `feat(web): frontend foundation and pixel component kit`

### Task 18: Landing, about, auth, settings, 404

**Files:** `src/features/landing/{Landing,About}.tsx`, `src/features/auth/{AuthProvider,Login,Signup,RequireAuth}.tsx`, `src/features/settings/Settings.tsx`, `src/features/NotFound.tsx`, `src/components/{AppShell,ProfileMenu}.tsx`; tests `src/features/auth/Login.test.tsx`

**Interfaces:**
- `useAuth() -> {user, status: "loading"|"in"|"out", login(identifier, pw), signup(data), logout()}` (TanStack Query `["me"]`).
- Landing: huge pixel title, marquee band (PubMed · ClinicalTrials.gov · PubChem · RCSB PDB · AlphaFold · PubTator), three feature cartridges (Research / Hypothesis / Data), how-it-works strip (plan → search → rank → write), floating pixel sprites, CTA → `/signup` or `/app`; "not medical advice" footer.
- About: how Clintra works, data sources and their terms, privacy (inputs go to Google Gemini's free tier, which may use them to improve Google products; uploaded files are not stored, only extracted text), credits.
- Settings: profile, `Usage` meter (`/api/me/usage`), change password, delete account (type-to-confirm), theme.
- 404: "GAME OVER — PRESS START" button → `/`.

- [ ] **Step 1: Failing tests:** `Login.test.tsx › shows generic error on 401`, `› redirects to /app on success`.
- [ ] **Step 2:** Implement. **Step 3:** Tests/typecheck/build pass; manual check in browser with backend running (fake LLM). **Step 4: Commit** `feat(web): landing, auth and settings`

### Task 19: Chat experience

**Files:** `src/features/chat/{ChatPage,Sidebar,ModeSwitch,Composer,MessageList,MessageItem,StreamStatus,EvidencePanel,SourceCard,HypothesisCards,useChatStream}.tsx`, `src/components/Markdown.tsx`; tests `src/features/chat/useChatStream.test.ts`, `src/components/Markdown.test.tsx`

**Interfaces:**
- `useChatStream(sessionId) -> {send(content, mode), abort(), streaming: boolean, stage, partial: string, sources, cards, hypotheses, error}`; on `done` invalidates `["messages", id]` and `["sessions"]`.
- `Markdown {text, onCite(n)}`: react-markdown + remark-gfm, no raw HTML, `[n]` rendered as `CiteChip` buttons; links http(s) only with `rel="noopener noreferrer" target="_blank"`.
- Layout per spec §8 (sidebar · conversation · Evidence panel with tabs Sources/Trends/Graph; mobile drawer + bottom sheet). Clicking a cite chip scrolls/highlights the source card. Errors: `capacity` and `quota` show a pixel "OUT OF COINS" panel with reset time; `sources_unavailable` shows which sources failed.
- Under each assistant answer, a `Searched PubMed for: …` chip from the `plan` event / `meta.plan` (query enhancement made visible).
- Sidebar: new chat, list, rename inline, delete with confirm, message search (⌘K / Ctrl+K) using `/api/chat/search`.
- Composer: Enter sends, Shift+Enter newline, 2,000-char counter, upload button (Task 12 endpoint) with chips for attached files, disabled while streaming.

- [ ] **Step 1: Failing tests:** `useChatStream.test.ts › accumulates tokens and finalizes on done`, `› surfaces error event`; `Markdown.test.tsx › renders cite chips`, `› strips raw html`, `› blocks javascript: links`.
- [ ] **Step 2:** Implement. **Step 3:** Tests pass; manual end-to-end check with fake LLM (ask, stream, sources, cite click, rename, delete, upload). **Step 4: Commit** `feat(web): streaming research chat with evidence panel`

### Task 20: Insights, data cards, export/import UI

**Files:** `src/features/chat/{TrendsTab,GraphTab,CompoundCard,ProteinCard,ExportMenu,ImportButton}.tsx`; test `src/features/chat/GraphTab.test.tsx`

**Interfaces:**
- Trends: `GET /api/trends?q={plan.pubmed_query}` → pixel bar chart (SVG, crispEdges, value labels, hover tooltip).
- Graph: `GET /api/graph?pmids=` (paper sources of the selected answer) → d3-force simulation on canvas/SVG, square pixel nodes colored by type, legend, click node → list of papers.
- Data cards render `cards` event / stored `meta.cards`: properties table, 2D image, download buttons, "Open in 3D" → `/molecules/{source}/{id}`.
- Export menu (md/json/pdf + bibtex/ris/csv via download links); Import button (JSON file → `/api/chat/import` → navigate to new session).

- [ ] **Step 1: Failing test:** `GraphTab.test.tsx › renders nodes and legend from API data`.
- [ ] **Step 2:** Implement. **Step 3:** Pass + manual check. **Step 4: Commit** `feat(web): trends, graph, data cards and export`

### Task 21: Molecule viewer

**Files:** `src/features/molecules/{MoleculesPage,Viewer3D,MoleculeSearch}.tsx`

**Interfaces:**
- Routes `/molecules` (search: `/api/molecules/resolve?q=`) and `/molecules/:source/:id` (loads `/api/molecules/structure`).
- `Viewer3D {source: "pubchem"|"pdb"|"alphafold", id: string}`: 3dmol `createViewer`; styles stick / ball-and-stick / sphere / cartoon (cartoon only for pdb/alphafold); spin toggle; reset; screenshot (PNG download); hover atom label; **Retro** toggle renders the canvas at 1/4 resolution with `image-rendering: pixelated`. Loading and error states use the pixel kit; 3dmol is lazy-loaded (`import()`), so it is not in the main bundle.

- [ ] **Step 1:** Implement. **Step 2:** Manual check: aspirin (pubchem 2244), 1M17 (pdb), P00533 (alphafold); typecheck/build pass; main bundle excludes 3dmol (check `dist` chunk names). **Step 3: Commit** `feat(web): 3d molecule viewer`

### Task 22: Library, workspaces, admin UI

**Files:** `src/features/library/LibraryPage.tsx`, `src/features/workspaces/{WorkspacesPage,WorkspacePage,ShareDialog,CommentThread}.tsx`, `src/features/admin/AdminPage.tsx`; test `src/features/workspaces/CommentThread.test.tsx`

**Interfaces:**
- Library: search box + source filter → result cards (paper/trial/file) with score bar.
- Workspaces: list/create; detail with members (invite by email, remove/leave), shared items (question, answer rendered via `Markdown`, sources, note), comment threads (add/edit/delete per permissions). Share dialog opened from each assistant message in chat (pick workspace + note).
- Admin (role admin only, route guarded): stats tiles (pixel numbers), documents-by-source bars, recent ingestion runs table.

- [ ] **Step 1: Failing test:** `CommentThread.test.tsx › shows edit/delete only for own comments`.
- [ ] **Step 2:** Implement. **Step 3:** Pass + manual check with two users. **Step 4: Commit** `feat(web): library, workspaces and admin`

---

## Phase 4 — Ship

### Task 23: Production image and end-to-end smoke

**Files:** Create `Dockerfile` (root), modify `backend/app/main.py` (serve `static/` with SPA fallback for non-`/api` GETs, long cache for hashed assets, no-cache for `index.html`), `docker-compose.yml` (add backend + frontend dev services), `frontend/playwright.config.ts`, `frontend/e2e/smoke.spec.ts`

**Interfaces:**
- Image: stage 1 `node:24-alpine` builds SPA; stage 2 `python:3.12-slim` + uv, copies `backend/` and SPA into `app/static`, runs as non-root `app`, `CMD uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080} --proxy-headers`.
- Smoke: against `docker compose` stack with `LLM_PROVIDER=fake` and mocked-free real connectors disabled via `CONNECTORS_OFFLINE=1` (serves recorded fixtures) — sign up → ask "metformin cancer" → see streamed answer + ≥1 source → click cite → open `/molecules/pubchem/2244` → canvas visible.

- [ ] **Step 1:** Add `CONNECTORS_OFFLINE` fixture mode to `connectors/http.py` (test/demo only; refuses to start when `APP_ENV=production`). Unit test `test_offline_mode_refused_in_production`.
- [ ] **Step 2:** Dockerfile + static serving; test `test_spa_fallback_serves_index` and `test_api_404_not_swallowed_by_spa`.
- [ ] **Step 3:** Build image; run; Playwright smoke passes.
- [ ] **Step 4: Commit** `build: production image and e2e smoke test`

### Task 24: CI, secret scanning, dependency hygiene

**Files:** `.github/workflows/ci.yml`, `.github/dependabot.yml`, `.gitleaks.toml`, `.pre-commit-config.yaml`

- [ ] **Step 1:** CI jobs: `backend` (uv sync, ruff, pytest with `pgvector/pgvector:pg17` service), `frontend` (npm ci, lint, typecheck, vitest, build), `security` (gitleaks on the diff; allowlist the known-revoked historical keys by commit so history doesn't fail every run; `pip-audit`; `npm audit --audit-level=high`), `docker` (build image).
- [ ] **Step 2:** Dependabot weekly for pip/npm/github-actions/docker.
- [ ] **Step 3:** Push branch; CI green.
- [ ] **Step 4: Commit** `ci: tests, builds and secret scanning`

### Task 25: Docs and deploy

**Files:** `README.md` (rewrite), `docs/DEPLOY.md`, `deploy/cloudrun.sh`, `.env.example`

- [ ] **Step 1:** README: what it is (one paragraph, no hype), screenshots/GIF, features list (spec §5), architecture diagram (pipeline + deployment), local quickstart (`docker compose up`, fake LLM works without keys), env vars table, security section, data sources & licenses, "not medical advice", credits exactly as spec §12.
- [ ] **Step 2:** `deploy/cloudrun.sh`: build with Cloud Build, push to Artifact Registry, create/update secrets in Secret Manager, run migrations as a Cloud Run job, deploy service (`--region asia-south1 --min-instances 0 --max-instances 3 --set-secrets …`), print URL. `docs/DEPLOY.md` walks through Neon + GCP setup and warm-up before a demo.
- [ ] **Step 3:** With owner's keys: run migrations against Neon, `cli list-models` to set model IDs, `cli llm-smoke`, `cli ingest` demo topics, `cli make-admin` owner, deploy, verify live: signup, research answer, hypothesis, data, upload, 3D, workspace, export.
- [ ] **Step 4: Commit** `docs: readme and cloud run deployment`

### Task 26: Final review and merge

- [ ] **Step 1:** Whole-branch review (fresh reviewer on most capable model) against spec + Review Focus; fix findings.
- [ ] **Step 2:** All suites green; merge `rebuild` → `main` (fast-forward or merge commit); push.
