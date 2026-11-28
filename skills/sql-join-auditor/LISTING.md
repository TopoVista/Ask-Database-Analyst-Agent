# MetricTrace — SQL Join Auditor

An evidence-backed local SQL join-cardinality auditor for approved CSV and
Parquet data. It returns stable JSON with duplicate-key profiles, unmatched
row counts, join cardinality, aggregate context, explicit unsupported-shape
uncertainty, and a reproducibility fingerprint.

## Buyer-facing disclosure

- Version: release candidate 0.2.0
- Execution model: local-first standalone Python script
- Supported formats: CSV and Parquet
- AI API key required: no
- Validated environment: Windows, Python 3.11
- Dependencies installed by buyer: `duckdb==1.1.3`, `sqlglot==25.31.4`

Use it when a direct equality join may be duplicating records, dropping
matches, or inflating an aggregate. It does not access the network, modify
source data, inspect undeclared paths, or claim that an observed cardinality
pattern is a business defect.
