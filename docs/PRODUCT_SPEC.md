# MetricTrace product specification

MetricTrace is a time-travel debugger for business metrics. It reproduces a
metric from exact historical inputs, distinguishes data movement from
definition movement, and exposes the evidence used for that conclusion.

## Implemented scope

- Workspace-scoped authorization, immutable audit evidence, and explicit
  writer/owner controls for state-changing MetricTrace actions.
- PostgreSQL source discovery and bounded repeatable-read snapshot capture to
  Parquet, with content-hashed manifests backed by local development storage
  or a configured S3-compatible object store.
- Versioned metric definitions guarded by the shared AST read-only SQL
  validator, which is used by the website, SDK, CLI, MCP tools, regression
  controls, and deterministic security audit.
- Four-way replay of old/new datasets crossed with old/new definitions,
  symmetric attribution that verifies its reconciliation, durable queueing,
  cancellation fencing, decision receipts, and bounded observation history.
- Tenant-scoped dataset diff, SQL regression, join audit, contracts, static
  lineage, incident evidence, shadow gates, and deterministic investigation
  reports over authorized immutable evidence.
- Local-first typed Python SDK, JSON-first CLI, and stdio MCP server, plus
  optional isolated specialist workers with bounded local fallback.
- Document ingestion for PDF, DOCX, CSV, Parquet, JSON, SQL, and text; structured
  evidence is used only after prompt-injection screening and ownership checks.

## Explicitly not implemented

MetricTrace does not create PostgreSQL replication slots, consume WAL, apply
CDC row changes, or provide row-level bitemporal querying. Its CDC surface
validates bounded event metadata and checkpoints only. It does not provide
catalog lineage, runtime-plan lineage, dynamic-SQL lineage, or row-level
lineage.

OCR for scanned/encrypted PDFs and image-only DOCX files, legacy binary `.doc`
conversion, remote replay re-execution, distributed-worker
capacity measurement, OpenTelemetry export, non-Slack notification targets,
and an external production-SLO/retention system remain unimplemented. Live
PostgreSQL and MinIO validation is environment-gated; source support must not
be represented as a tested hosted deployment until those services are
configured and observed.

## Operational boundaries

Hosted deployments require an explicit durable object-storage configuration
and a reachable metadata database. The API's `/ready` endpoint verifies the
metadata database; `/health` identifies the deployed revision when the host
supplies a safe build identifier. These endpoints are liveness/readiness
signals, not proof of historical-data custody, worker capacity, or service
level objectives.
