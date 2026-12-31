# Dormant authored-definition foundation (draft, not enabled)

**Do not merge/deploy or call the authoring service from any production route before the consumer-enforcement phase.** This slice deliberately adds no endpoint, UI, route, provider call, job, source write, or migration to a live environment.

## Boundary
- The existing definitions, hashes and lifecycle states are unchanged. A separate one-to-one provenance row binds each new definition to its owner, workspace, reference source/version/content hash, declared table/grain/report interval, typed template, request hash and creator. A missing provenance row is legacy, not implicitly authenticated evidence.
- First baseline must be explicitly attested as an existing reported rule; recording it active initializes an isolated metric, **not** a truth assertion or promotion. Subsequent versions are candidates only. No separation-of-duty policy or automatic activation is introduced.
- Owner-only command serializes on the PostgreSQL workspace row, enforces expected latest version, and uses a unique workspace request key/digest for retries. Same request by same actor returns the same definition; changed input rejects. Existing legacy metric names cannot be silently converted.
- Validator supports one server-captured PostgreSQL logical table, COUNT(*) or SUM(exact numeric column), optional equality on a text field. SQL is generated from typed inputs using SQL AST and validated under the same metric SDK validator. Column types and logical table names come from retained capture metadata, not caller-supplied allowlists. No data query or manifest object read occurs during authoring. Declared report dates and grain are owner assertions, not validated source-row coverage; the generated expression aggregates the captured table and does not impose dates. Static validation does not establish runtime scalar behavior or correctness.
- No arbitrary SQL, provider, uploaded file, customer DB connection, capture, replay, observation, shadow, or scheduling operation is initiated. SQLite is deliberately not supported by the authoring command because it does not enforce the PostgreSQL row lock.
- Legacy normalized_sql_hash behavior stays untouched for compatibility; it is not a semantic equality assertion or dedup key. The canonical request/template digests are independent.

## Required before public exposure
1. Enforce the authored definition binding at every consumer: replay (both versions), observations/schedules and workers, shadow run/promotion, lineage and receipts/exports. Validate actual authorized manifest, source identity, logical table and expected schema at use. Fail closed on unknown, missing or mismatching metadata. Include provenance in new receipts without rewriting legacy ones.
2. Decide and test the explicit report interval/grain contract: the current scope is a user-attested declaration only. Do not claim the data matches that interval until evidence verification exists. Define retention/deletion policies for restrictive provenance foreign keys before enabling writes.
3. Ensure no path can bypass creator/version scope; review lifecycle concurrency with existing promotion and account revoke behavior. No authoring endpoint until this is resolved. UI must state unavailable in current product.
4. Independently review database migration diff, ownership, append semantics, existing receipt compatibility, Postgres concurrency and failure cases. Then separately design authorized UI, user confirmation, accessible static-validation errors, and real browser tests. No pricing/model or live work required.

## Verification
New isolated password-protected PostgreSQL 15 cluster on 127.0.0.1, newly initialized throwaway database: full Alembic upgrade 001–025 passed; 12 pure tests plus 1 real PG integration test passed (13 total). Concurrent identical requests resolve exactly once; concurrent different candidates with same expected version yield one winner and one conflict. Synthetic owner/cross-workspace/viewer checks; immutable prior version, legacy unchanged, retained scope, no durable jobs/source mutation. Cluster stopped and removed. Tests are opt-in through a named loopback throwaway DSN; never point at a production database.

Existing synthetic API/replay regression: 31/31 passed (test_metrictrace.py and test_async_replay.py). No frontend/UI changed. No deployment performed.
