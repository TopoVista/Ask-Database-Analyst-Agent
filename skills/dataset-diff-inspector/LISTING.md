# MetricTrace — Dataset Diff Inspector

A deterministic local CSV/Parquet comparison tool that validates stable keys
before reporting record changes, or explicitly uses multiset semantics when
keys are unavailable. It returns structured JSON with schema changes, bounded
change records, and a reproducibility fingerprint.

## Buyer-facing disclosure

- Version: release candidate 0.2.0
- Execution model: local-first standalone Python script
- Supported formats: CSV and Parquet
- AI API key required: no
- Validated environment: Windows, Python 3.11
- Dependencies installed by buyer: `duckdb==1.1.3`, `sqlglot==25.31.4`

The tool does not access the network, modify source data, inspect undeclared
paths, or infer row correspondence without a valid stable key.
