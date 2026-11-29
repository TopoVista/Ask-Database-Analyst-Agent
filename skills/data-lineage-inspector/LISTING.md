# MetricTrace — Static Data Lineage Inspector

A conservative local SQL lineage analyzer for explicitly authorized logical
tables. It reports source dependencies, CTEs, output expressions,
transformations, uncertainty, and deterministic fingerprints without reading
data or accessing a network service.

- Version: release candidate 0.2.0
- Execution model: local-first standalone Python script
- AI API key required: no
- Validated environment: Windows, Python 3.11
- Dependency: `sqlglot==25.31.4`
