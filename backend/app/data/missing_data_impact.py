"""Read-only missing-cell audit over a bounded registered dataset.

No imputation, row deletion, source mutation, missingness-mechanism inference,
or row-value disclosure. Only aggregate counts and schema column names.
"""

from __future__ import annotations

from collections import Counter
from typing import Any


MAX_PATTERN_COLUMNS = 16
MAX_PATTERNS = 10


def _missing(value: Any) -> bool:
    return value is None or value == ""


def missing_data_impact(columns: list[str], rows: list[dict], *, include_patterns: bool = False) -> dict:
    """Count complete rows and potential complete-case exclusion exactly.

    The definition matches the existing profiler: only NULL or empty string
    are missing. Whitespace, malformed numbers and NaN spellings are separate.
    Input is the normalised registered dataset, not an original-file guarantee.
    """
    columns = list(columns)
    total = len(rows)
    counts = dict.fromkeys(columns, 0)
    histogram: Counter[int] = Counter()
    for row in rows:
        missing_count = 0
        for column in columns:
            if _missing(row.get(column)):
                counts[column] += 1
                missing_count += 1
        histogram[missing_count] += 1

    complete = histogram[0]
    incomplete = total - complete
    affected = sorted((c for c in columns if counts[c]), key=lambda c: -counts[c])
    result = {
        "rows_observed": total,
        "columns_observed": len(columns),
        "rows_complete": complete,
        "rows_with_missing": incomplete,
        "rows_all_missing": histogram[len(columns)] if columns else 0,
        "complete_case_retained_pct": 100 * complete / total if total else None,
        "complete_case_excluded_pct": 100 * incomplete / total if total else None,
        "columns_with_missing": len(affected),
        "total_missing_cells": sum(counts.values()),
        "severity": {
            "no_missing": complete,
            "one_missing": histogram[1],
            "two_to_three_missing": histogram[2] + histogram[3],
            "four_or_more_missing": sum(n for k, n in histogram.items() if k >= 4),
        },
        "missing_definition": "NULL or empty string; other invalid values are not treated as missing",
        "interpretation": (
            "Complete-case exclusion is a hypothetical data-loss check, not a recommendation. "
            "These counts do not identify why values are missing or prove missingness is random. "
            "Review affected columns, business rules and upstream sources before any treatment."
        ),
        "source_modified": False,
        "pattern_analysis": None,
    }
    if not include_patterns:
        return result

    selected = affected[:MAX_PATTERN_COLUMNS]
    patterns: Counter[int] = Counter()
    for row in rows:
        mask = 0
        for index, column in enumerate(selected):
            if _missing(row.get(column)):
                mask |= 1 << index
        patterns[mask] += 1
    ranked = sorted(((mask, n) for mask, n in patterns.items() if mask),
                    key=lambda item: (-item[1], item[0]))
    displayed = ranked[:MAX_PATTERNS]
    result["pattern_analysis"] = {
        "columns_considered": selected,
        "columns_omitted": len(affected) - len(selected),
        "scope": "all missing-bearing columns" if len(selected) == len(affected) else "selected missing-bearing columns only",
        "rows_with_selected_missing": total - patterns[0],
        "rows_without_selected_missing": patterns[0],
        "distinct_nonempty_patterns": len(ranked),
        "patterns": [
            {"missing_columns": [column for index, column in enumerate(selected) if mask & (1 << index)],
             "rows": n}
            for mask, n in displayed
        ],
        "other_pattern_rows": sum(n for _, n in ranked[MAX_PATTERNS:]),
        "pattern_limit": MAX_PATTERNS,
    }
    return result
