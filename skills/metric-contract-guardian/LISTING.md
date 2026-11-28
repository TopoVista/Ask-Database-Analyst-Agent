# MetricTrace — Metric Contract Guardian

A deterministic local contract evaluator for approved CSV and Parquet data.
It returns evidence for declarative quality rules, an explicit mandatory-gate
verdict, and a reproducibility fingerprint without needing an AI key or a
hosted account.

- Version: release candidate 0.2.0
- Execution model: local-first standalone Python script
- Supported formats: CSV and Parquet
- AI API key required: no
- Validated environment: Windows, Python 3.11
- Dependencies: `duckdb==1.1.3`, `sqlglot==25.31.4`
