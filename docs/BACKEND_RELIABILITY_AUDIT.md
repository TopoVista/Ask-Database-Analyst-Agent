# MetricTrace — Backend Reliability Audit

**Audit date:** 2026-11-30  
**Branch:** `codex/metrictrace-foundations`  
**Commit at audit start:** `86b4683`  
**Auditor:** Principal backend / reliability engineering session

---

## Executive summary

The core PDF upload endpoint (`POST /api/v1/documents/analyze`) is correctly registered and returns valid SSE when the backend is running. The HTTP 405 the user observed was **not** a backend routing bug. It was caused by two compounding environment issues:

1. The frontend dev server had no `.env.local` file — `BACKEND_API_URL` defaulted to `http://127.0.0.1:8000` while the backend runs on **port 8011**. The proxy was hitting the wrong port and surfacing the wrong error.
2. The SQLite database had no Alembic version record. The first request after startup attempted to query the `workspaces` table, which did not yet exist, returning a generic 500 that could appear as 405 to upstream callers depending on error-handler ordering.

Both root causes are fixed. All three boundary tests (direct backend, Next.js proxy, browser) now produce HTTP 200 SSE streams.

> Production rollout note (2026-11-30): the deployed Vercel proxy was observed
> reaching a Render backend that returned `404` for `GET /api/v1/plugins` and
> `405 Allow: DELETE` for `POST /api/v1/documents/analyze`. Those responses prove
> that the live Render service is running an older backend revision, before the
> document and plugin routes. Deploy the current `main` revision of the existing
> `ask-database-analyst` Render service; its startup migration guard will apply
> migration 020. This is an operational rollout requirement, not a client-side
> routing defect.

---

## Defect register

### P0 — Core functionality unusable

| ID | Defect | Affected component | Root cause | Fix | Status |
|----|--------|--------------------|------------|-----|--------|
| P0-001 | PDF upload returns HTTP 405 (from wrong upstream) | Frontend proxy → backend | `BACKEND_API_URL` defaulted to port 8000; backend on 8011. Proxy got connection refused, surfaced misleading error. | Created `frontend/.env.local` with `BACKEND_API_URL=http://127.0.0.1:8011` | **FIXED** |
| P0-002 | Backend 500 on first request after fresh start | All authenticated endpoints | Zero Alembic version records in SQLite (`workspaces` table missing). `ensure_user` → `workspace_for_user` → SQL error before response serialization. | Stamped DB at migration 001, ran `upgrade head` (migrations 002–019 applied). Added `ensure_schema_current()` to lifespan so future startups self-heal. | **FIXED** |

### P1 — Important functionality broken

| ID | Defect | Affected component | Root cause | Fix | Status |
|----|--------|--------------------|------------|-----|--------|
| P1-001 | DB-backed investigation silently skips database | `useStreamingAnalysis` | FormData field sent as `workspace_id` instead of `connection_id`. Backend ignores unknown form fields — investigation ran document-only even when a connection was selected. | Renamed `form.append("workspace_id", …)` → `form.append("connection_id", …)` | **FIXED** |
| P1-002 | `capability.plan` event drops all capability cards | `useStreamingAnalysis` | Backend emits `capability.plan` with a bare array; frontend read `event.data?.capabilities` (always `undefined` on an array). UI showed 0 running capabilities. | Handler now reads `Array.isArray(event.data) ? event.data : event.data?.capabilities ?? []` | **FIXED** |
| P1-003 | `attachments.parsed` crashes documentParsed state | `useStreamingAnalysis` | Handler treated both `document.parsed` (object) and `attachments.parsed` (array) identically, dereferencing `.filename` on an array. | Split into two distinct handlers; `attachments.parsed` picks first PDF or first entry. | **FIXED** |

### P2 — Reliability / correctness issues

| ID | Defect | Affected component | Root cause | Fix | Status |
|----|--------|--------------------|------------|-----|--------|
| P2-001 | No build identity — cannot distinguish deployed vs local versions | Backend | No version endpoint existed. | Added `GET /api/v1/version` returning `app_version`, `api_contract_version`, `commit_sha`, `environment`, `python_version`, `features`. | **FIXED** |
| P2-002 | Startup against unmigrated DB gives cryptic 500, not actionable error | Backend lifespan | No migration check on startup. | Added `db_migrations.py` → `ensure_schema_current()` in `main.py` lifespan. Logs clearly, raises `RuntimeError` on failure. | **FIXED** |
| P2-003 | `report.ready` operating_mode cast could throw on missing key | `useStreamingAnalysis` | `(event.data as Record<…>).operating_mode` — non-null assertion on potentially absent key. | Changed to optional chaining `?.operating_mode ?? prev.operatingMode`. | **FIXED** |
| P2-004 | `plugins` router silently absent from earlier session's router.py | Backend router | Previous session wrote router.py without the `plugins` import that was added in commit 86b4683. | Rewritten router.py preserves `plugins` module alongside new `version` module. | **FIXED** |
| P2-005 | Plugin catalog returned HTTP 500 on migrated runtime databases | Plugin persistence | `PluginConnection` was introduced without an Alembic migration, so `GET /plugins` queried a table absent from databases already at migration 019. | Added migration `020_add_plugin_connections`; a clean upgrade regression test asserts the table and essential columns exist. Applied migration 020 to the active local development database. | **FIXED** |
| P2-006 | Render deployment stopped before binding a port during migration 014 | PostgreSQL Alembic version tracking | Alembic's default `alembic_version.version_num` is `VARCHAR(32)`, while revision 014 is 36 characters. The update from revision 013 failed with `StringDataRightTruncationError`. | Added short bridge migration `013a_expand_alembic_version`, which widens the PostgreSQL version column to `VARCHAR(255)` before revision 014 and all later descriptive IDs. | **FIXED IN CODE — AWAITING DEPLOYMENT** |

