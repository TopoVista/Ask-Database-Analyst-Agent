"""Deep profiling stage — pure Python, no pandas/numpy.

Fast profile (app.data.profiler) always runs at ingestion.
Deep profile (correlations, outliers, duplicates, candidate keys) on demand.
"""

from __future__ import annotations

import math
import statistics
from typing import Any

from app.data.descriptor import DatasetDescriptor
from app.data.missing_data_impact import missing_data_impact


def _coerce_float(v: Any) -> float | None:
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        number = float(v)
        return number if math.isfinite(number) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _numeric_series(col: str, rows: list[dict]) -> list[float]:
    return [f for r in rows if (f := _coerce_float(r.get(col))) is not None]


def _paired_numeric_series(a: str, b: str, rows: list[dict]) -> tuple[list[float], list[float]]:
    pairs = [(_coerce_float(row.get(a)), _coerce_float(row.get(b))) for row in rows]
    valid = [(left, right) for left, right in pairs if left is not None and right is not None]
    return [left for left, _ in valid], [right for _, right in valid]


def deep_profile(columns: list[str], rows: list[dict], descriptor: DatasetDescriptor) -> DatasetDescriptor:
    # ── Correlations (Pearson, O(n*c^2)) ────────────────────────────────────
    # Clear previous observations before recomputing against the registered rows.
    for key in ("correlations", "correlation_scan", "outliers", "duplicate_rows"):
        descriptor.statistics.pop(key, None)
    descriptor.relationships = [r for r in descriptor.relationships if r.get("kind") != "candidate_primary_key"]
    # Limit pairwise work on a 512 MB service: at most 120 column pairs.
    # Selection and exclusions are explicit; not a representative sample.
    numeric_cols = [c for c in columns if _numeric_series(c, rows)]
    corr_cols = numeric_cols[:16]
    descriptor.statistics["correlation_scan"] = {
        "method": "pearson_pairwise_complete",
        "rows_observed": len(rows),
        "columns_eligible": len(numeric_cols),
        "columns_considered": corr_cols,
        "pairs_considered": len(corr_cols) * (len(corr_cols) - 1) // 2,
        "minimum_absolute_correlation": 0.5,
        "minimum_paired_rows": 3,
        "result_limit": 20,
        "causal_inference": False,
    }
    if len(corr_cols) >= 2:
        pairs: list[dict] = []
        for i, a in enumerate(corr_cols):
            for b in corr_cols[i + 1:]:
                left, right = _paired_numeric_series(a, b, rows)
                r = _pearson(left, right)
                if r is not None and abs(r) > 0.5:
                    pairs.append({"a": a, "b": b, "correlation": round(r, 3),
                                  "paired_rows": len(left), "rows_excluded": len(rows) - len(left)})
        descriptor.statistics["correlations"] = sorted(pairs, key=lambda p: -abs(p["correlation"]))[:20]

    # ── Outliers (IQR) ───────────────────────────────────────────────────────
    outliers: dict[str, int] = {}
    for col in numeric_cols:
        series = _numeric_series(col, rows)
        if len(series) < 8:
            continue
        # Scale before subtraction to avoid overflow on finite extreme values.
        scale = max(abs(v) for v in series) or 1.0
        scaled = [v / scale for v in series]
        q1, q3 = _quantile(scaled, 0.25), _quantile(scaled, 0.75)
        iqr = q3 - q1
        if iqr == 0:
            continue
        lo, hi = q1 - 1.5 * iqr, q3 + 1.5 * iqr
        count = sum(1 for v in scaled if v < lo or v > hi)
        if count:
            outliers[col] = count
    if outliers:
        descriptor.statistics["outliers"] = outliers

    # ── Duplicate rows ───────────────────────────────────────────────────────
    row_keys = [tuple((type(r.get(c)).__name__, str(r.get(c))) for c in columns) for r in rows]
    descriptor.statistics["duplicate_rows"] = len(row_keys) - len(set(row_keys))

    # ── Candidate primary key ────────────────────────────────────────────────
    for col in descriptor.columns:
        values = [r.get(col.name) for r in rows]
        if values and all(v is not None and v != "" for v in values) and len(set((type(v).__name__, str(v)) for v in values)) == len(values):
            descriptor.relationships.append({"kind": "candidate_primary_key", "column": col.name, "rows_observed": len(values)})
            break

    descriptor.deep_profiled = True
    _basic_statistics(columns, rows, descriptor)
    _quality_checks(columns, rows, descriptor)
    return descriptor


# ── Shared helpers ────────────────────────────────────────────────────────────

def _quantile(data: list[float], q: float) -> float:
    s = sorted(data)
    n = len(s)
    idx = q * (n - 1)
    lo, hi = int(idx), min(int(idx) + 1, n - 1)
    return s[lo] + (s[hi] - s[lo]) * (idx - lo)


