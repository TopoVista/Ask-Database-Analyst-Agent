"""Deterministic monthly actual/target review of explicitly supplied rows.

Callers must supply one observation per calendar month per series, already
aggregated with a common fiscal/calendar definition, metric, unit and scope.
The review never infers a missing value, aggregates duplicates, or makes
forecast/causality claims. Evidence references are indexes in supplied arrays.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any

MAX_MONTHS = 120
MAX_ROWS_PER_SERIES = 500
_MAX_VALUE = Decimal("1000000000000")
_MAX_DECIMALS = Decimal("0.000001")
_MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])\Z")
_NUMBER = re.compile(r"[+-]?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)\Z")


def _month_number(value: Any) -> int:
    if not isinstance(value, str) or not _MONTH.fullmatch(value) or value[:4] == "0000":
        raise ValueError("Months must be YYYY-MM calendar labels (years 0001–9999). Aggregate daily records first.")
    return int(value[:4]) * 12 + int(value[5:]) - 1


def _month_label(value: int) -> str:
    year, offset = divmod(value, 12)
    return f"{year:04d}-{offset + 1:02d}"


def _checked_column(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 128:
        raise ValueError("Column names must be non-empty and at most 128 characters.")
    return value


def _value(value: Any) -> Decimal | None:
    if value is None:
        return None
    # Do not treat booleans, formatted currency, percentages or arbitrary text as metrics.
    if type(value) in (int, float):
        if type(value) is int and abs(value) > _MAX_VALUE:
            raise ValueError("Metric magnitude exceeds the supported range (1e12).")
        raw = str(value)
    elif isinstance(value, str) and len(value) <= 32 and _NUMBER.fullmatch(value):
        raw = value
    else:
        raise ValueError("Metric values must be numbers, plain decimal strings, or null.")
    try:
        parsed = Decimal(raw)
        if not parsed.is_finite() or abs(parsed) > _MAX_VALUE or parsed != parsed.quantize(_MAX_DECIMALS):
            raise ValueError("Metrics must be finite, at most 1e12 in magnitude and have no more than six decimal places.")
        return parsed
    except InvalidOperation as exc:
        raise ValueError("Metric value is outside the supported decimal range.") from exc


def _series(rows: Any, period_column: str, value_column: str, name: str) -> dict[int, tuple[Decimal | None, int]]:
    if not isinstance(rows, list) or len(rows) > MAX_ROWS_PER_SERIES:
        raise ValueError(f"{name} must be a list of at most {MAX_ROWS_PER_SERIES} monthly rows.")
    result: dict[int, tuple[Decimal | None, int]] = {}
    for index, row in enumerate(rows, start=1):
        if not isinstance(row, dict) or period_column not in row or value_column not in row:
            raise ValueError(f"{name} row {index} is missing the required period or metric column.")
        month = _month_number(row[period_column])
        if month in result:
            raise ValueError(f"Duplicate {name} month {_month_label(month)}; supply one aggregated row per month.")
        result[month] = (_value(row[value_column]), index)
    return result


def _number(value: Decimal | None) -> float | None:
    # JSON-compatible number; all arithmetic is performed before conversion.
    return None if value is None else float(value.quantize(_MAX_DECIMALS))


def _pct_change(value: Decimal | None, baseline: Decimal | None) -> Decimal | None:
    if value is None or baseline is None or baseline <= 0:
        return None
    return (value - baseline) / baseline * 100


def monthly_business_review(
    rows: list[dict[str, Any]],
    targets: list[dict[str, Any]],
    period_column: str = "month",
    actual_column: str = "actual",
    target_column: str = "target",
    start_month: str = "",
    end_month: str = "",
    target_period_column: str = "",
) -> dict[str, Any]:
    """Join separate monthly series on a complete calendar, with audit references."""
    with localcontext() as context:
        context.prec = 50
        period_column = _checked_column(period_column)
        target_period_column = _checked_column(period_column if target_period_column == "" else target_period_column)
        actual_column = _checked_column(actual_column)
        target_column = _checked_column(target_column)
        if period_column == actual_column or target_period_column == target_column:
            raise ValueError("Period and metric columns must differ within each series.")
        actual = _series(rows, period_column, actual_column, "Actual")
        target = _series(targets, target_period_column, target_column, "Target")
        observed_months = actual.keys() | target.keys()
        if not observed_months:
            raise ValueError("Provide at least one actual or target row.")
        first = _month_number(start_month) if start_month != "" else min(observed_months)
        last = _month_number(end_month) if end_month != "" else max(observed_months)
        if first > last or last - first + 1 > MAX_MONTHS:
            raise ValueError(f"Choose a valid review range spanning at most {MAX_MONTHS} months.")
        # Explicit range cannot silently discard supplied records.
        if any(not first <= month <= last for month in observed_months):
            raise ValueError("Review range excludes supplied months; filter the input explicitly.")
        timeline: list[dict[str, Any]] = []
        for month in range(first, last + 1):
            value, actual_index = actual.get(month, (None, None))
            goal, target_index = target.get(month, (None, None))
            previous, previous_index = actual.get(month - 1, (None, None))
            trailing = [actual.get(index, (None, None)) for index in range(month - 2, month + 1)]
            contiguous = all(point[0] is not None for point in trailing)
            trailing_mean = sum((point[0] for point in trailing), Decimal(0)) / 3 if contiguous else None
            # Net change over three complete calendar observations, not a statistical forecast.
            trailing_change = trailing[-1][0] - trailing[0][0] if contiguous else None
            timeline.append({
                "month": _month_label(month),
                "actual": _number(value),
                "target": _number(goal),
                "actual_status": "missing_row" if actual_index is None else "missing_value" if value is None else "observed",
                "target_status": "missing_row" if target_index is None else "missing_value" if goal is None else "observed",
                "actual_minus_target": _number(value - goal) if value is not None and goal is not None else None,
                "target_variance_pct": _number(_pct_change(value, goal)),
                "mom_change": _number(value - previous) if value is not None and previous is not None else None,
                "mom_change_pct": _number(_pct_change(value, previous)),
                "trailing_3mo_mean": _number(trailing_mean),
                "trailing_3mo_net_change": _number(trailing_change),
                "trailing_3mo_net_direction": None if trailing_change is None else "increasing" if trailing_change > 0 else "decreasing" if trailing_change < 0 else "flat_net_change",
                "evidence": {"actual_row": actual_index, "target_row": target_index, "previous_actual_row": previous_index,
                             "trailing_actual_rows": [point[1] for point in trailing] if contiguous else None},
            })
        gaps = [(month, actual[month][0] - target[month][0]) for month in actual.keys() & target.keys()
                if actual[month][0] is not None and target[month][0] is not None]
        # Stable tie-break: most recent month with the same absolute gap.
        largest_gap = max(gaps, key=lambda pair: (abs(pair[1]), pair[0])) if gaps else None
        latest_observed = next((row for row in reversed(timeline) if row["actual_status"] == "observed"), None)
        return {
            "status": "success",
            "method": "calendar_month_outer_join_v1",
            "months": timeline,
            "summary": {
                "latest_review_month": timeline[-1]["month"],
                "latest_actual_month": latest_observed["month"] if latest_observed else None,
                "latest_actual": latest_observed["actual"] if latest_observed else None,
                "largest_absolute_target_gap_month": _month_label(largest_gap[0]) if largest_gap else None,
                "largest_absolute_target_gap_signed": _number(largest_gap[1]) if largest_gap else None,
                "summary_scope": "Observed supplied months only; compare coverage before interpreting changes.",
            },
            "coverage": {
                "start_month": _month_label(first), "end_month": _month_label(last), "expected_months": len(timeline),
                "actual_observed_months": sum(row["actual_status"] == "observed" for row in timeline),
                "target_observed_months": sum(row["target_status"] == "observed" for row in timeline),
                "comparable_months": sum(row["actual_status"] == row["target_status"] == "observed" for row in timeline),
                "actual_input_rows": len(rows), "target_input_rows": len(targets),
            },
            "evidence": {"actual_period_column": period_column, "actual_column": actual_column,
                         "target_period_column": target_period_column, "target_column": target_column,
                         "row_reference": "One-based position in the supplied actual/target array; not independent source verification."},
            "limits": {"max_months": MAX_MONTHS, "max_input_rows_per_series": MAX_ROWS_PER_SERIES, "derived_decimal_places": 6},
            "interpretation": [
                "Actuals and targets must describe the same metric, scope and unit; the caller must verify that correspondence and source permission.",
                "Missing rows or null observations are not zeros. No values are imputed.",
                "Percentage changes are relative to a positive comparison baseline; otherwise null. Absolute differences may remain available.",
                "Trailing statistics require three contiguous observed calendar months. Net change is descriptive, not a forecast or causal estimate.",
                "A positive target variance means actual exceeds target numerically, not necessarily a favorable business outcome.",
                "Numbers are rounded to six decimal places; do not use this review as a monetary ledger.",
            ],
        }
