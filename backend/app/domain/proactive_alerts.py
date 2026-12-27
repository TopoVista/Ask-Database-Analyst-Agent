"""Bounded, deterministic evaluation of owner-configured KPI watch rules.

No model, SQL generation, provider calls, or external side effects occur here.
The durable observation is the reviewable notification draft.
"""
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

_OPERATORS = {"above", "below"}
_DESTINATIONS = {"in_app", "self_email_draft", "self_calendar_draft"}


def _number(value: object) -> Decimal:
    if isinstance(value, bool) or len(str(value)) > 128:
        raise ValueError("Provide a finite decimal number.")
    try:
        number = Decimal(str(value))
    except (ValueError, InvalidOperation) as exc:
        raise ValueError("Provide a finite decimal number.") from exc
    if not number.is_finite() or (number and abs(number.adjusted()) > 100):
        raise ValueError("Provide a bounded finite decimal number.")
    return number


def build_policy(operator: str, threshold: str, max_age_seconds: int, destination: str) -> dict:
    if operator not in _OPERATORS or destination not in _DESTINATIONS:
        raise ValueError("Unsupported alert rule or destination.")
    if type(max_age_seconds) is not int or not 300 <= max_age_seconds <= 2_592_000:
        raise ValueError("Maximum evidence age must be between 5 minutes and 30 days.")
    return {"operator": operator, "threshold": str(_number(threshold)), "max_age_seconds": max_age_seconds, "destination": destination}


def evaluate_watch(
    policy: dict | None, result: str | None, snapshot_at: datetime | None, now: datetime,
    *, enabled: bool, already_evaluated: bool, evidence: dict[str, Any]
) -> dict[str, Any]:
    """Evaluate one scalar once; never infer causes from a single snapshot."""
    base = {"code": "proactive_watch", "rounds": 1, "external_delivery": "not_attempted"}
    if not policy or not enabled:
        return {**base, "status": "disabled"}
    if already_evaluated:
        return {**base, "status": "duplicate_snapshot"}
    # Normalize persisted naive SQLite timestamps as UTC.
    if snapshot_at is None:
        return {**base, "status": "missing_evidence"}
    snapshot_at = snapshot_at if snapshot_at.tzinfo else snapshot_at.replace(tzinfo=timezone.utc)
    age = (now - snapshot_at).total_seconds()
    if age < 0 or age > policy["max_age_seconds"]:
        return {**base, "status": "stale_evidence", "evidence": evidence}
    try:
        number = _number(result)
        threshold = _number(policy["threshold"])
    except ValueError:
        return {**base, "status": "missing_evidence", "evidence": evidence}
    triggered = number > threshold if policy["operator"] == "above" else number < threshold
    record = {**base, "status": "threshold_breached" if triggered else "within_threshold",
              "evidence": evidence, "value": str(number), "threshold": str(threshold),
              "operator": policy["operator"]}
    if triggered:
        destination = policy["destination"]
        record["draft"] = {
            "destination": destination,
            "requested_by_user_id": policy.get("requested_by_user_id"),
            "status": "ready_in_app" if destination == "in_app" else "awaiting_verified_self_delivery",
            "title": "KPI threshold breached",
            "body": f"Observed {number}; configured threshold {policy['operator']} {threshold}. Review the exact snapshot. This is not evidence of causation.",
        }
    return record
