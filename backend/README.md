# MetricTrace Lite

MetricTrace Lite is a local, deterministic historical metric replay package. It runs four SQL cells across two authorized CSV or Parquet dataset versions and attributes the numerical change to data, definition, and their interaction.

## Install from a local artifact

```bash
python -m pip install metrictrace_lite-0.2.0rc1-py3-none-any.whl
metrictrace demo
```

Python 3.11+ is required. Core installation includes DuckDB and SQLGlot only. Install `metrictrace-lite[mcp]` for the optional local MCP server and `metrictrace-lite[remote]` for authenticated Platform API access.

## Local replay

```bash
metrictrace local-replay --old-dataset old.csv --new-dataset new.csv \
  --old-sql-file old.sql --new-sql-file new.sql --output replay.json
metrictrace verify-report --report replay.json
```

Use `metrictrace --help` for manifest, schema inspection, Markdown, parameter, timeout, and resource-limit options. Local mode does not require Docker, a hosted database, an API key, or network access. Uninstall with `python -m pip uninstall metrictrace-lite`.

### Exact decimal CSV inputs

DuckDB's CSV inference may convert monetary values to floating point before a SQL cast.
For exact fixed-point values, declare the schema at input time:

```bash
metrictrace local-replay --old-dataset old.csv --new-dataset new.csv \
  --old-sql-file old.sql --new-sql-file new.sql \
  --csv-decimal-types '{"source_data":{"amount_inr":"DECIMAL(38,2)"}}' \
  --output replay.json
```

The schema keys are logical table names; values map column names to exact
DECIMAL precision and scale. Inferred floating-point CSV columns are rejected
by default. Approximate scientific inputs can be deliberately admitted using
`--allow-approximate-csv`. The flag also permits approximate SQL arithmetic and Parquet numeric sources; alias `--allow-approximate-numeric`. Reports label this mode approximate-permitted; it is not exact money. Default local replay admits a conservative numeric SQL subset: native integer/DECIMAL data, sums, counts, min/max, filters and ordinary joins. It refuses // and /, power, FLOOR/CEIL/ROUND and EXTRACT overloads, UHUGEINT casts/data, float results/data, sampling and non-numeric scalars because DuckDB implicit promotion can lose precision. Explicit CAST and fixed-point scale operations retain DuckDB quantization/overflow semantics; bounded exact mode is not a proof of arbitrary mathematical SQL correctness. Unsupported operations may require a redesigned typed query or explicit approximate mode. Report schema 1.1 checks nested evidence bindings; legacy 1.0 requires fresh execution. Verification is unsigned content/math verification, not authenticated provenance. Reproduce the report with the same numeric policy.
A decimal schema preserves stored values, but arbitrary SQL arithmetic (e.g.
division or averages returning DOUBLE) can still be approximate; use an
appropriate documented metric definition. No claim of exact arbitrary SQL
arithmetic or causal inference is made.

Four-way local replay pins private bounded copies of the authorized inputs,
uses those bytes for all four cells and records their content digests. Report
creation refuses if the supplied original identities differ from those copies.
Storage is temporary, not an authenticated chain of custody. Verification
recomputes the arithmetic as well as the digest; reproduction separately
reruns SQL against the matching authorized files.

## Security and limits

Only explicitly declared CSV/Parquet files and logical tables are registered. SQL file readers, URLs, extensions, attachments, and undeclared tables are rejected. Process and DuckDB limits are best-effort protections, not a full operating-system sandbox; use an isolated account for untrusted files or SQL.

Windows execution has been tested in this repository. The package targets Python 3.11+ on Windows and Linux; Linux and macOS need separate release validation before being claimed as tested.

### MCP host capability and connector boundaries

Call `get_capability_status` for configuration presence only: it does not probe authentication, expose tokens/paths, or imply a live Google/Agensi connection. MCP tool annotations are UI hints, not authorization. The three remote mutation tools (snapshot capture, queued replay, persisted contracts) refuse calls until the operator explicitly configures `METRICTRACE_ALLOW_REMOTE_WRITES=true` in the host and the individual invocation has `confirm=true`. A model-provided flag is not independent human approval; the host must obtain that approval. Local read-only operations do not need remote configuration.

Google Workspace connectors are separately authenticated REST routes. Sheets reads require a closed A1 cell/rectangle of at most 50 rows and 26 columns; provider bytes and duration are bounded. This is a bounded preview, not an immutable snapshot or exact financial replay. Drive search returns file metadata only, not document contents. No provider calls occur for invalid Sheets/Drive preview parameters.
