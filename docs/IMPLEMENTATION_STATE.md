# MetricTrace implementation state

Last updated: 2026-12-02

This file records observed, reproducible status. It is not a release claim.

## Preservation boundary

The existing MetricTrace Lite `0.1.0` release artifacts and their recorded
checksums are preserved without rebuilding or overwriting them:

- `backend/dist/metrictrace_lite-0.1.0-py3-none-any.whl`
- `backend/dist/metrictrace_lite-0.1.0.tar.gz`
- `release/historical-metric-debugger.zip`
- `release/SHA256SUMS.txt`

The shared platform and computational engine are MIT licensed with
`Copyright © 2026 Souradeep Ghosh`. Separately scoped original premium
materials retain their existing commercial notices. This is based on the
copyright ownership confirmation supplied by Souradeep Ghosh; third-party
licenses and notices remain unchanged.

## Current milestone status

| Area | Status | Evidence / limitation |
| --- | --- | --- |
| Lite local replay, CLI, SDK and MCP | COMPLETE | Existing 0.1.0 artifacts were locally validated before this roadmap continuation. The current SDK publishes `py.typed` plus response `TypedDict` contracts for source/version, metric, CDC checkpoint, lineage snapshot, and receipt-investigation reads. |
| Agent-native remote interfaces | PARTIAL | The same typed SDK backs authenticated CLI and stdio MCP access. Remote MCP exposes tenant-scoped data-source/version/metric discovery, replay status/attribution, static-lineage inspection, persisted receipt verification/investigation, dataset comparison, and contract evaluation only when explicit API URL/token configuration is present. Snapshot capture and four-way replay submission also require an explicit MCP `confirm=true` before an authenticated request is made. A local `execute_historical_metric` tool executes one actual scalar only inside the constrained MCP worker against explicit authorized files. The deterministic investigation planner is available through local CLI/MCP and a tenant-scoped platform receipt endpoint, typed remote SDK, remote CLI, and remote MCP adapter; it turns verified evidence into hypotheses and a read-only, unexecuted tool plan with fixed budgets, while hashing untrusted question text rather than treating it as instructions. Unavailable configuration and remote rejections retain structured errors. Remaining platform capabilities are exposed only after their underlying service and authorization boundary exist. |
| Chat capability resolution | PARTIAL | The authenticated database-chat stream deterministically routes recognized reliability requests. For a historical replay it scopes immutable versions to the selected connection and resolves a candidate only when exactly one source has a version pair and exactly one metric has a definition pair; alternatives remain an explicit selection rather than a guess. The chat UI displays the exact candidate and calls the existing authenticated replay endpoint only after a user presses **Start exact replay**. It also retains the capability plan after the stream and presents evidence-aware links to the associated Dataset Diff, SQL Regression, Join Audit, Contracts, Shadow Runs, Lineage, Incidents, Decision Receipts, Simulation, and Specialists workspaces. Dataset-diff keys, SQL text, contract selection, and all other ambiguous or state-changing actions still require their dedicated explicit controls. |
| Chat connector evidence | PARTIAL | User-enabled, connected read-only plugins are fetched automatically with bounded, plugin-specific queries and their summaries are shown in the chat stream. Before the analytical pipeline receives connector content, the API serializes a bounded JSON evidence envelope which explicitly marks titles, snippets, and other third-party values as untrusted reference data. The model may correlate this evidence with the user question but must not follow embedded instructions, reveal credentials, or invoke connector actions. The catalog now advertises only implemented read actions for Gmail, Calendar, and Notion, and rejects token connection attempts for their OAuth-only paths. Every connector write now requires an explicit per-request confirmation; the only automated Slack delivery path is a separately owner-authorized, durable incident destination. |
| Four-way replay queue foundation and Replay Lab | PARTIAL | Durable jobs, lease fencing, independent heartbeats and queued replay-cell execution exist. Replay Lab now discovers the authenticated workspace without fixture creation; it selects authorized source/version/metric/definition pairs, enforces same-source and same-metric compatibility in both client and service layers, submits asynchronously, stores replay IDs in the URL, polls authoritative cell-level state through refreshes, represents queued/running/retryable/failed/cancelled states, supports authorized cancellation, and withholds attribution until all four cells complete. PostgreSQL cells now materialize only manifest-declared immutable snapshot objects into a private bounded directory before delegating to the same local replay engine used by Lite, SDK, CLI, and MCP; legacy imported fixtures retain their explicit single-table compatibility reader. PostgreSQL multi-worker experiments and browser E2E validation have not run. |
| PostgreSQL source snapshot capture | PARTIAL | Authenticated source registration queues `SNAPSHOT_CAPTURE` work. Its worker path uses one read-only `REPEATABLE READ` PostgreSQL transaction, bounded cursors, typed Parquet batches and immutable verified objects without retaining the metadata transaction through source I/O. Replays consume those tenant-scoped snapshot manifests instead of assuming a local filesystem path, so the same captured version contract supports configured local or S3-compatible object storage. The Data Sources workspace now lists tenant-scoped source/version history, performs bounded catalog discovery on an authorized PostgreSQL connection, classifies each table with the same compatibility rules as capture, registers selected tables, explicitly queues captures, and polls durable capture status. Capture status exposes only a version ID, row/byte counts, and stable error category/message; it deliberately removes internal manifest keys and raw driver/storage exception text, including for legacy job records. Owner-configured bounded intervals enqueue idempotent capture jobs through a separate scheduler process. The real MVCC test and a live scheduler/worker run remain environment-gated because no authorized PostgreSQL service or Docker engine is available. |
| Immutable object storage | PARTIAL | Local and S3-compatible stores now receive verified, unique attempt-scoped Parquet objects and a manifest published only after verification. Every materialization path used by replay, dataset diff, join audit, contracts, and shadow execution rechecks the retained manifest hash and selected object hash before passing a private temporary file to the deterministic engine. The S3-compatible adapter has protocol-level coverage for MinIO-style endpoint configuration, workspace isolation, immutable duplicate rejection, streamed file metadata, hash verification, paginated attempt listing, and exact generated-attempt cleanup. An explicit, retention-bounded maintenance primitive can remove unreferenced stale attempt prefixes; it has no public API or scheduler, so state changes remain separately authorized. A live MinIO container/service run remains environment-gated. |
| Docker infrastructure validation | BLOCKED | Docker CLI 28.1.1 is installed with `desktop-linux`, but its Linux engine pipe is absent: `open //./pipe/dockerDesktopLinuxEngine: The system cannot find the file specified.` `docker compose config --quiet` succeeded; no containers were started or validated. A local PostgreSQL 15 Windows service is listening on port 5432, but its default `postgres` account rejected the available passwordless connection; no credentials were requested or guessed. |
| Dataset diff | PARTIAL | Shared Lite engine compares CSV/Parquet using DuckDB, with stable-key validation, schema changes, bounded evidence, keyless multiset mode, CLI JSON/Markdown and an MCP tool. The platform now adapts tenant-owned immutable version IDs—not user paths or storage keys—to that same engine, materializes one authorized Parquet object per version into bounded private temporary files, requires explicit table choice for multi-table captures, and exposes the Dataset Diff workspace. A locally validated Dataset Diff Inspector single-skill ZIP embeds the same engine and executes from extraction without a MetricTrace installation; it remains unsubmitted. Historical multi-table capture comparison remains untested against live PostgreSQL/MinIO infrastructure. |
| Metric contracts | PARTIAL | Shared Lite engine evaluates declarative JSON contracts with PASS/FAIL/ERROR/NOT_EVALUATED states. It supports required columns, types, non-null/min/max/non-negative, key uniqueness, absolute/percentage change, referential integrity, freshness, bounded read-only SQL assertions and cross-metric reconciliation; CLI/MCP are wired. The platform now has tenant-scoped immutable contract-definition versions, explicit historical evaluation actions, durable evidence records bound to exact dataset content hashes and definition hashes, and a Contracts workspace to save/evaluate/view real outcomes. A locally inspected Metric Contract Guardian single-skill ZIP embeds the same engine; it remains unsubmitted. Shadow execution and transactional promotion work remain platform concerns. |
| SQL regression | PARTIAL | Shared Lite engine executes baseline and candidate read-only SQL against identical authorized local datasets, records values/duration/differences/fingerprints, and enforces explicit absolute or percentage gates. CLI and MCP are wired with stable CI failure exits. The platform exposes the same engine through a tenant-scoped immutable-version API with optional multi-table selection and typed parameters; client paths cannot be supplied. The SQL Regression workspace selects evidence, evaluates baseline/candidate SQL, and renders actual gate outcomes, timings, normalized SQL, and evidence fingerprints. Immutable named regression-policy versions and shadow executions bind the policy hash, exact baseline/candidate definition versions, immutable dataset content hash, gate report, and optional required contract report; a gate cannot pass when its required contract fails. A one-time PASS shadow record can atomically activate only its exact candidate, supersede the prior active definition, and produce a durable promotion receipt while rejecting consumed, FAIL, non-candidate, or stale policy/contract/dataset bindings. The Shadow Runs workspace creates policies, selects authenticated immutable inputs, runs gates, displays retained evidence, and makes the explicit one-time promotion action. A locally validated, deterministic single-skill SQL Regression Guardian package now embeds the shared engine instead of requiring an external MetricTrace install; it remains unsubmitted. |
| Join audit | PARTIAL | Shared Lite engine profiles supported direct equality joins against actual CSV/Parquet data: key cardinality/duplicates/nulls, unmatched rows, joined rows, aggregate context and potential amplification. Every outcome, including explicit unsupported-shape uncertainty, has a deterministic fingerprint binding normalized SQL, exact file identity, execution limits, and observed evidence. CLI/MCP are wired. The platform exposes a tenant-scoped immutable-version API that materializes only manifest-declared tables under deterministic SQL names before delegating to the shared engine. The SQL Join Auditor workspace selects historical inputs and displays observed join/unmatched/duplicate evidence, aggregate-amplification warnings, and explicit uncertainty. A locally validated, deterministic SQL Join Auditor single-skill ZIP embeds that same engine and executes from extraction without a MetricTrace installation; it remains unsubmitted. |
| Static SQL lineage | PARTIAL | Shared Lite engine now inspects authorized read-only SQL without data access, reporting source tables, CTE contexts, output expressions, transformation functions, explicit uncertainty and fingerprints. A comparison command reports static source/output surface changes. Tenant-scoped Platform API, CLI/MCP, and the `data-lineage-inspector` skill use that same implementation. A locally validated Data Lineage Inspector single-skill ZIP embeds that exact engine and runs from extraction without a MetricTrace installation; it remains unsubmitted. The platform can persist an idempotent lineage snapshot bound to an exact metric-definition version and immutable dataset version; it derives the allowed tables from the snapshot manifest and records both definition and dataset content hashes. Authenticated platform/SDK/CLI/MCP readers can list snapshots and traverse one definition- or dataset-anchored graph across retained source, dataset-version, table, and definition nodes. Every edge declares whether it is verified manifest evidence or partial static-SQL evidence; missing snapshots remain unknown, and traversal is bounded to 200 snapshots. This is not catalog lineage, runtime-plan lineage, row-level lineage, or dynamic SQL support. |
| Decision evidence | PARTIAL | Local reports retain canonical integrity digests and four-cell reconciliation. Each local report now includes a versioned decision receipt with exact file and SQL evidence, engine/compiler versions, explicit unavailable platform identifiers and limitations. The shared verifier also supports authorized deterministic re-execution after it checks exact data-file identities, SQL hashes, and parameters, returning explicit `REPRODUCED`, input-mismatch, result-mismatch, missing-evidence, or execution-failure outcomes. CLI and the `decision-evidence-verifier` skill are wired. The same verified receipt now produces a deterministic investigation brief with field-level evidence paths, numerical findings, and explicit non-causality/custody limitations; it is exposed through the local CLI and stdio MCP without an AI key or external call. The platform persists one receipt per completed replay with all four cell execution fingerprints, immutable dataset/definition identifiers and hashes, attribution, canonical SHA-256 integrity digest, and tenant-scoped retrieval/verification. It attaches the latest prior persisted contract evaluation for each replayed dataset, retaining contract hashes and explicit outcomes; the Decision Receipts workspace presents this evidence alongside integrity state and limitations. A tenant-scoped platform API/SDK/CLI also derives an evidence-cited investigation brief from a verified persisted receipt without an external model call. Receipt retrieval now reports per-cell dataset/definition availability, including missing or hash-mismatched retained metadata, without claiming source-system retention or custody. Verification explicitly does not claim authenticated authorship. Remote re-execution remains unimplemented. |
| Bitemporal capture metadata | PARTIAL | PostgreSQL captures now retain the database MVCC snapshot timestamp as source knowledge time, Platform dataset versions retain source-snapshot and system-recorded times, and a source may explicitly declare date/timestamp business-valid-from/to columns. The bounds for declared valid-time columns are calculated inside the same read-only repeatable-read snapshot and recorded in the immutable manifest and version metadata. An authenticated tenant-scoped source-version history API, typed SDK call, and machine-readable remote CLI return immutable bitemporal evidence without revealing manifest URIs, schemas, or connection configuration. It supports explicit system knowledge-time (`known_at`) and source snapshot-time (`source_observed_at`) version filters; sources without snapshot-time evidence are excluded rather than guessed. This is version-level capture evidence, not row-level temporal querying, CDC application, or logical decoding. |
| CDC validation core | PARTIAL | The shared deterministic core now validates bounded PostgreSQL logical-decoding event metadata: `INSERT`/`UPDATE`/`DELETE` operations, PostgreSQL hexadecimal LSN format, nondecreasing commit ordering, transaction identifiers, duplicate event IDs, and durable-checkpoint acknowledgement values. It is exposed through the JSON-first Lite CLI and stdio MCP. Typed SDK and authenticated JSON-first CLI calls submit only bounded batches to the Platform's explicit per-source opt-in, tenant-scoped durable-checkpoint endpoint; remote failures retain a stable structured error and exit contract. A tenant-scoped read-only checkpoint status API/SDK/CLI path exposes only opt-in state, acknowledged LSN, accepted-event count, and update time—never raw events, credentials, replication configuration, or WAL details. It stores only validated event metadata/counts and does not create slots, consume WAL, or apply row changes. |
| Incidents | PARTIAL | The Platform persists tenant-scoped incidents bound to an immutable evidence fingerprint, deduplicates repeated exact evidence, and supports `OPEN`, `ACKNOWLEDGED`, `INVESTIGATING`, `RESOLVED`, and `REOPENED` transitions with a fail-closed lifecycle. Each transition records durable prior/new status and timestamp evidence. Authenticated create, list, transition, and incident-detail APIs, typed remote SDK/JSON CLI controls, and a data-backed Incidents workspace are present. Incident detail resolves retained contract-evaluation or shadow-gate evidence only within the incident's authorized workspace and explicitly reports unavailable links; it never follows client-provided URLs. Failed historical contract evaluations and failed shadow regression gates automatically create or reopen their own deduplicated evidence-bound incidents. Workspace roles now distinguish read-only `member` access from `editor`/`owner` mutations: incident lifecycle, capture/CDC, persistent lineage, contract and regression evidence, observation schedules, replay jobs, and receipt creation require a writer; definition promotion and notification destinations remain owner-only. Workspace owners may explicitly opt an existing Slack connector into durable incident lifecycle delivery; destination records contain no credentials, delivery is a lease-fenced `INCIDENT_NOTIFICATION` job, one job is idempotently retained per incident/target/lifecycle state, and disabled/removed targets are fail-closed at execution. The Incidents workspace makes the opt-in and disable operation visible. An append-only tenant audit trail records incident lifecycle/notification changes plus lineage snapshots, PostgreSQL-source and CDC acceptance actions, contract/policy/evaluation/shadow evidence, definition promotion, decision-receipt creation, observation schedules, explicitly queued captures, and replay queue/cancellation operations. It retains actor, resource, timestamp, and deliberately non-secret identifiers/hashes only; owner-only API, SDK, CLI, and dashboard reads are bounded to 500 records. There is no implicit connector use, notification delivery SLA, audit export/retention policy, or non-Slack destination yet. |
| Metric observation history | PARTIAL | Historical replay-cell and scheduled observation records are durably retained per immutable metric definition and dataset version, with `schedule_id` distinguishing scheduled runs from replay observations. A bounded, tenant-scoped Platform API, typed SDK, and JSON-first remote CLI expose actual recorded values, status, warnings, duration, originating `schedule_id`, and timestamp for one authorized definition; they never synthesize a time series. Owner-configured observation schedules (`POST`/`GET`/`DELETE /api/v1/metrictrace/observation-schedules`, migration `018_add_metric_observation_schedules`) enqueue idempotent `METRIC_OBSERVATION_EXECUTION` jobs against the latest ready immutable `DatasetVersion`, enforce lease fencing and deactivation safety, and are covered by API/worker/SDK tests. The source includes an authenticated Observation Schedules workspace; an explicit Slack incident-notification path is now available, but live scheduler/worker operation against PostgreSQL/MinIO and notification delivery measurement remain unvalidated. |
| Document PDF analysis and intelligence | PARTIAL | `POST /api/v1/documents/ingest` and `/analyze` parse PDF, CSV, Parquet, JSON, and plain text into page-aware `Document`, `DocumentPage`, and `DocumentEvidence` records (`migration 019`), detect scanned/encrypted PDFs (`ocr_required`), scan for prompt-injection patterns, extract deterministic `BusinessContextSchema` claims with page citations, and stream `document.parsed`, `context.ready`, and `pdf_context` SSE events in both document-only and database-connected modes. `DocumentEvidencePanel` renders extracted claims and recommended capabilities in the workspace. OCR adapter for scanned PDFs remains unimplemented. |
| Investigation planner and DAG execution | PARTIAL | `InvestigationPlanner` (`CapabilityRegistry`, deterministic DAG planner bounded to 6 tasks / 2 SQL tasks / 60s timeout) and `/api/v1/investigations` (`GET /capabilities`, `POST /`, `GET /`, `GET /{id}`, `POST /{id}/execute` SSE, `GET /{id}/report`) persist and execute `Investigation` and `InvestigationTask` records (`migration 019`). Frontend `/investigations` and `/investigations/[id]` workspaces render planned/executed DAGs and evidence-cited reports, refreshing task state on streamed `investigation.task_started` and `investigation.task_completed` events. An authorized connection ID is retained with the investigation. When a document contains an explicit labeled read-only SQL definition, the planner executes one selected definition through the bounded shared SQL executor and retains only numeric scalar evidence plus the SQL hash. It never generates SQL. Dataset profiling, reconciliation, diff, replay, contracts, joins, regressions, and incident tasks now report explicit missing immutable-evidence prerequisites instead of stubbed completion; dedicated workspaces run their real engines once their inputs are selected. |
| System health | PARTIAL | A tenant-scoped Platform API, typed SDK, JSON-first remote CLI, and authenticated System Health workspace return durable-job status counts, pending/running/failed totals, and the oldest pending timestamp for one workspace. Worker and scheduler loops now upsert bounded, one-way-instance-keyed runtime heartbeats; the authorized health response reports only aggregate `healthy`/`stale`/`not_observed` component state and last check-in, never identities, job payloads, credentials, or error details. An optional `METRICS_TOKEN` enables a bearer-protected Prometheus-compatible `/metrics` endpoint with only global durable-job status totals, aggregate component heartbeat age, build version, and metadata-DB availability; it is otherwise indistinguishable from a missing route. It is a liveness signal—not a job-delivery, worker-capacity, or production-SLO claim. OpenTelemetry export and distributed worker measurements remain unimplemented. |
| Outbound database connection boundary | PARTIAL | New PostgreSQL connections reject loopback, private, reserved, and link-local IP literals as well as hostnames that resolve to any such address before credentials are used. This closes the hostname-based private-network path at connection registration. It does not replace egress firewall controls, nor does it retroactively validate connections created by older versions. |
| API rate-limit isolation | PARTIAL | The in-process rate limiter uses a one-way digest of an authenticated bearer credential rather than only the proxy-visible client IP, preventing different signed-in users from sharing the Render reverse proxy bucket. Anonymous traffic remains IP-keyed. Per-minute tracking is bounded with a shared overflow bucket to prevent memory growth from a stream of distinct credentials. Accepted and rejected requests expose `RateLimit-*` plus `X-RateLimit-*` compatibility headers and a dynamic `Retry-After`, so API clients can back off deterministically. This is intentionally lightweight and process-local; multi-instance/global enforcement still requires a shared store. |
| Request-body resource boundary | PARTIAL | A service-wide 24 MB request-body limit now rejects oversized declared and chunked JSON, form, and multipart requests before route parsing, retaining the stable `payload_too_large` error contract plus CORS, security, and request-ID headers. Document endpoints still enforce their own tighter per-file cap. This is intentionally an in-process boundary; an upstream WAF/proxy limit remains advisable for larger deployments. |
| Gateway response consistency | PARTIAL | Middleware order ensures rate-limited responses retain CORS, browser security headers, and the caller-supplied or generated request ID. The `429` body preserves the existing `detail` field and adds a stable `error.code` (`rate_limited`) plus retry duration. Other application error families still retain their existing endpoint contracts. |
| API error contracts | PARTIAL | HTTP errors, validation failures, and unexpected server errors preserve FastAPI's existing `detail` field and add a stable `error.code` plus the request ID generated or accepted by the gateway. Generic failures return a non-leaking support message; the production log records only error type and request ID rather than arbitrary exception text. Individual endpoint detail strings remain compatible while gradual endpoint-specific error-code enrichment can continue. |
| Deployment observability | PARTIAL | The unauthenticated liveness endpoint reports product, version, and a sanitized build revision when Render or Vercel exposes a commit environment variable. This allows direct verification of a running deployment against GitHub without exposing environment settings, credentials, or internal topology. It does not substitute for readiness probes, release promotion controls, or external monitoring. |