def _pearson(x: list[float], y: list[float]) -> float | None:
    n = min(len(x), len(y))
    if n < 3:
        return None
    x, y = x[:n], y[:n]
    # Scaling leaves Pearson invariant and prevents overflow in finite data.
    sx, sy = max(abs(v) for v in x) or 1.0, max(abs(v) for v in y) or 1.0
    x, y = [v / sx for v in x], [v / sy for v in y]
    mx, my = math.fsum(x) / n, math.fsum(y) / n
    num = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
    dx = math.sqrt(sum((xi - mx) ** 2 for xi in x))
    dy = math.sqrt(sum((yi - my) ** 2 for yi in y))
    if dx == 0 or dy == 0:
        return None
    denominator = dx * dy
    return max(-1.0, min(1.0, num / denominator)) if denominator > 0 else None


def _assign_column_groups(descriptor: DatasetDescriptor) -> None:
    for col in descriptor.columns:
        st = col.semantic_type
        if st == "temporal":
            descriptor.time_columns.append(col.name)
        elif st in ("geo_lat", "geo_lon"):
            descriptor.geo_columns.append(col.name)
        elif st == "text":
            descriptor.text_columns.append(col.name)
        elif st == "identifier":
            descriptor.identifier_columns.append(col.name)
        elif st == "measure":
            descriptor.measure_columns.append(col.name)
        elif st == "categorical":
            descriptor.categorical_columns.append(col.name)


def _basic_statistics(columns: list[str], rows: list[dict], descriptor: DatasetDescriptor) -> None:
    stats: dict[str, dict[str, Any]] = {}
    descriptor.statistics.pop("numeric_summary", None)
    for col in columns:
        series = _numeric_series(col, rows)
        if not series:
            continue
        n = len(series)
        scale = max(abs(v) for v in series) or 1.0
        normalized = [v / scale for v in series]
        mean = math.fsum(normalized) / n
        std = (math.sqrt(math.fsum((v - mean) ** 2 for v in normalized) / (n - 1)) * scale) if n > 1 else None
        stats[col] = {
            "mean": round(mean * scale, 4),
            "std": round(std, 4) if std is not None and math.isfinite(std) else None,
            "min": min(series),
            "max": max(series),
            "median": round(_quantile(normalized, 0.5) * scale, 4),
            "numeric_rows": n,
            "rows_excluded": len(rows) - n,
        }
    if stats:
        descriptor.statistics["numeric_summary"] = stats


def _quality_checks(columns: list[str], rows: list[dict], descriptor: DatasetDescriptor) -> None:
    report: dict[str, Any] = {}
    # Report current observed values, not stale fast-profile metadata.
    # Missing is NULL/empty string; invalid numeric spellings are separate.
    coverage = []
    for col in columns:
        values = [row.get(col) for row in rows]
        missing = sum(v is None or v == "" for v in values)
        valid = sum(_coerce_float(v) is not None for v in values)
        nonfinite = 0
        for value in values:
            if value is None or value == "" or isinstance(value, bool):
                continue
            try:
                if not math.isfinite(float(value)):
                    nonfinite += 1
            except (TypeError, ValueError, OverflowError):
                continue
        coverage.append({"column": col, "rows_observed": len(rows), "missing_rows": missing,
                         "finite_numeric_rows": valid, "nonfinite_numeric_rows": nonfinite,
                         "other_rows": len(rows) - missing - valid - nonfinite})
    high_missing = [{"column": c["column"], "missing_pct": round(100 * c["missing_rows"] / len(rows), 2)}
                    for c in coverage if rows and 100 * c["missing_rows"] / len(rows) > 40]
    if high_missing:
        report["high_missingness"] = high_missing
    constant = [c for c in columns if len(rows) > 1 and len({(type(r.get(c)).__name__, str(r.get(c))) for r in rows
                                                             if r.get(c) is not None and r.get(c) != ""}) <= 1]
    if constant:
        report["constant_columns"] = constant
    report["column_coverage"] = coverage
    report["missing_definition"] = "NULL or empty string; nonfinite numeric spellings are separate from missing; whitespace is not empty"
    total_cells = len(rows) * len(columns)
    total_missing = sum(c["missing_rows"] for c in coverage)
    report["total_missing"] = total_missing
    report["overall_completeness_pct"] = (
        round((1 - total_missing / total_cells) * 100, 2) if total_cells else 100.0
    )
    report["missing_data_impact"] = missing_data_impact(columns, rows, include_patterns=descriptor.deep_profiled)
    descriptor.quality_report = report


def _infer_dataset_type(descriptor: DatasetDescriptor) -> None:
    if descriptor.time_columns and descriptor.measure_columns:
        descriptor.type = "time_series"
    elif descriptor.text_columns and not descriptor.measure_columns:
        descriptor.type = "text"
    elif descriptor.geo_columns:
        descriptor.type = "geospatial"
    else:
        descriptor.type = "tabular"