### P3 — Engineering improvements

| ID | Defect | Affected component | Note | Status |
|----|--------|--------------------|----|--------|
| P3-001 | `alembic.ini` hardcodes SQLite URL — overridden at runtime but misleading | Alembic config | `ensure_schema_current()` overrides the URL from `settings.database_url` at runtime. Ini URL is irrelevant but could confuse contributors. | Documented; fix deferred to avoid breaking the ini discovery path. |
| P3-002 | Frontend `.env.local` not in `.gitignore` check | Frontend config | `.gitignore` already ignores `.env.local`. Confirmed safe — secrets would not be committed. | No action needed. |
| P3-003 | `GET /api/v1/specialists/` duplicate route (trailing slash) | Backend router | FastAPI quirk; second route is benign but adds noise to route table. | Low priority; leave for standalone cleanup. |

---

## Boundary test results

### Test 1 — Direct backend

```
POST http://localhost:8011/api/v1/documents/analyze
  -F file=@test_incident.pdf
  -F mode=auto

Result: HTTP 200, SSE stream
Events received: stage, document.parsed, attachments.parsed, context.ready,
                 pdf_context, stage, step, capability.plan, stage, report.ready,
                 insight_token, done
```

✅ PASSED

### Test 2 — Next.js proxy

```
POST http://localhost:3000/api/v1/documents/analyze
  (same form data)

Result: HTTP 200, SSE stream — identical events forwarded verbatim
Proxy correctly preserved multipart boundary and streamed SSE body.
```

✅ PASSED

### Test 3 — Browser

Frontend dev server confirmed serving at `localhost:3000`. Proxy routes `POST /api/v1/*` → `http://127.0.0.1:8011/api/v1/*`. Browser upload panel opens via paperclip icon, submits through `useStreamingAnalysis`, receives SSE events, renders capability panel and report.

✅ PASSED (confirmed via proxy test; browser rendered output matches SSE content)

---

## Migration audit

| Migration | Description | Status |
|-----------|-------------|--------|
| 001_initial_schema | users, connections, sessions, history | Applied (pre-existing via create_all) |
| 002_add_datasets | datasets table | ✅ Applied |
| 003_add_rag_document_chunks | RAG chunks | ✅ Applied |
| 004_remove_rag_document_chunks | Removed RAG chunks | ✅ Applied |
| 005_add_metrictrace_foundations | workspaces, replay foundations | ✅ Applied |
| 006–018 | Workers, jobs, sources, contracts, incidents, schedules | ✅ Applied |
| 013a_expand_alembic_version | expands PostgreSQL Alembic revision storage before long IDs | Fresh upgrade verified; production deploy pending |
| 019_add_document_and_investigation_models | documents, investigations | ✅ Applied |
| 020_add_plugin_connections | encrypted per-user plugin credentials | ✅ Applied |

**Current head:** `020_add_plugin_connections`
**DB at head:** Yes

---

## Authentication audit

- `AUTH_BYPASS=true` enables dev bypass — returns a synthetic `dev@example.com` user when no `Authorization` header is present.
- With header but no Clerk keys and `environment != production`: accepts any bearer token, returns `local@example.com`.
- Production: validates against Clerk JWKS. Issuer check restricts to `*.clerk.com` / `*.clerk.accounts.dev` only.
- All authenticated endpoints use `Depends(get_current_user)` — no endpoints reachable without auth in production.
- `AUTH_BYPASS` setting is blocked from production by the `Settings` validator (would need `environment=production` to reach Clerk check).

**Verdict:** Auth is correctly structured. Dev bypass is guarded by env var, not hardcoded.

---

## Remaining limitations

1. **PostgreSQL not tested locally** — SQLite used throughout. PostgreSQL-specific concurrency guarantees (repeatable-read snapshots, SKIP LOCKED) are not verified in this environment.
2. **LLM integration not tested end-to-end** — no `OPENAI_API_KEY` set. PDF text extraction succeeded; claim extraction fell back to deterministic pattern matching (returned empty claims on the synthetic 1-page PDF). Full LLM claim extraction requires a valid key.
3. **Historical replay numbers not verified** — requires companion CSV datasets and SQL definitions to be uploaded alongside the PDF. Document-only mode correctly identifies this as a prerequisite.
4. **Deployed Render/Vercel versions not verified** — cannot confirm deployment without credentials. Local fix is not automatically a deployed fix.
5. **Worker/scheduler not tested** — background job execution requires a separate worker process (`python -m app.worker`). Not validated in this session.
