# MetricTrace — Decision Evidence Verifier

Validate a local MetricTrace replay report's canonical digest, required four
cells, and arithmetic reconciliation; optionally re-execute the report only
after exact input files, SQL definitions, and parameters match receipt
evidence. It distinguishes integrity from authorship, provenance, and custody.

- Version: release candidate 0.2.0
- Execution model: local-first standalone Python script
- Supported formats: CSV and Parquet
- AI API key required: no
- Validated environment: Windows, Python 3.11
- Dependencies: `duckdb==1.1.3`, `sqlglot==25.31.4`
