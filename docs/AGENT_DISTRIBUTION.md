# Agent-native distribution

The deterministic attribution algorithm now lives in
`app.domain.attribution`, independent of FastAPI and the frontend. The web
service uses it, `metrictrace_sdk` exposes a typed remote client, and the CLI
uses the same function for local A/B/C/D calculation.

```powershell
cd backend
python -m metrictrace_sdk.cli attribute --a 2400000 --b 2100000 --c 2220000 --d 1800000
python -m metrictrace_sdk.cli replay --api-url https://metrictrace.example --token <token> --workspace-id <id> --old-version-id <id> --new-version-id <id> --old-definition-id <id> --new-definition-id <id>
```

The CLI prints one JSON object and exits `0` for success, `2` for invalid
local values, `3` for a remote API error and `1` for an unexpected failure.

`metrictrace_sdk.mcp_server` is an optional stdio MCP server. It exposes only
implemented capabilities: SQL validation; local dataset inspection, diff,
contract evaluation, regression checks, join audits and four-cell replay;
static lineage inspection/definition comparison; replay-report verification;
and authenticated remote lineage inspection. Local data tools require explicit
`METRICTRACE_ALLOWED_DATA_DIRS`; remote lineage requires a configured API URL
and token. No placeholder MCP tools are shipped.

Local MCP execution is deliberately constrained for single-service operation:
callers may request at most 60 seconds, four threads, and a 64/128/256/512 MB
DuckDB memory limit. Authorized input is capped at 256 MB; unsupported values
are rejected rather than being passed through to the worker.

The `skills/` tree is a local, portable skill source tree. It is not evidence
of Agensi compatibility or approval. Agensi requirements were rechecked on
2026-11-29 and are recorded in
`release/agensi/MARKETPLACE_RECHECK_2026-11-29.md`; its current public Terms
describe delivery through a connected signed-in agent, while its public
creator examples do not prove local-script compatibility for every host. The
frozen Historical Metric Debugger 0.1.0 archive has a documented release gate
and must not be submitted unchanged. No submission is performed by this
repository.

## Local historical debugger

No API, Docker, AI key or database is required for a local file replay:

```powershell
python -m metrictrace_sdk.cli local-replay --old-dataset ../demo/local-old.csv --new-dataset ../demo/local-new.csv --old-sql "SELECT SUM(amount_inr) FROM source_data WHERE status = 'paid'" --new-sql "SELECT SUM(amount_inr) FROM source_data WHERE status = 'paid' AND channel <> 'marketplace'"
```

The execution process accepts only explicit CSV/Parquet paths, uses trusted
`source_data` registration, validates read-only SQL, applies DuckDB memory and
thread limits, and is terminated after its wall-clock deadline. This is bounded
process isolation, not a complete operating-system security sandbox.