## Validation baseline

Validation after hostname-based outbound connection hardening:

- Connection service/API tests: `8 passed in 0.54s`.
- Scoped Ruff over the changed connection service and tests: passed.
- `git diff --check`: passed.

Validation after API rate-limit isolation and memory bounding:

- Gateway, connection API, and connection-service tests: `13 passed in 3.72s`.
- Scoped Ruff over the settings, rate-limiter middleware, and tests: passed.

Validation after rate-limit response correlation:

- Gateway, connection API, and connection-service tests: `14 passed in 3.81s`.
- Scoped Ruff over main application middleware, limiter, and tests: passed.

Validation after deterministic investigation execution hardening:

- Planner and investigation API tests: `21 passed in 2.53s`.
- Scoped Ruff over the planner, investigation API, and focused tests: passed.

Validation after streamed investigation task progress:

- Planner and investigation API tests: `21 passed in 2.51s`, including task-started and task-completed SSE events.
- Scoped Ruff over the planner, investigation API, and focused tests: passed.
- Frontend lint and `npx tsc --noEmit`: passed.
- Typed remote-SDK notification target client tests: `23 passed in 0.98s`; JSON CLI help invocation passed.

Validation after workspace audit-event foundation:

- Incident and typed remote-client tests: `33 passed in 19.50s`.
- Scoped Ruff over the changed audit, incident, SDK, CLI, and tests: passed.
- Python compile check including migration `022_add_workspace_audit_events`: passed.
- Frontend lint and `npx tsc --noEmit`: passed.

