# MetricTrace — Dataset Diff Inspector

Commercial skill material for deterministic, key-aware local CSV/Parquet
comparison. It identifies schema changes, validates stable keys, reports
inserted/deleted/modified rows when keys are valid, and uses honest multiset
semantics without keys.

## Install

In a Windows Python 3.11 environment, install the two declared dependencies:

```bash
pip install -r requirements.txt
```

Copy this directory into an agent host that supports `SKILL.md`, then run
`scripts/run_dataset_diff.py` with both explicit input files and one or more
`--allow-root` directories. No AI API key is required. The validated
environment is Windows Python 3.11; Linux and macOS have not been validated.

The runner is generated from MetricTrace's shared deterministic core by
`release/build_dataset_diff_inspector.py`; do not edit it directly.

## Test

From the repository's `backend` directory with development dependencies:

```bash
python -m pytest app/tests/test_dataset_diff.py app/tests/test_dataset_diff_inspector_generator.py -q
```

The generated standalone runner is validated from a freshly extracted release
archive. It requires no MetricTrace installation.

## License

The shared MetricTrace engine is MIT licensed. This original premium skill
material is separately licensed; see `COMMERCIAL_NOTICE.md`.
