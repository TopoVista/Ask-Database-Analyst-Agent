# MetricTrace — API Contract Audit

**Audit date:** 2026-11-30  
**Branch:** `codex/metrictrace-foundations` @ `86b4683`  

This document compares every backend route against every frontend API call. Routes marked **MISMATCH** had confirmed contract bugs; all are fixed.

---

## Route inventory (backend)

Extracted from `python -c "from app.main import app; ..."` against the live process.

### Public (no auth required)

| Method | Path | Notes |
|--------|------|-------|
| GET | `/health` | Liveness check |
| GET | `/ready` | Readiness check |
| GET | `/api/v1/version` | Build identity (**added this session**) |
| GET | `/docs` | OpenAPI UI (dev only) |
| GET | `/openapi.json` | Schema |

### Auth required — connections

| Method | Path |
|--------|------|
| GET | `/api/v1/connections` |
| POST | `/api/v1/connections` |
| DELETE | `/api/v1/connections/{connection_id}` |
| POST | `/api/v1/connections/{connection_id}/test` |

### Auth required — schema

| Method | Path |
|--------|------|
| GET | `/api/v1/schema/{connection_id}` |

### Auth required — sessions / history

| Method | Path |
|--------|------|
| GET | `/api/v1/sessions` |
| GET | `/api/v1/sessions/{session_id}` |
| GET | `/api/v1/auth/me` |

### Auth required — queries (streaming)

| Method | Path | Body | Response |
|--------|------|------|----------|
| POST | `/api/v1/queries/run` | `{ question, connection_id, session_id }` JSON | `text/event-stream` SSE |

### Auth required — datasets

| Method | Path |
|--------|------|
| GET | `/api/v1/datasets` |
| POST | `/api/v1/datasets` | multipart `file` |
| GET | `/api/v1/datasets/{dataset_id}` |
| DELETE | `/api/v1/datasets/{dataset_id}` |
| GET | `/api/v1/datasets/{dataset_id}/preview` |
| POST | `/api/v1/datasets/{dataset_id}/profile` |

### Auth required — documents

| Method | Path | Notes |
|--------|------|-------|
| GET | `/api/v1/documents` | List documents in workspace |
| POST | `/api/v1/documents/ingest` | Single-file ingest, returns `DocumentDetailRead` |
| **POST** | **`/api/v1/documents/analyze`** | Multi-file + SSE investigation stream |
| POST | `/api/v1/documents/analyze/` | Trailing-slash alias (schema hidden) |
| GET | `/api/v1/documents/{document_id}` | Document detail |
| DELETE | `/api/v1/documents/{document_id}` | Delete document |

### Auth required — investigations

| Method | Path |
|--------|------|
| POST | `/api/v1/investigations` |
| GET | `/api/v1/investigations` |
| GET | `/api/v1/investigations/capabilities` |
| GET | `/api/v1/investigations/{investigation_id}` |
| POST | `/api/v1/investigations/{investigation_id}/execute` | SSE stream |
| GET | `/api/v1/investigations/{investigation_id}/report` |

### Auth required — MetricTrace analytics