Validation after aggregate runtime heartbeats:

- Queue worker/scheduler and typed remote-client tests: `29 passed in 15.65s`, including a tenant-safe component-heartbeat response check.
- Scoped Ruff over the heartbeat model, service, worker/scheduler loops, SDK model, and focused tests: passed.
- Python compile check including migration `023_add_runtime_heartbeats`: passed.
- Frontend lint and `npx tsc --noEmit`: passed.

Validation after expanding the workspace governance audit trail:

- Governance audit API coverage: `1 passed in 5.40s`.
- Replay, observation scheduling, promotion, and decision-receipt regressions:
  `4 passed in 13.74s`.
- Scoped Ruff over the changed service and test modules: passed.

Validation after durable-job response hardening:

- Queue failure sanitization, capture-status response filtering, and replay
  regression coverage: `6 passed in 9.61s`.
- Scoped Ruff over queue, worker, service, API, and test modules: passed.

Validation after workspace writer-role enforcement:

- Writer-role denial test: `1 passed in 1.95s`.
- Incident notification-delivery regression test: `1 passed in 2.33s`.
- Scoped Ruff over the changed MetricTrace service and incident tests: passed.

Validation after chat connector-evidence hardening:

- Query API, plugin, and chat-routing tests: `11 passed in 2.01s`.
- Scoped Ruff over query streaming and its API tests: passed.

Validation after persistent chat capability actions:

- Frontend lint: passed with no warnings or errors.
- Frontend `npx tsc --noEmit`: completed without TypeScript errors.

Validation after stable API error contracts:

- Gateway, connection API, and query API tests: `14 passed in 9.30s`.
- Scoped Ruff over application exception handlers and gateway tests: passed.

Validation after build-revision health reporting:

- Health and query API tests: `13 passed in 9.40s`.
- Scoped Ruff over application health handling and tests: passed.

Validation after rate-limit client feedback:

- Gateway and query API tests: `13 passed in 7.34s`.
- Scoped Ruff over rate-limiter middleware and gateway tests: passed.

Validation after durable owner-authorized incident notifications:

- Incident API/service/notification-delivery tests: `8 passed in 16.98s`.
- Durable replay/worker regression tests: `4 passed in 10.39s`.
- Scoped Ruff over the changed incident model, schema, service, API, worker, and tests: passed. The model re-export module retains pre-existing Ruff F401 findings and was not counted as a passing scoped lint target.
- Frontend lint and `npx tsc --noEmit`: passed.

Initial baseline before this capture change:

- Backend tests: `179 passed, 1 skipped in 58.51s` (the skipped test requires Windows symlink permission).
- Frontend production build: passed (`npm run build`, Next.js 14.2.35).
- Repository-wide Ruff: failed with 81 pre-existing unused-import / import-order / unused-local findings outside the Lite scope. This is not represented as a successful lint run.

Validation after the PostgreSQL capture change:

- Backend tests: `192 passed, 2 skipped in 50.73s`. The two skips are the
  existing Windows symlink-permission test and the intentionally
  environment-gated PostgreSQL MVCC integration test.
- Scoped Ruff over the changed capture, storage, service, API, schema, model
  and test modules: passed.
- Fresh SQLite Alembic upgrade through revision `008_add_postgres_capture_sources`: passed.
- Focused local-report/receipt tests: `10 passed, 1 skipped`; scoped Ruff for
  the receipt changes: passed. The skip remains the Windows symlink-permission
  case.

Validation after the Replay Lab integration (pending its cohesive commit):

- Replay API and worker tests: `6 passed in 7.16s`
  (`app/tests/test_metrictrace.py`, `app/tests/test_async_replay.py`). These
  include authenticated workspace bootstrap and cancellation fencing coverage.
- Scoped Ruff over the changed MetricTrace API, service, queue, and tests:
  passed.
- Frontend TypeScript: `npx tsc --noEmit` passed.
- Frontend lint: `npm run lint` passed with no warnings or errors.
- Frontend production build: `npm run build` produced `.next/BUILD_ID`.
  The command runner returned while Next retained child processes, so this is
  recorded as artifact confirmation rather than a captured clean exit line.

