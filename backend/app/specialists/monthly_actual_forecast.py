"""Bounded actual-only monthly projection using the existing forecasting skill.

The caller supplies observations and their evidence references. This adapter
does not fetch, authenticate or independently verify those references, execute
SQL, infer missing data, or estimate prediction confidence.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
import hashlib
import json
import math
import re
from typing import Any, Awaitable, Callable

from app.specialists.monthly_business_review import _month_label, _month_number, _value

Forecast = Callable[[list[float], int], Awaitable[dict[str, Any]]]
_FIELDS = {"month", "actual", "metric", "unit", "scope", "evidence_id", "kind", "closed", "calendar"}
_EVIDENCE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
_COUNT = {"count", "orders", "customers", "users", "transactions"}


def _label(value: Any) -> str:
    if (not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > 128
            or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError("Use explicit bounded metric, unit and scope labels.")
    return value


def _as_of(value: str) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Supply an explicit UTC as-of date (YYYY-MM-DD).")
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        raise ValueError("Supply a valid UTC as-of date (YYYY-MM-DD).") from None
    if parsed > datetime.now(timezone.utc).date():
        raise ValueError("A future as-of date cannot establish period closure.")
    return parsed


async def _predict(forecast: Forecast, values: list[float], horizon: int) -> list[float]:
    result = await forecast(values, horizon)
    predictions = result.get("forecast") if isinstance(result, dict) else None
    if (not isinstance(predictions, list) or len(predictions) != horizon
            or any(type(v) not in (float, int) or abs(v) > 1e15 or not math.isfinite(v) for v in predictions)):
        raise ValueError("The existing specialist returned no bounded finite projection.")
    return [float(v) for v in predictions]


async def monthly_actual_forecast(
    rows: list[dict[str, Any]],
    metric: str,
    unit: str,
    scope: str,
    as_of_utc: str,
    horizon: int,
    forecast: Forecast,
) -> dict[str, Any]:
    """Project 1–3 months after six or more complete measured UTC months."""
    metric, unit, scope = map(_label, (metric, unit, scope))
    cutoff = _as_of(as_of_utc)
    if type(horizon) is not int or not 1 <= horizon <= 3:
        raise ValueError("Monthly forecast horizon must be an integer from 1 to 3.")
    if not isinstance(rows, list) or not 6 <= len(rows) <= 120:
        raise ValueError("Supply 6–120 measured complete monthly observations.")
    months: list[int] = []
    values: list[float] = []
    observed: list[dict[str, Any]] = []
    evidence_ids: set[str] = set()
    canonical_rows: list[list[str]] = []
    cutoff_month = cutoff.year * 12 + cutoff.month - 1
    for row in rows:
        if not isinstance(row, dict) or set(row) != _FIELDS:
            raise ValueError("Each observation needs exactly the actual, evidence and scope fields.")
        if (row["kind"] != "actual" or row["closed"] is not True or row["calendar"] != "UTC"
                or row["metric"] != metric or row["unit"] != unit or row["scope"] != scope):
            raise ValueError("Only measured, explicitly closed UTC actuals with one metric, unit and scope qualify.")
        month = _month_number(row["month"])
        if month >= cutoff_month or months and month != months[-1] + 1:
            raise ValueError("Months must be strictly ordered, contiguous, unique and closed before the as-of month.")
        evidence = row["evidence_id"]
        if not isinstance(evidence, str) or not _EVIDENCE.fullmatch(evidence) or evidence in evidence_ids:
            raise ValueError("Every observation needs a distinct bounded evidence reference.")
        amount = _value(row["actual"])
        if amount is None:
            raise ValueError("Missing actuals cannot be filled or forecast.")
        if unit.casefold() in _COUNT and (amount < 0 or amount != amount.to_integral_value()):
            raise ValueError("Count observations must be nonnegative whole numbers.")
        months.append(month)
        evidence_ids.add(evidence)
        values.append(float(amount))
        canonical = format(amount.normalize(), "f")
        canonical_rows.append([row["month"], canonical, evidence])
        observed.append({"month": row["month"], "actual": float(amount), "actual_decimal": canonical, "evidence_id": evidence})
    if months[-1] != cutoff_month - 1 or months[-1] + horizon >= 10000 * 12:
        raise ValueError("Supply observations through the last closed UTC month for this as-of date.")

    # Three rolling, one-step out-of-sample evaluations; no holdout leakage.
    # Use the same existing regression method as the future projection.
    holdouts = []
    for index in range(len(values) - 3, len(values)):
        projected = (await _predict(forecast, values[:index], 1))[0]
        baseline = values[index - 1]
        holdouts.append({
            "month": _month_label(months[index]),
            "actual": values[index],
            "actual_decimal": observed[index]["actual_decimal"],
            "evidence_id": observed[index]["evidence_id"],
            "linear_projection": projected,
            "last_value_projection": baseline,
            "linear_absolute_error": abs(values[index] - projected),
            "last_value_absolute_error": abs(values[index] - baseline),
        })
    linear_mae = sum(row["linear_absolute_error"] for row in holdouts) / len(holdouts)
    naive_mae = sum(row["last_value_absolute_error"] for row in holdouts) / len(holdouts)
    future = await _predict(forecast, values, horizon)
    invalid_count = unit.casefold() in _COUNT and any(v < 0 for v in future)
    preferred = "linear_regression" if linear_mae < naive_mae and not invalid_count else "last_value"
    chart = observed + [
        {"month": _month_label(months[-1] + index), "linear_projection": value,
         "last_value_projection": values[-1],
         "preferred_projection": value if preferred == "linear_regression" else values[-1]}
        for index, value in enumerate(future, 1)
    ]
    binding = {
        "version": 1, "metric": metric, "unit": unit, "scope": scope, "calendar": "UTC",
        "as_of_utc": as_of_utc, "horizon": horizon, "actual_rows": canonical_rows,
    }
    limitations = [
        "Evidence references and period closure are caller assertions, not independently verified.",
        "No missing values, targets, partial months, causal drivers, or external sources are used.",
        "Three rolling one-step holdouts are a small historical comparison, not a confidence interval or a multi-step error estimate.",
        "The linear projection uses the existing specialist's rounding; neither method guarantees future accuracy.",
        "Actual decimal strings retain exact supplied values; chart numbers and historical errors use floating-point arithmetic.",
    ]
    if invalid_count:
        limitations.append("Linear projection is negative for a count; last-value is preferred, and the invalid linear result is shown only as a diagnostic.")
    return {
        "kind": "monthly_actual_forecast",
        "metric": metric, "unit": unit, "scope": scope, "calendar": "UTC", "as_of_utc": as_of_utc,
        "horizon": horizon, "observed_months": len(values), "chart": chart,
        "historical_evaluation": {"method": "rolling_one_step_mae", "samples": holdouts,
                                  "linear_mae": linear_mae, "last_value_mae": naive_mae},
        "preferred_method": preferred,
        "evidence_binding_sha256": hashlib.sha256(json.dumps(binding, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
        "limitations": limitations, "source_verification": "caller_supplied_not_verified",
    }
