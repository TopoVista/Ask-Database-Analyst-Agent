# MetricTrace — SQL Join Auditor

Commercial skill material for evidence-backed local SQL join-cardinality
inspection. It detects actual duplicate key groups, nulls, unmatched rows,
joined row counts, supported aggregate context, and possible amplification
signals. It does not guess results for unsupported join syntax.

## Install

In a Windows Python 3.11 environment, install the two declared dependencies:

```bash
pip install -r requirements.txt
```

Copy this directory into a skill-compatible host, then run
`scripts/run_join_audit.py` with an explicitly authorized CSV/Parquet
manifest, SQL file, and one or more `--allow-root` directories. No AI API key
is required. Only Windows Python 3.11 is validated; Linux and macOS are not
claimed as tested.

The runner is generated from MetricTrace's shared deterministic core by
`release/build_sql_join_auditor.py`; do not edit it directly.

## Test

From the repository's `backend` directory with development dependencies
installed:

```bash
python -m pytest app/tests/test_join_audit.py app/tests/test_sql_join_auditor_generator.py -q
```

The generated standalone runner is also validated from a temporary extraction
directory. It requires no MetricTrace installation.

## License

The shared MetricTrace engine is MIT licensed. This original premium skill
material is separately licensed; see `COMMERCIAL_NOTICE.md`.