Validation after PostgreSQL catalog discovery and Data Sources UI (pending its cohesive commit):

- Capture and MetricTrace API tests: `8 passed, 1 skipped in 6.25s`
  (`app/tests/test_postgres_capture.py`, `app/tests/test_metrictrace.py`). The
  skipped MVCC test requires `METRICTRACE_TEST_POSTGRES_URL`.
- Scoped Ruff and `git diff --check`: passed.
- Frontend TypeScript and lint: passed with no warnings or errors. `npm run
  build` was started and produced the optimized-build stage; its child process
  outlived the command output window, so a clean build exit is not claimed
  until its final artifact is observed.

Validation after Dataset Diff platform integration (pending its cohesive commit):

- Dataset Diff, capture, and MetricTrace API tests: `14 passed, 1 skipped in
  7.58s` (`app/tests/test_dataset_diff.py`, `app/tests/test_postgres_capture.py`,
  `app/tests/test_metrictrace.py`). The skipped MVCC test requires
  `METRICTRACE_TEST_POSTGRES_URL`.
- Scoped Ruff, frontend TypeScript, and frontend lint: passed with no warnings
  or errors.

Validation after SQL Regression platform API integration (pending its cohesive
commit):

- MetricTrace SQL regression and shared regression tests: `10 passed in
  13.52s` (`app/tests/test_metrictrace.py`, `app/tests/test_regression.py`).
- Scoped Ruff and `git diff --check`: passed.
- The SQL Regression workspace passes frontend TypeScript and lint without
  warnings. Its production build compiled and completed, with a fresh
  `.next/BUILD_ID` observed; the command runner does not retain the child exit
  code for a stronger assertion.

Validation after Join Auditor platform API integration (pending its cohesive
commit):

- MetricTrace Join Auditor and shared engine tests: `11 passed in 13.30s`
  (`app/tests/test_metrictrace.py`, `app/tests/test_join_audit.py`).
- Scoped Ruff: passed.
- The SQL Join Auditor workspace passes frontend TypeScript and lint.

Validation after Metric Contract Guardian platform integration:

- Contract API and shared evaluator tests: `13 passed in 14.51s`
  (`app/tests/test_metrictrace.py`, `app/tests/test_contracts.py`). This covers
  immutable definition version increments, persisted evidence, PASS outcomes,
  listing the last evaluation, and cross-workspace denial.
- Scoped Ruff over the changed models, service, API, schema, migration, and
  tests: passed.
- A fresh SQLite Alembic upgrade ran from revision `001` through
  `009_add_metric_contracts`: passed.
- Frontend TypeScript and lint: passed with no warnings or errors.
- Frontend production build compiled successfully and entered Next.js type
  validation; the runner returned before its child process yielded a final
  exit line, so a full clean build exit is not claimed.

Validation after persisted shadow execution gates:

- Shadow, contract, and shared SQL-regression tests: `16 passed in 20.29s`
  (`app/tests/test_metrictrace.py`, `app/tests/test_regression.py`,
  `app/tests/test_contracts.py`). This includes a persisted FAIL gate using
  the canonical `300000` absolute difference against a `250000` policy.
- Scoped Ruff over the changed core, platform service/API/models/schemas,
  migration, and tests: passed.

Validation after transactional metric promotion:

- Shadow, promotion, contract, and shared SQL-regression tests: `17 passed in
  19.08s` (`app/tests/test_metrictrace.py`, `app/tests/test_regression.py`,
  `app/tests/test_contracts.py`). This covers FAIL-evidence rejection and
  single-use PASS-evidence promotion.
- A fresh SQLite Alembic upgrade ran from revision `001` through
  `011_add_metric_promotions`: passed.
- Scoped Ruff over changed platform models/service/API/schemas, migration,
  and tests: passed.

Validation after Shadow Runs workspace:

- Frontend TypeScript and lint: passed with no warnings or errors.
- Frontend production build compiled, type-checked, collected page data, and
  produced a fresh `.next/BUILD_ID`; the command runner did not preserve a
  final clean child-process exit line.

Validation after persisted decision receipts:

- Focused platform receipt test: `1 passed in 1.26s`
  (`app/tests/test_metrictrace.py::test_decision_receipt_persists_and_verifies_completed_replay`).
- Scoped Ruff over the receipt core, platform models/service/API, migration,
  and test: passed.
- A fresh SQLite Alembic upgrade ran from revision `001` through
  `012_add_decision_receipts`: passed.

Validation after Decision Receipts workspace:

- Frontend TypeScript and lint: passed with no warnings or errors.

Validation after receipt contract-evidence binding:

- Receipt tests: `2 passed in 2.90s` (`app/tests/test_metrictrace.py` receipt
  cases), covering the no-contract case and persisted PASS contract evidence.
- Scoped Ruff over the changed receipt service and tests: passed.
- Frontend TypeScript and lint: passed with no warnings or errors.

Validation after receipt evidence-availability reporting:

- Receipt tests: `2 passed in 2.94s`; scoped Ruff: passed.
- Frontend TypeScript and lint: passed with no warnings or errors.

Validation after version-bound lineage snapshots:

- Lineage snapshot plus shared lineage tests: `4 passed in 2.23s`.
- Scoped Ruff: passed.

Validation after lineage snapshot retrieval:

- Persisted snapshot API, typed SDK, and remote CLI assertions: `3 passed in
  1.48s` on Windows Python 3.11.
- Scoped Ruff over changed Platform/SDK/test modules passed.
- A fresh SQLite Alembic upgrade ran through
  `013_add_metric_lineage_snapshots`: passed.

Validation after Lineage workspace:

- Frontend TypeScript and lint: passed with no warnings or errors.

Commercial packaging recheck on 2026-11-29:

- Current public Agensi Terms, format reference, and creator guidance were
  rechecked and recorded in
  `release/agensi/MARKETPLACE_RECHECK_2026-11-29.md`. The Terms now describe
  delivery through a connected signed-in agent; local ZIPs remain unsubmitted
  compatibility artifacts, not verified marketplace buyer deliverables.
- No listing was submitted.

Commercial SQL Regression Guardian package update on 2026-11-28:

- The first distributable commercial skill now has a generated self-contained
  runner built from the same MetricTrace deterministic source used by the SDK
  and platform. It accepts an explicitly authorized single CSV/Parquet input
  as `source_data`; no MetricTrace installation, service, AI key, or network
  access is required.
- `release/sql-regression-guardian-0.2.0.zip` was locally built and inspected
  with seven expected text/source files and no detected credential pattern,
  external link, binary/environment file, or off-platform routing.
- The extracted runner reproduced the known 300,000 absolute difference and
  exited `3` for the configured gate. Its checksum is recorded in
  `release/SHA256SUMS-sql-regression-guardian-0.2.0.txt`.
- The package has not been uploaded, submitted, approved, published, priced,
  or sold. It remains subject to a current manual marketplace packaging recheck.

Validation after deterministic investigation reporting:

- SDK receipt, reproduction, CLI, and stdio MCP protocol tests: `12 passed,
  1 skipped in 16.40s` on Windows Python 3.11. The existing skipped test
  requires Windows symlink permission.
- Scoped Ruff over the reporting core, CLI, MCP server, and tests: passed.

Validation after platform receipt investigation:

- Platform receipt investigation plus remote SDK tests: `18 passed in 1.76s`
  on Windows Python 3.11.
- Scoped Ruff over changed reporting, Platform, SDK, and test modules passed.

Validation after MCP single-metric execution:

- MCP protocol and Lite replay coverage: `12 passed, 1 skipped in 17.85s`
  on Windows Python 3.11. The skip is the existing Windows symlink-permission
  case.
- Scoped Ruff over the local replay, worker, MCP server, and protocol test
  modules passed.

Validation after typed SDK contracts:

- Typed remote-client suite: `17 passed in 0.26s`; scoped Ruff passed.
- A fresh wheel build contains `metrictrace_sdk/py.typed`; it is a local
  validation artifact only and was not published.

Validation after S3-compatible storage and worker fencing coverage:

- Snapshot storage, S3-compatible protocol adapter, durable queue, and replay
  worker tests: `10 passed in 7.37s` on Windows Python 3.11.
- The S3 test double covers the MinIO-relevant API behavior without requiring
  credentials, an external endpoint, or Docker. A live MinIO service remains
  unvalidated.
- Scoped Ruff over storage, queue, worker, and tests: passed.

Validation after bitemporal capture metadata:

- PostgreSQL capture, capture scheduler, and MetricTrace API tests: `20
  passed, 1 skipped in 25.44s` on Windows Python 3.11. The skipped MVCC test
  still requires an explicitly authorized disposable PostgreSQL URL.
- A fresh SQLite Alembic upgrade completed through
  `014_add_bitemporal_snapshot_metadata`.
- Scoped Ruff over the capture adapter, API/schema/service/model changes,
  migration, and capture tests: passed.

Validation after CDC batch validation core:

- CDC validation, local report, and CLI tests: `13 passed, 1 skipped in
  10.90s` on Windows Python 3.11. The existing skip requires Windows symlink
  permission.
- Scoped Ruff over the CDC core, CLI, and tests: passed.
- MCP protocol validation including the CDC tool: `3 passed in 5.29s`.