| Method | Path |
|--------|------|
| POST | `/api/v1/metrictrace/demo` |
| GET/POST | `/api/v1/metrictrace/contracts` |
| POST | `/api/v1/metrictrace/contracts/{id}/evaluations` |
| POST | `/api/v1/metrictrace/dataset-diff` |
| GET | `/api/v1/metrictrace/decision-receipts/{id}` |
| GET | `/api/v1/metrictrace/decision-receipts/{id}/investigation` |
| POST | `/api/v1/metrictrace/decision-receipts/{id}/investigation-plan` |
| GET/POST | `/api/v1/metrictrace/incidents` |
| GET | `/api/v1/metrictrace/incidents/{id}` |
| POST | `/api/v1/metrictrace/incidents/{id}/transition` |
| POST | `/api/v1/metrictrace/join-audit` |
| GET | `/api/v1/metrictrace/lineage/graph` |
| GET | `/api/v1/metrictrace/lineage/snapshots` |
| POST | `/api/v1/metrictrace/lineage/inspect` |
| POST | `/api/v1/metrictrace/metric-definitions/{id}/lineage` |
| POST | `/api/v1/metrictrace/metric-definitions/{id}/promotions` |
| GET/POST | `/api/v1/metrictrace/observation-schedules` |
| DELETE | `/api/v1/metrictrace/observation-schedules/{id}` |
| GET | `/api/v1/metrictrace/observations` |
| POST | `/api/v1/metrictrace/regression-policies` |
| GET | `/api/v1/metrictrace/replay-workspace` |
| GET | `/api/v1/metrictrace/replay-options` |
| POST | `/api/v1/metrictrace/replays` |
| GET/DELETE | `/api/v1/metrictrace/replays/{id}` |
| POST | `/api/v1/metrictrace/replays/{id}/decision-receipt` |
| POST | `/api/v1/metrictrace/shadow-executions` |
| GET | `/api/v1/metrictrace/sources` |
| POST | `/api/v1/metrictrace/sources/postgresql` |
| POST | `/api/v1/metrictrace/sources/postgresql/discover` |
| POST | `/api/v1/metrictrace/sources/{id}/captures` |
| GET | `/api/v1/metrictrace/sources/{id}/captures/{job_id}` |
| GET | `/api/v1/metrictrace/sources/{id}/cdc-checkpoint` |
| POST | `/api/v1/metrictrace/sources/{id}/cdc-events` |
| GET | `/api/v1/metrictrace/sources/{id}/versions` |
| POST | `/api/v1/metrictrace/sql-regression` |
| GET | `/api/v1/metrictrace/system-health` |

### Auth required — evaluation, specialists, plugins, simulate

| Method | Path |
|--------|------|
| GET | `/api/v1/evaluation/benchmarks` |
| POST | `/api/v1/evaluation/benchmarks/*/run` (5 variants) |
| GET | `/api/v1/evaluation/security-audit` |
| GET | `/api/v1/specialists` |
| GET | `/api/v1/specialists/{id}` |
| POST | `/api/v1/specialists/{id}/invoke` |
| GET | `/api/v1/plugins` |
| POST | `/api/v1/plugins/{id}/connect` |
| DELETE | `/api/v1/plugins/{id}` |
| POST | `/api/v1/plugins/{id}/action` |
| GET | `/api/v1/plugins/oauth/google/start` |
| GET | `/api/v1/plugins/oauth/google/callback` |
| POST | `/api/v1/simulate/what-if` |

---

## Frontend → backend contract comparison

### Confirmed mismatches (fixed this session)

| ID | Frontend call | Backend expects | Mismatch | Fix |
|----|--------------|-----------------|----------|-----|
| M-001 | `useStreamingAnalysis`: `form.append("workspace_id", activeConnectionId)` | `connection_id: str \| None = Form(...)` | Wrong field name — backend silently ignores `workspace_id`. DB-backed investigations run document-only. | Renamed to `connection_id`. |
| M-002 | `useStreamingAnalysis` capability.plan handler: `event.data?.capabilities` | Backend sends bare array `[…]` | Property access on array returns `undefined`; capability cards never rendered. | Handler reads array directly. |
| M-003 | `useStreamingAnalysis` attachments.parsed: treated same as document.parsed | `document.parsed` = object; `attachments.parsed` = array | `.filename` on array → undefined/crash in state. | Split handlers. |

### Confirmed matches

