# MetricTrace — Metric Definition Reviewer

An evidence-backed local reviewer for a baseline and candidate metric SQL
definition. It validates both queries, runs them against one explicitly
authorized CSV or Parquet file, and returns observed values, SQL differences,
explicit gate results, and a deterministic fingerprint.

- Version: release candidate 0.2.0
- Execution model: local-first standalone Python script
- Supported formats: CSV and Parquet
- AI API key required: no
- Validated environment: Windows, Python 3.11
- Dependencies: `duckdb==1.1.3`, `sqlglot==25.31.4`