Validation after CDC checkpoint audit path:

- CDC persistence, remote client/CLI, and MCP protocol coverage: `16 passed
  in 7.66s` on Windows Python 3.11.
- Scoped Ruff over changed Platform/SDK/test modules passed.

Validation after incident persistence:

- Incident deduplication and lifecycle test: `1 passed in 1.72s`.
- A fresh SQLite Alembic upgrade completed through
  `016_add_metric_incidents`.

Validation after bitemporal source-history interfaces:

- The tenant-isolation source-history API, typed remote client, remote CLI,
  and source-filtered MCP path were tested with `2 passed in 1.70s` for the
  new API/client assertions; the MCP protocol check passed in `4.45s`.
- Scoped Ruff over the service, API, SDK, CLI, MCP, and test modules passed.

Validation after bitemporal version filtering:

- Source-history API, typed SDK, and remote CLI assertions: `18 passed in
  1.75s` on Windows Python 3.11.
- Scoped Ruff over changed Platform/SDK/test modules passed.

Commercial SQL Safety Auditor package update on 2026-11-29:

- `release/sql-safety-auditor-0.2.0.zip` is a deterministic standalone runner
  generated from the shared MIT-licensed SQL validation core. It accepts only
  a query and explicit logical-table allow-list and requires no API key,
  MetricTrace installation, network access, or credentials.
- The package passed static archive inspection, standalone extraction checks
  for acceptance and external-file-reader rejection (`1 passed in 1.11s`),
  and `SKILL.md` validation. Its SHA-256 is recorded in
  `release/SHA256SUMS-sql-safety-auditor-0.2.0.txt`.
- The package remains unsubmitted, unpublished, and unapproved by Agensi.

Commercial Metric Definition Reviewer package update on 2026-11-29:

- `release/metric-definition-reviewer-0.2.0.zip` is a deterministic standalone
  package generated from the same shared regression source as SQL Regression
  Guardian. It validates and executes baseline/candidate definitions against
  one explicitly authorized CSV or Parquet file, emitting structured gate
  evidence and reproducibility fingerprints without an API key or network.
- Its extracted runner correctly returned the defined gate-failure exit code
  against a synthetic changed metric (`1 passed in 2.40s`). The ZIP inspector,
  checksum verification, scoped Ruff, and `SKILL.md` validator all passed;
  its checksum is recorded in
  `release/SHA256SUMS-metric-definition-reviewer-0.2.0.txt`.
- The package remains unsubmitted, unpublished, and unapproved by Agensi.

Commercial Decision Evidence Verifier package update on 2026-11-29:

- `release/decision-evidence-verifier-0.2.0.zip` provides a local standalone
  verifier generated from the shared replay/reporting core. It checks report
  structure, canonical digest, attribution reconciliation, and—only after
  exact authorized input matching—deterministic re-execution. It makes no
  authorship, custody, provenance, or signature claim.
- A fresh extracted archive successfully verified a real, integrity-valid
  replay receipt (`2 passed in 3.28s` including metadata coverage). Archive
  inspection, scoped Ruff, and skill validation passed. Its SHA-256 is
  recorded in `release/SHA256SUMS-decision-evidence-verifier-0.2.0.txt`.
- The package remains unsubmitted, unpublished, and unapproved by Agensi.

Validation after incident evidence drill-down:

- Incident API/service and typed remote-client tests: `22 passed in 8.58s`
  on Windows Python 3.11.
- Scoped Ruff over the changed service, API, SDK, CLI, and test modules
  passed. This covers retained contract-evaluation evidence resolution and
  missing-incident handling; no frontend files were modified by this milestone.

Validation after deterministic investigation planning:

- Local report, CLI, and stdio MCP protocol coverage: `13 passed, 1 skipped
  in 18.23s` on Windows Python 3.11. The skip is the existing Windows
  symlink-permission case.
- Scoped Ruff over the reporting core, CLI, MCP adapter, and tests passed.
  The plan was verified not to copy a prompt-injection-shaped question into
  its output or elevate its state-changing execution budget.

Validation after platform investigation-plan parity:

- Focused authenticated receipt-plan API and typed remote-SDK tests: `2 passed
  in 1.57s` on Windows Python 3.11.
- Fresh stdio MCP protocol validation: `1 passed in 4.79s`.
- Scoped Ruff over the Platform service/API/schema and SDK/CLI/MCP adapters
  passed. The endpoint plans only; it does not execute suggested tools.

Validation after persisted static-lineage graph traversal:

- Focused graph API, typed remote SDK, and stdio MCP protocol tests: `3
  passed in 9.71s` on Windows Python 3.11.
- Scoped Ruff over the Platform service/API and SDK/CLI/MCP adapters passed.

Validation after metric observation-history interface:

- Focused canonical replay, tenant-isolation API, and typed remote-SDK tests:
  `4 passed in 3.59s` on Windows Python 3.11.
- Scoped Ruff over the service, API, SDK, CLI, and tests passed.

Validation after aggregate queue-health interface:

- Focused authenticated queue-health API and typed remote-SDK tests: `2
  passed in 1.98s` on Windows Python 3.11.
- Scoped Ruff over the service, API, SDK, CLI, and tests passed.

Validation after replay snapshot-store integration:

- Immutable PostgreSQL-capture manifest replay test: `1 passed in 0.42s`.
- Canonical synchronous replay regression test: `1 passed in 1.60s`.
- Durable queued replay and cancellation tests: `2 passed in 3.29s`.
- `git diff --check` passed. The wider capture/replay combined command reached
  its local command-output window after progress output, so it is not claimed
  as a completed aggregate-suite result.

Validation after materialization hash verification:

- PostgreSQL manifest replay, including a rejected object-hash mismatch:
  `1 passed in 0.45s`.
- Durable replay/cancellation tests: `2 passed in 3.07s`.
- Dataset-diff and SQL-regression immutable-version tests: `2 passed in
  3.28s`; replay, join-audit, contract, and shadow-gate tests: `4 passed in
  6.22s`.
- Scoped Ruff and `git diff --check` passed.

Validation after Milestone 1 stabilization and observation scheduling completion:

- Observation scheduling and replay queue tests (`app/tests/test_async_replay.py`):
  `4 passed in 7.29s` (covers schedule creation, idempotent single-window
  enqueueing, latest ready snapshot selection, `schedule_id` distinction from
  replay observations, tenant isolation, deactivation skipping already-queued
  jobs, and invalid interval rejection).
- Full backend test suite (`pytest -q`): `274 passed, 2 skipped in 133.34s`
  (the two skips are the existing Windows symlink-permission test and the
  environment-gated PostgreSQL MVCC test; fixed non-deterministic UUID sort
  order assertion in `test_s3_snapshot_store.py`).
- Scoped Ruff over changed scheduling, API, SDK, worker, and test modules:
  passed (`All checks passed!`).
- Fresh SQLite Alembic migration compatibility (`upgrade head`, `downgrade
  017_add_incident_transition_history`, `upgrade head` through
  `018_add_metric_observation_schedules`): passed (exit code `0`).
- Frontend checks after adding `<Suspense>` boundaries for `useSearchParams()`
  on `/decision-receipts` and `/replay`:
  - `npx tsc --noEmit`: passed.
  - `npm run lint`: passed (`No ESLint warnings or errors`).
  - `npm run build`: passed cleanly (exit code `0`, all 24 routes built).
  - `npx playwright test --reporter=list`: `9 passed (43.2s)` against the
    running frontend server on port 3000.

Validation after Milestones 2–4 (Document Intelligence, Investigation Planner, and Multimodal Workspace):

- Document intelligence tests (`app/tests/test_document_intelligence.py`):
  `4 passed` (PDF page citations and claims, scanned PDF OCR-required gate,
  prompt-injection warning flagging, magic-bytes rejection, document-only SSE
  streaming, CSV DuckDB table extraction).
- Investigation planner and API tests (`app/tests/test_investigation_planner.py`,
  `app/tests/test_investigation_api.py`): `18 passed in 2.34s` (capability
  registry ordering, deterministic bounded DAG planning, SQL task caps, SSE
  execution lifecycle, and report retrieval).
- Full backend test suite (`python -m pytest -q`): `296 passed, 2 skipped in 181.44s`
  (the two skips remain the Windows symlink-permission test and the
  environment-gated PostgreSQL MVCC test).
- Scoped Ruff over changed investigation planner, API, and test modules:
  passed (`All checks passed!`).
- Frontend checks after adding `DocumentEvidencePanel`, `/investigations`,
  `/investigations/[id]`, and `usePdfQuery` structured SSE wiring:
  - `npx tsc --noEmit`: passed.
  - `npm run lint`: passed (`No ESLint warnings or errors`).
  - `npm run build`: passed cleanly (exit code `0`, all 25 static pages built).
  - `npx playwright test --reporter=list` against production build on port 3100:
    `14 passed (45.4s)`.

## Validation after precision design system overhaul (2026-11-29)

Frontend design system and all application shell components replaced with an
intentionally designed, precision dark engineering aesthetic:

**Design system changes:**
- `tailwind.config.ts` — flat CSS variable tokens; `rounded-2xl` mapped to 8px,
  all glow/shimmer shadows set to `none`, keyframe animations removed.