| Frontend function | Backend route | Method | Contract |
|-------------------|---------------|--------|----------|
| `listConnections` | `/api/v1/connections` | GET | ✅ |
| `createConnection` | `/api/v1/connections` | POST | ✅ |
| `deleteConnection` | `/api/v1/connections/{id}` | DELETE | ✅ |
| `testConnection` | `/api/v1/connections/{id}/test` | POST | ✅ |
| `getSchema` | `/api/v1/schema/{id}` | GET | ✅ |
| `getSessions` | `/api/v1/sessions` | GET | ✅ |
| `getSession` | `/api/v1/sessions/{id}` | GET | ✅ |
| `listDatasets` | `/api/v1/datasets` | GET | ✅ |
| `uploadDataset` | `/api/v1/datasets` | POST multipart | ✅ |
| `profileDataset` | `/api/v1/datasets/{id}/profile` | POST | ✅ |
| `previewDataset` | `/api/v1/datasets/{id}/preview` | GET | ✅ |
| `deleteDataset` | `/api/v1/datasets/{id}` | DELETE | ✅ |
| `listSpecialists` | `/api/v1/specialists` | GET | ✅ |
| `invokeSpecialist` | `/api/v1/specialists/{id}/invoke` | POST | ✅ |
| `runNLQBenchmark` | `/api/v1/evaluation/benchmarks/nlq_to_sql/run` | POST | ✅ |
| `runEDABenchmark` | `/api/v1/evaluation/benchmarks/eda_correctness/run` | POST | ✅ |
| `runNLPBenchmark` | `/api/v1/evaluation/benchmarks/nlp_sentiment/run` | POST | ✅ |
| `runMetricTraceDemo` | `/api/v1/metrictrace/demo` | POST | ✅ |
| `getReplayWorkspace` | `/api/v1/metrictrace/replay-workspace` | GET | ✅ |
| `getReplayOptions` | `/api/v1/metrictrace/replay-options` | GET | ✅ |
| `submitReplay` | `/api/v1/metrictrace/replays` | POST | ✅ |
| `getReplayStatus` | `/api/v1/metrictrace/replays/{id}` | GET | ✅ |
| `cancelReplay` | `/api/v1/metrictrace/replays/{id}` | DELETE | ✅ |
| `createDecisionReceipt` | `/api/v1/metrictrace/replays/{id}/decision-receipt` | POST | ✅ |
| `getDecisionReceipt` | `/api/v1/metrictrace/decision-receipts/{id}` | GET | ✅ |
| `discoverPostgres` | `/api/v1/metrictrace/sources/postgresql/discover` | POST | ✅ |
| `createSource` | `/api/v1/metrictrace/sources/postgresql` | POST | ✅ |
| `listSources` | `/api/v1/metrictrace/sources` | GET | ✅ |
| `triggerCapture` | `/api/v1/metrictrace/sources/{id}/captures` | POST | ✅ |
| `getCaptureStatus` | `/api/v1/metrictrace/sources/{id}/captures/{job}` | GET | ✅ |
| `runDatasetDiff` | `/api/v1/metrictrace/dataset-diff` | POST | ✅ |
| `runSqlRegression` | `/api/v1/metrictrace/sql-regression` | POST | ✅ |
| `runJoinAudit` | `/api/v1/metrictrace/join-audit` | POST | ✅ |
| `listContracts` | `/api/v1/metrictrace/contracts` | GET | ✅ |
| `createContract` | `/api/v1/metrictrace/contracts` | POST | ✅ |
| `evaluateContract` | `/api/v1/metrictrace/contracts/{id}/evaluations` | POST | ✅ |
| `createRegressionPolicy` | `/api/v1/metrictrace/regression-policies` | POST | ✅ |
| `createShadowExecution` | `/api/v1/metrictrace/shadow-executions` | POST | ✅ |
| `promoteMetricDefinition` | `/api/v1/metrictrace/metric-definitions/{id}/promotions` | POST | ✅ |
| `createLineageSnapshot` | `/api/v1/metrictrace/metric-definitions/{id}/lineage` | POST | ✅ |
| `listIncidents` | `/api/v1/metrictrace/incidents` | GET | ✅ |
| `createIncident` | `/api/v1/metrictrace/incidents` | POST | ✅ |
| `transitionIncident` | `/api/v1/metrictrace/incidents/{id}/transition` | POST | ✅ |
| `analyzePdf` (api.ts) | `/api/v1/documents/analyze` | POST multipart | ✅ |
| `useStreamingAnalysis.submit` | `/api/v1/documents/analyze` | POST multipart | ✅ (after M-001 fix) |
| `createInvestigation` | `/api/v1/investigations` | POST | ✅ |
| `listInvestigations` | `/api/v1/investigations` | GET | ✅ |
| `getInvestigation` | `/api/v1/investigations/{id}` | GET | ✅ |
| `streamInvestigation` | `/api/v1/investigations/{id}/execute` | POST SSE | ✅ |
| `listPlugins` | `/api/v1/plugins` | GET | ✅ |
| `connectPlugin` | `/api/v1/plugins/{id}/connect` | POST | ✅ |
| `disconnectPlugin` | `/api/v1/plugins/{id}` | DELETE | ✅ |
| `invokePluginAction` | `/api/v1/plugins/{id}/action` | POST | ✅ |

