# MetricTrace — SQL Safety Auditor

Local-first deterministic validation for one read-only metric SQL statement
against an explicit logical-table allow-list. It rejects writes, multiple
statements, undeclared tables, external readers, URLs, extension operations,
attachments and environment access before query execution.

- Version: release candidate 0.2.0
- Execution model: local-first standalone Python script
- AI API key required: no
- Validated environment: Windows, Python 3.11
- Dependency: `sqlglot==25.31.4`