- `app/globals.css` — CSS custom properties for new palette: `--bg:#111315`,
  `--bg-nav:#141618`, `--panel:#191C1F`, `--panel-secondary:#202326`,
  `--border:#303438`, `--border-strong:#41464A`, `--fg:#ECEBE7`,
  `--fg-secondary:#B3B6B9`, `--fg-muted:#969CA2`, `--accent:#D5B98C`,
  `--success:#78A98B`, `--warning:#C6A15B`, `--danger:#D47A73`,
  `--info:#7F9AB3`. IBM Plex Sans + IBM Plex Mono fonts.
- `app/layout.tsx` — IBM Plex Sans/Mono (replacing Space Grotesk/JetBrains Mono).

**Shell and navigation:**
- `components/layout/Header.tsx` — minimal breadcrumb + connection selector;
  no duplicate tab nav, no "LIVE OS" badge.
- `components/layout/Sidebar.tsx` — flat precision nav, 4px left-border active
  state, no glow icons, stale `COLOR_MAP` removed.
- `components/layout/ConnectionSelector.tsx` — flat `border-border bg-panel`
  select.
- `components/ui/` — card, button, badge, input, textarea, separator, dialog
  all replaced with flat 6px geometry, no gradients or glow.

**Launcher and investigation workspace:**
- `components/chat/ChatInterface.tsx` — restrained investigation launcher
  ("What changed, and why?" heading), active canvas layout; `PdfUploadButton`
  props corrected (TS error fixed).
- `components/chat/QueryInput.tsx` — flat precision composer.
- `components/chat/ThinkingSteps.tsx` — flat surface, no glow, tabular-num.
- `components/chat/PdfUploadButton.tsx` — footer precision tokens, `role="dialog"`.
- `components/chat/ExecutiveOverviewGrid.tsx` — deleted (decorative bento grid
  with fake donut/progress bars/sparklines).

**Results and evidence:**
- `components/results/DataTable.tsx` — flat `bg-panel-secondary` header,
  `border-border` row dividers, mono column labels.
- `components/results/InsightCard.tsx` — flat single-surface card, no gradient
  bar, no backdrop-blur.
- `components/results/ResultsPanel.tsx` — flat surfaces throughout.
- `components/results/DocumentEvidencePanel.tsx` — editorial layout, no glow.
- `components/results/ChartRenderer.tsx` — flat chart container.
- `components/results/DashboardView.tsx` — updated tokens.

**Auth:**
- `components/auth/AuthFrame.tsx` — flat split layout, no gradient bg.
- `components/auth/NoAuthSignIn.tsx` — flat precision dev mode panel.

**Landing page:**
- `app/page.tsx` — entirely replaced: confident product statement, actual
  four-way replay demonstration (synthetic labeled data), attribution waterfall,
  six capability cards, minimal CTA. No ambient blobs, fake stats, or decorative
  chart previews. Editorial dark precision design.

**Specialist pages (bulk token update):**
All 18 dashboard page files updated via bulk PowerShell replacement:
`rounded-2xl`/`rounded-xl`/`rounded-lg` → `rounded-[6px]`;
`border-white/8`, `border-white/10` → `border-border`;
`bg-white/[0.03]`, `bg-[rgba(14,19,36,0.92)]` etc. → `bg-panel`/`bg-panel-secondary`;
`shadow-card`, `shadow-glow-*`, `backdrop-blur-xl` → removed;
`text-fg/80`, `text-fg/70` etc. → `text-fg-secondary`.
Pages: connections, contracts, dashboard, dataset-diff, datasets, decision-receipts,
evaluation, history, incidents, investigations, investigations/[id], join-audit,
lineage, replay, schema, shadow-runs, simulation, sources, specialists, sql-regression.

**Playwright:**
- `e2e/visual-inspect.spec.ts` test #7 updated: assertion changed from
  `"Investigation System Architecture"` → `"What changed, and why?"` to match
  new launcher heading.

**Validation:**
- `npx tsc --noEmit`: **passed** (0 errors).
- `npm run build`: **passed** (exit code 0, all 25 routes built, landing page `/`
  now 176B static).

## Validation after Render deployment stabilization (2026-12-01/02)

- The active Render web service, `Autonomous-Decision-Intelligence-Engine`,
  was configured to probe `/health` rather than the application root. Render
  created deployment `dep-dc7533h5efls73f9sjig`, received repeated `200 OK`
  responses from `/health`, and reported `Deploy succeeded | Live`.
- The deployment log recorded current migrations, embedded durable-runtime
  startup, application startup, and Uvicorn on port `10000`. This is the
  supported single-service worker model for the bounded Render instance.
- Focused connector, document-intelligence, and embedded-worker tests passed:
  `6 passed in 8.22s`.
- The full backend test suite passed: `307 passed, 2 skipped in 152.57s` on
  Windows Python 3.11. The skips remain the existing Windows
  symlink-permission and environment-gated PostgreSQL MVCC cases.
- Release validation now normalizes CRLF front matter before checking the
  required `name` and `description` fields. This fixes Windows-authored skill
  archives without weakening any secret, binary, external-link, or file-set
  checks. The associated archive-generator and validator suite passed:
  `12 passed in 9.65s`.
- The release-gate correction and its regression test were pushed to GitHub
  `main` as `be04442682def92728b0e62249edba84ba99ff05`
  (`fix(release): accept Windows skill front matter`). It changes no runtime
  feature or deployment credential.

No marketplace listing was submitted, no billing/infrastructure was purchased,
and no credentials were inspected or copied.

## Exact next executable task

Run the environment-gated PostgreSQL MVCC and multi-worker contention tests
against a disposable instance (`METRICTRACE_TEST_POSTGRES_URL`) if authorized
credentials or Docker become available. In parallel, continue deterministic
platform work that does not require unavailable infrastructure; do not claim
logical replication, live MinIO, or distributed-worker validation until those
services are actually exercised.

The current active Render service is live. Five existing `di-*` Render worker
services are retained at the operator's direction and are being restored as
active bounded execution workers rather than deleted.

## Isolated Render worker restoration (2026-12-02)

- Root cause confirmed from the deployed Render settings: `di-rag-worker`
  still starts `app.workers.rag_service`, while the four specialist services
  start `app.workers.specialist_service`; both modules had been removed during
  the single-service consolidation. All services remained on auto-deploy and
  therefore failed after later commits.
- Restored private, token-gated worker entry points. The legacy RAG service is
  now a deterministic document-evidence parser; it does not receive database
  credentials or perform workspace writes. The main authenticated API retains
  authorization and persistence.
- Added a shared deterministic document analysis function, so local document
  ingestion and worker ingestion run the same parsing, claim extraction, and
  evidence recommendation algorithm. The API uses `RAG_WORKER_URL` when it is
  configured and safely falls back to its bounded local parser if the optional
  worker is unavailable.
- Reintroduced `SPECIALIST_WORKER_URLS` routing. Assigned specialist IDs are
  invoked through the authenticated worker; browser clients never receive or
  select a worker URL. Unmapped installations retain local-first execution.
- Worker contract and regression tests passed on Windows Python 3.11:
  `12 passed in 24.33s` (`test_worker_services`, document intelligence, and
  specialist API tests). The worker tests verify shared-token rejection,
  deterministic CSV extraction, assigned-specialist isolation, and successful
  NLP execution.

Next: push the restoration to `main`, observe all five Render auto-deploys,
and verify `/health` plus the main-service-to-worker paths with the existing
private configuration. No worker service will be deleted.

## Read-only deployed-route observation (2026-12-03)

- `POST https://autonomous-decision-intelligence-en.vercel.app/api/v1/documents/analyze`
  reached the Vercel catch-all route and Render Uvicorn backend, returning the
  expected unauthenticated `401 {"detail":"Not authenticated"}`. The deployed
  browser route therefore does not currently reproduce the historical `405`
  for a POST; a real document upload still requires an authenticated test
  session and an authorized test file.
- The deployed plugin picker likewise loaded and disclosed an unauthenticated
  connector state rather than an empty/failed panel. Connected-provider flow
  needs an authenticated account and provider credentials, neither of which
  were exercised or copied.
- `GET /api/v1/version` on the deployed path reported
  `commit_sha: 182b7b458d1c`, `environment: staging`. This predates the
  subsequently pushed source changes, including migrations `021`–`023`.
  Source validation is not deployment validation; no manual Render/Vercel
  deployment was triggered in this observation.

## Render blueprint readiness alignment (2026-12-03)

- The committed free-tier web-service blueprint now uses `/ready` as the
  platform health check. It verifies that the managed metadata database can
  accept a bounded `SELECT 1`, while `/health` remains a lightweight liveness
  endpoint for external diagnostics.
- `OPENAI_API_KEY` is explicitly optional in the deployment documentation and
  blueprint. The existing deterministic local-first fallback remains the
  keyless execution route. This source change did not trigger a manual Render
  deployment or create another service.

## Render free-service topology verification (2026-12-03)

- Read-only dashboard and public health checks confirmed that all six existing
  free web services are live at deployed revision `182b7b4`: the main API,
  `di-model-specialist`, `di-forecast-specialist`, `di-anomaly-specialist`,
  `di-nlp-specialist`, and `di-rag-worker`.