---

## SSE event contract

Both `useStreamingQuery` (chat) and `useStreamingAnalysis` (documents) consume the same `consumeEventStream` utility. Backend and frontend agree on these event types:

| Event type | Producer | Consumer | Payload shape |
|------------|----------|----------|---------------|
| `stage` | documents.py | useStreamingAnalysis | `{ stage, message }` |
| `document.parsed` | documents.py | useStreamingAnalysis | object: `{ document_id, filename, page_count, … }` |
| `attachments.parsed` | documents.py | useStreamingAnalysis | **array** of attachment objects (**bug M-003 fixed**) |
| `context.ready` | documents.py | useStreamingAnalysis | `BusinessContextSchema` dict |
| `pdf_context` | documents.py | usePdfQuery | `{ document_id, filename, question, … }` |
| `capability.plan` | documents.py | useStreamingAnalysis | **bare array** of `CapabilityStatus` (**bug M-002 fixed**) |
| `artifact` | documents.py | useStreamingAnalysis | `ArtifactData` object |
| `report.ready` | documents.py | useStreamingAnalysis | `InvestigationReportData` object |
| `step` | pipeline.py / documents.py | useStreamingQuery / useStreamingAnalysis | `{ step, message }` |
| `intent` | pipeline.py | useStreamingQuery | intent dict |
| `plan` | pipeline.py | useStreamingQuery | task plan dict |
| `query_result` | pipeline.py | useStreamingQuery | query result dict |
| `analysis` | pipeline.py | useStreamingQuery | analysis dict |
| `specialist_result` | pipeline.py | useStreamingQuery | specialist result dict |
| `insight_token` | both | both | `{ token: string }` |
| `done` | both | both | `{ execution_time_ms, final_insight, … }` |
| `error` | both | both | `{ message, code? }` |

---

## Proxy contract (Next.js → FastAPI)

`frontend/src/app/api/[...path]/route.ts` maps:

```
/api/{...path}  →  ${BACKEND_API_URL}/api/{...path}
```

**Verified behaviors:**

| Concern | Status |
|---------|--------|
| POST forwarded as POST (no method downgrade) | ✅ `fetchWithMethodPreservingRedirects` preserves method through 301/302 |
| Multipart boundary preserved | ✅ Body read as `ArrayBuffer`, forwarded verbatim — no reconstruction |
| Authorization header forwarded | ✅ Included in `buildUpstreamHeaders` (not in blocked set) |
| SSE body streamed (not buffered) | ✅ `new Response(response.body, …)` passes through readable stream |
| `content-length` stripped on response | ✅ In `BLOCKED_RESPONSE_HEADERS` — required for chunked SSE |
| `BACKEND_API_URL` correctly configured | ✅ After creating `frontend/.env.local` with port 8011 |
| Vercel without `BACKEND_API_URL` | ✅ Returns 503 `{"detail":"The backend service is not configured."}` |