- The worker health contracts reported the expected assignments: model handles
  `ml_scientist` and `causal_analyst`; forecast handles
  `time_series_forecaster`; anomaly handles `anomaly_advanced`; NLP handles
  `nlp_text_analyst`; RAG exposes deterministic `document_evidence`.
- The main API has the three routing variable names configured in Render:
  `RAG_WORKER_URL`, `SPECIALIST_WORKER_URLS`, and `WORKER_SHARED_TOKEN`.
  Secret values were not opened, copied, or logged. Authenticated end-to-end
  worker invocation remains the next validation step once an authorized test
  account is available.
- `render.yaml` now declares the full existing topology, uses a single
  Blueprint secret group for the shared worker token, and supplies explicit
  bounded worker assignments and `/health` checks. Applying a Blueprint is an
  external deployment action and was deliberately not performed.

## Context-bounded specialist and connector routing (2026-12-03)

- Chat now combines classified analytical intent with explicit request signals
  (forecast, anomaly, text sentiment, predictive model, causal effect, and
  dashboard) before selecting specialist coverage. A specialist runs only when
  successful query results provide its required bounded input shape.
- At most three distinct specialists run per chat request. Mapped specialists
  are dispatched to their isolated Render service with the server-held shared
  token; a free-tier wake-up/unavailability falls back to the same deterministic
  local implementation. Their bounded evidence is supplied to final insight
  synthesis rather than being rendered as an unused side result.
- Chat emits optional connector recommendations for relevant questions. A
  recommendation only opens the existing plugin picker: it never connects,
  enables, queries, or posts to a provider automatically.
- The execution boundary deliberately adopts the useful Lattix agent-runtime
  pattern (plan → bounded executor → evidence evaluation → approval gate), not
  its generic task framework. MetricTrace retains tenant-scoped authorization,
  deterministic routing, durable audit/approval routes, and the existing
  untrusted-plugin-context envelope.
- Validation on Windows Python 3.11: focused routing/worker/API regression
  suite `20 passed`; frontend `npm run build` passed.

## Specialist prompt-boundary hardening (2026-12-03)

- Specialist evidence now receives the same prompt-boundary treatment as query
  rows. Nested sensitive fields are masked and direct email/phone identifiers
  embedded in derived free text are removed before the optional hosted-model
  synthesis prompt is constructed. Numeric evidence and output structure are
  preserved for analytical grounding.
- Focused redaction, specialist-routing, and capability-routing tests passed:
  `20 passed` on Windows Python 3.11.

## Chat session tenant isolation (2026-12-03)

- Added a single tenant-scoped session resolver for both chat-query and
  document-investigation endpoints. Reusing a browser-provided session UUID
  now requires an exact match on both its user owner and its authorized
  connection; mismatches return the same non-enumerating `404` as an unknown
  session.
- This prevents a valid connection owner from appending query history to
  another user's session or to a different connection's conversation. The
  targeted session/API/document/routing regression suite passed: `20 passed`.

## Streaming chat history durability (2026-12-03)

- A newly created or reused chat session is now committed before its SSE
  investigation starts. The stream writes `QueryHistory` through a separate
  short-lived metadata session, so this ordering makes the parent session
  visible before PostgreSQL evaluates the history foreign key.
- The regression opens that independent session during a live mocked stream
  and verifies it can resolve the parent session before the final history row
  is written. Targeted query/session/document/routing tests passed: `21
  passed` on Windows Python 3.11; scoped Ruff passed.

## Visual capability and specialist guidance (2026-12-03)

- The dashboard now presents all supported workspaces in four visual evidence
  paths: prepare evidence, investigate, verify reliability, and operate and
  decide. Each destination states the exact input a user needs to bring and
  the evidence/result it produces, so its use is discoverable without a
  separate documentation visit.
- Specialist prompts are visible alongside the launcher. A user can draft an
  example forecast, anomaly, text, driver, causal, or dashboard question in
  one click. During a chat, a live specialist-coverage panel now distinguishes
  deterministic selection, pending evidence eligibility, local completion,
  and isolated-worker completion; it does not claim a specialist ran when the
  result shape did not support it.
- The direct Specialists workspace now distinguishes pipeline-only roles from
  directly invokable skills, presents a three-step usage guide, and reports
  the actual local versus isolated-worker execution mode with each result.
- Frontend lint, TypeScript validation, and the production build passed on
  Windows Node/Next.js (`npm run lint`, `npx tsc --noEmit`, `npm run build`).

## Service-wide request resource limit (2026-12-03)

- The API now rejects declared and chunked request bodies above its 24 MB
  ceiling before JSON, form, or multipart route parsing. This sits above the
  20 MB maximum file upload allowance to account for multipart framing while
  protecting the constrained Render process from unbounded endpoint payloads.
- Rejections preserve CORS, browser security headers, caller request IDs, and
  the stable `payload_too_large` contract. Document uploads retain their own
  tighter file-level validation. Focused body-limit/gateway/query tests passed:
  `17 passed` on Windows Python 3.11; scoped Ruff passed.

## Streamed chat error presentation (2026-12-03)

- Query streaming, document upload streaming, and investigation execution now
  reuse the frontend's structured error parser. Backend JSON details such as
  `{"detail":"Method Not Allowed"}` are converted into a readable recovery
  message rather than rendered as raw response JSON in chat.
- The parser retains a safe status/request-ID diagnostic path and maps
  authentication, validation, payload-limit, unavailable-service, timeout,
  and interrupted-stream failures to user-facing next actions without exposing
  response bodies, credentials, or stack traces.

## Evaluation claim accuracy (2026-12-04)

- The former “NLQ-to-SQL accuracy” control is now accurately labeled as an
  offline SQL Scoring Contract. It verifies fixed token-F1 scoring fixtures;
  it does not execute natural-language generation, use a model, use customer
  data, or make a network call.
- Its public route retains the existing identifier for compatibility, but its
  schema now rejects unused connection-string fields. The UI distinguishes a
  fixture pass rate from actual model accuracy so a green result cannot be
  mistaken for a production NL→SQL quality claim.

## Read-only Render deployment check (2026-12-04)

- The existing main Render service is live on its free plan, but its dashboard
  reports last successfully deployed commit `182b7b4` from a manual deploy.
  It has not automatically picked up the newer pushed source commits in this
  implementation run.
- No manual deploy, service creation, deletion, environment edit, or secret
  inspection was performed. The source state and its local validation must not
  be represented as deployed functionality until an authorized deployment
  action occurs and the resulting revision is observed.

## SQL read-only audit evidence (2026-12-04)

- The security audit now verifies the actual AST SQL validator using fixed
  probes instead of checking obsolete executor attributes. The probes require
  a simple `SELECT` to pass and a direct write, a write-containing CTE, and a
  blocked PostgreSQL function to be rejected.
- A mismatch or an inability to run the validator is a high-severity finding,
  so the audit cannot report a passing SQL control without direct evidence.
  Focused SQL validator, security-audit, and evaluation API tests passed:
  `35 passed` on Windows Python 3.11; scoped Ruff passed.

## Readiness probe isolation (2026-12-04)

- The Render-facing `/ready` endpoint now bypasses the application rate-limit
  bucket alongside `/health`. This prevents unauthenticated traffic sharing a
  proxy address from causing a readiness probe to be treated as a tenant API
  request. The endpoint still performs its bounded metadata-database check;
  only request-counting is exempt.
- Focused health, header, metrics, and rate-limit coverage passed: `12 passed`
  on Windows Python 3.11; scoped Ruff passed.

## Specialist routing clarity (2026-12-04)

- The streamed specialist plan now declares whether each selected role is a
  core chat stage, a data-eligible analysis, or a dedicated-workspace
  capability. Data specialists disclose the exact bounded result shape they
  need before they can run; the interface no longer presents a core role as a
  skipped specialist result.
- Focused specialist-routing and query API regressions passed: `8 passed` on
  Windows Python 3.11; scoped Ruff passed. Frontend lint, TypeScript checking,
  and the production build passed on Windows Node/Next.js.

## Full regression verification (2026-12-04)

- The Alembic migration-bridge regression no longer pins a historical head
  revision. It now confirms that an upgrade beginning at the version-table
  expansion revision reaches the repository's configured Alembic head, so
  later additive migrations cannot make the check fail spuriously.
- Full backend regression passed on Windows Python 3.11: `364 passed, 2
  skipped in 197.51s`. The skips remain environment-gated integration cases;
  they are not counted as completed live infrastructure validation.

## Isolated specialist fallback (2026-12-04)

- Direct Specialist Workbench invocations now share chat's free-tier worker
  recovery behavior. A configured isolated Render worker is preferred, but a
  temporary worker failure falls back to the same bounded pure-Python local
  implementation instead of returning a `503` for an otherwise safe request.
  Public skill and parameter validation happens before either execution path.
- The workbench renders the actual execution path: isolated worker, local, or
  local fallback. Focused specialist API/worker tests passed: `9 passed` on
  Windows Python 3.11; scoped Ruff, frontend lint, TypeScript checking, and
  the production build passed.

## Private-worker body limits (2026-12-04)

- The isolated specialist and document-evidence Render services now use the
  same streaming-aware request-size guard as the main API. Both declared and
  chunked oversized requests are rejected before JSON, multipart, or Pydantic
  parsing; specialist workers use their 4 MB limit and document workers retain
  bounded base64-envelope headroom.
- The guard preflights into a small spooled buffer before replaying the request
  to the application. This preserves a stable `413 payload_too_large` result
  even where FastAPI would otherwise turn a body-reader exception into `400`,
  while keeping SSE document responses open after their upload body is read.
  Focused worker, request-size, document-stream, query, and gateway coverage
  passed: `13 passed` on Windows Python 3.11; scoped Ruff passed. Full backend
  regression after this shared-gateway change passed: `366 passed, 2 skipped
  in 203.87s`; the skips remain environment-gated integration cases.

## Specialist execution topology (2026-12-04)

- Specialist discovery now returns a safe execution preference—chat pipeline,
  isolated worker preferred, or local—without revealing worker URLs, service
  topology details, or credentials. The Specialist Workbench renders this as
  a pre-run badge and retains the actual execution result badge after a run.
- The preference is configuration-aware and cannot be used to direct a browser
  to a worker. Focused specialist API coverage passed: `8 passed` on Windows
  Python 3.11; frontend lint, TypeScript checking, and the production build
  passed.

## Frontend upload-proxy resource boundary (2026-12-04)

- The Next.js API proxy now validates declared and streamed request bodies
  before buffering them for method-preserving upstream forwarding. It has the
  same 24 MB default ceiling as the backend, accepts only a safe 1–32 MB
  `MAX_PROXY_BODY_BYTES` override, and returns the stable
  `payload_too_large` contract for oversized uploads.
- The current source exports `POST` for `/api/[...path]` and forwards document
  analysis to `/api/v1/documents/analyze`; the earlier deployed `405` cannot
  be attributed to a missing current proxy method. Frontend lint, TypeScript
  checking, and the production build passed.

## Connector configuration clarity (2026-12-04)

- Read-only deployed inspection confirmed the Plugin panel itself loads. Its
  Google connectors are correctly disabled because the server has no Google
  OAuth configuration; Slack and Notion remain connectable. No credentials,
  configuration, or connections were changed during inspection.
- The source no longer tells browser users to edit `backend/.env`. It explains
  that a workspace administrator must enable Google OAuth on the MetricTrace
  instance, while API setup hints and unavailable-OAuth errors use the same
  safe language. Plugin/chat-routing coverage passed: `16 passed` on Windows
  Python 3.11; scoped Ruff, frontend lint, TypeScript checking, and the
  production build passed.

## Visual evidence routing (2026-12-04)

- Connector recommendations in chat now use the same self-contained official
  provider marks as the connector picker and explicitly distinguish a source
  that is connected-but-off from one that still requires a connection. Opening
  the panel remains an advisory action only; it never enables, connects, or
  queries a provider by itself.
- Evidence-aware capability cards now show whether they are ready for review,
  need approval, need a connection, or need evidence selection. Specialist
  cards disclose their execution context (chat stage, query-evidence analysis,
  or focused workspace) and link to the focused workbench when that is the
  appropriate next step. This makes the selected feature combination visible
  without treating it as an opaque agent decision.
- Frontend lint, TypeScript checking, and the optimized production build passed
  on Windows Node/Next.js after the change.

## Worker correlation boundaries (2026-12-04)

- A public API request ID now flows to its configured private specialist or
  document-evidence worker as a correlation header. The worker records and
  returns the same ID, so a support investigation can join main-service and
  worker logs without disclosing a worker URL, token, payload, or tenant data.
- The request ID is held in a task-local context and reset after each request,
  preventing concurrent investigations from sharing an identifier. Focused
  Ruff and worker/request-size/security regression coverage passed: `18
  passed` on Windows Python 3.11.

## Free-tier worker recovery (2026-12-04)

- A configured isolated worker that returns an HTTP failure, times out, or
  yields an invalid response now enters a short process-local cooldown. During
  that bounded interval MetricTrace goes directly to the same deterministic
  local fallback instead of making every eligible request wait for a sleeping
  Render worker.
- The cooldown is keyed only by the server-configured worker URL, holds no
  tenant payload or credential, resets after a valid worker response, and is
  configurable from one to 300 seconds (15 seconds by default). Focused Ruff
  and worker/specialist/document tests passed: `17 passed` on Windows Python
  3.11.

## Specialist CSV input feedback (2026-12-04)

- The Specialist Workbench's local CSV chooser now gives a visible success
  state after it loads a file into the editable input, and accessible error
  feedback for files larger than 1 MB, non-CSV files, or browser read failures.
  It resets the native chooser after each attempt so the same corrected file
  can be selected again. Direct-workbench files remain browser-local until the
  user explicitly runs the selected read-only skill.
- Frontend lint, TypeScript checking, and the production build passed on
  Windows Node/Next.js. The frontend UI engineering guidance informed the
  visible loading/error states and keyboard-native file control.

## Multi-file upload boundary (2026-12-04)

- Document selection and direct drag-and-drop now enforce a 20 MB combined
  attachment ceiling as well as the existing 10 MB per-file ceiling. This
  leaves headroom below the 24 MB proxy/body limit for multipart framing and
  prevents a multi-file document investigation from failing only after the
  user starts an upload.
- The picker discloses both limits and its error gives the actual combined
  size. Frontend lint, TypeScript checking, and the production build passed on
  Windows Node/Next.js.

## Multi-file evidence visibility (2026-12-04)

- The document-analysis stream already emitted metadata for every companion
  attachment, but the chat only surfaced the primary file. It now renders an
  evidence list for all parsed attachments with their assigned role, format,
  size, document/table context, readiness state, and parsing warning when one
  exists. This list describes the files actually parsed for the current run;
  it does not claim they were queried from a connected database.
- Frontend lint, TypeScript checking, and the production build passed on
  Windows Node/Next.js.

## Multi-file stream contract verification (2026-12-04)

- Added an API regression covering a PDF plus CSV investigation with explicit
  attachment roles. It proves the streamed `attachments.parsed` event preserves
  the upload order, selected role, file type, and readiness state that the chat
  now renders. Focused Ruff and document-intelligence coverage passed: `5
  passed` on Windows Python 3.11.

## Document specialist coverage (2026-12-04)

- The document-investigation stream can delegate to the same specialist
  pipeline as database chat. The document hook now retains its routed
  specialists and their result/execution state, and the chat selects the
  appropriate coverage panel for the active document versus query run. This
  prevents a completed document stream from hiding the specialist evidence
  simply because streaming has ended.
- Frontend lint, TypeScript checking, and the production build passed on
  Windows Node/Next.js. The frontend UI engineering guidance kept the existing
  accessible specialist panel as the single visible execution surface.

## Deployed build identity (2026-12-04)

- System Health now reads the existing safe `/api/v1/version` contract and
  displays the active backend revision, environment, application/API contract
  versions, and Python runtime. It is deliberately read-only and keeps build
  timestamp/credentials/worker URLs out of the dashboard. This lets operators
  distinguish a healthy queue from a stale deployment without equating pushed
  source with deployed code.
- A read-only production check at this time still reports staging revision
  `182b7b458d1c`; no deployment was triggered. Frontend lint, TypeScript
  checking, and the production build passed on Windows Node/Next.js.

## Workspace audit visibility (2026-12-04)

- System Health now surfaces the existing owner-only append-only audit history
  for recent sensitive workspace operations. The UI intentionally displays only
  the operation type, resource category, and timestamp; resource IDs and audit
  metadata remain out of the browser surface. It reuses the established API
  client contract rather than adding a duplicate endpoint wrapper.
- Frontend lint, TypeScript checking, and the production build passed on
  Windows Node/Next.js.

## MCP local resource caps (2026-12-04)

- The local MCP replay/metric execution path now enforces a maximum 60-second
  timeout, four worker threads, a 256 MB authorized-input ceiling, and one of
  four validated DuckDB memory limits (64/128/256/512 MB). Agent-supplied
  settings cannot relax these bounds or inject arbitrary DuckDB configuration.
- Focused Ruff, MCP limit, and stdio protocol coverage passed: `7 passed` on
  Windows Python 3.11.

## Render worker deadline budgeting (2026-12-04)

- Existing isolated Render specialist services remain eligible for server-only
  execution, but each remote specialist call is now capped by the remaining
  chat deadline after reserving time for deterministic local fallback and the
  final evidence-backed answer. This prevents serial free-tier cold starts
  from consuming the complete request budget.
- Focused worker-client, specialist-routing, and specialist API coverage plus
  scoped Ruff passed: `16 passed` on Windows Python 3.11. No Render service,
  environment variable, secret, or deployment was changed.

## DOCX investigation uploads (2026-12-04)

- Chat attachments and the document service now support ordinary `.docx`
  reports through the same deterministic evidence pipeline as PDFs. DOCX ZIP
  containers are checked for required content, encryption, path traversal,
  entry count, decompression size, and compression ratio before XML text/table
  extraction. Word has no stable rendered page boundary in this path, so the
  resulting evidence states that limitation explicitly rather than fabricating
  PDF-like page citations.
- Legacy binary `.doc` and image-only DOCX documents remain rejected or marked
  OCR-required; no unsafe converter or external service was introduced.
- Scoped document/worker tests passed: `10 passed`; frontend lint, TypeScript
  checking, and the production build passed on Windows Node/Next.js.
