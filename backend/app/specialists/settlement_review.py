"""Bounded, deterministic reconciliation of explicitly selected input rows.

No source discovery, credential access, database query, LLM, worker or persistence.
This is an observation comparator, never a complete-history or ledger certificate.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation, localcontext
import re
from typing import Any

MAX_ROWS = 500
_SLA = timedelta(hours=72)
_AMOUNT = re.compile(r"(?:0|[1-9][0-9]*)(?:\.[0-9]{1,6})?\Z")
_UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z\Z")
_CURRENCY = re.compile(r"[A-Z]{3}\Z")
_PAYMENT_FIELDS = {"payment_id", "amount", "currency", "captured_at"}
_PAYOUT_FIELDS = {"payout_id", "payment_id", "amount", "currency", "settled_at"}


def _instant(value: Any) -> datetime:
    if not isinstance(value, str) or not _UTC.fullmatch(value):
        raise ValueError("Use explicit UTC timestamps, YYYY-MM-DDTHH:MM:SSZ.")
    try:
        return datetime.fromisoformat(value[:-1] + "+00:00")
    except ValueError:
        raise ValueError("Use valid UTC calendar timestamps.") from None


def _amount(value: Any) -> Decimal:
    # String-only prevents browser JSON floating-point conversion from silently
    # destroying decimal precision. Source currency scale is not inferred.
    if not isinstance(value, str) or len(value) > 32 or not _AMOUNT.fullmatch(value):
        raise ValueError("Amounts must be nonnegative exact decimal strings (up to six fractional digits).")
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError("Invalid decimal amount.") from None
    if not amount.is_finite() or amount > Decimal("1000000000000"):
        raise ValueError("Amount exceeds the supported finite decimal range.")
    return amount


def _identifier(value: Any) -> str:
    if not isinstance(value, str) or not value or len(value) > 128 or value != value.strip():
        raise ValueError("Identifiers must be nonempty strings of at most 128 characters.")
    return value


def _currency(value: Any) -> str:
    if not isinstance(value, str) or not _CURRENCY.fullmatch(value):
        raise ValueError("Currency must be an explicit three-letter uppercase code.")
    return value


def _checked(rows: Any, *, payout: bool) -> list[dict[str, Any]]:
    fields = _PAYOUT_FIELDS if payout else _PAYMENT_FIELDS
    records = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict) or row.keys() != fields:
            raise ValueError("Each row must contain exactly the declared feed fields.")
        records.append({
            "row": index,
            "key": _identifier(row["payment_id"]),
            "id": _identifier(row["payout_id"] if payout else row["payment_id"]),
            "amount": _amount(row["amount"]),
            "currency": _currency(row["currency"]),
            "time": _instant(row["settled_at"] if payout else row["captured_at"]),
        })
    return records


def settlement_review(
    payments: list[dict[str, Any]], payouts: list[dict[str, Any]], *,
    window_start: str, window_end: str, observed_through: str,
    confirm_selected_feeds: bool, assert_complete_observation: bool = False,
) -> dict[str, Any]:
    """Review previously selected successful payment and settlement rows only.

    The payment window is half-open; payout observation ends at the explicit,
    exclusive UTC cutoff. Completion status, tenant scope, ingestion coverage,
    transaction history, currency equivalence and provider settlement semantics
    are not independently verified. The caller must select the proper inputs.
    """
    if confirm_selected_feeds is not True or type(assert_complete_observation) is not bool:
        raise ValueError("Explicitly confirm the selected successful-payment and settlement feeds.")
    if not isinstance(payments, list) or not isinstance(payouts, list) or len(payments) + len(payouts) > MAX_ROWS:
        raise ValueError("Combined payment and payout inputs are limited to 500 rows; no partial result.")
    start, end, through = map(_instant, (window_start, window_end, observed_through))
    if not start < end <= through or through > datetime.now(timezone.utc):
        raise ValueError("Select a valid past payment window and observed-through UTC cutoff.")
    pay, settle = _checked(payments, payout=False), _checked(payouts, payout=True)
    if any(not start <= row["time"] < end for row in pay):
        raise ValueError("Payment rows must be filtered to the exact selected window.")
    if any(not start <= row["time"] < through for row in settle):
        raise ValueError("Payout rows must be filtered to the exact selected observation window.")
    payment_groups = defaultdict(list)
    payout_groups = defaultdict(list)
    payout_counts = Counter(row["id"] for row in settle)
    for row in pay:
        payment_groups[row["key"]].append(row)
    for row in settle:
        payout_groups[row["key"]].append(row)
    cases = []
    with localcontext() as ctx:
        ctx.prec = 50  # exact even for maximum sized inputs
        for key, group in payment_groups.items():
            matched = payout_groups.get(key, [])
            case = {
                "payment_rows": [row["row"] for row in group],
                "payout_rows": [row["row"] for row in matched],
                "classification": None, "timing": "unknown", "observed_delta": None,
                "currency": None, "payment_amount": None, "observed_payout_amount": None,
            }
            if len(group) != 1:
                case["classification"] = "ambiguous_duplicate_payment"
            elif any(payout_counts[row["id"]] != 1 for row in matched):
                case["classification"] = "ambiguous_duplicate_payout"
            else:
                payment = group[0]
                case.update(currency=payment["currency"], payment_amount=format(payment["amount"], "f"))
                if any(row["currency"] != payment["currency"] for row in matched):
                    case["classification"] = "currency_mismatch"
                elif any(row["time"] < payment["time"] for row in matched):
                    case["classification"] = "inconsistent_timestamps"
                elif not matched:
                    case["classification"] = "no_observed_payout"
                    if through - payment["time"] <= _SLA:
                        case["timing"] = "right_censored"
                    elif assert_complete_observation:
                        case["timing"] = "overdue_under_caller_coverage_assumption"
                    else:
                        case["timing"] = "coverage_unknown"
                else:
                    total = sum((row["amount"] for row in matched), Decimal(0))
                    difference = total - payment["amount"]
                    case.update(observed_payout_amount=format(total, "f"), observed_delta=format(difference, "f"))
                    if difference == 0:
                        case["classification"] = "observed_exact" if len(matched) == 1 else "observed_split_exact"
                        elapsed = max(row["time"] for row in matched) - payment["time"]
                        case["timing"] = "observed_late" if elapsed > _SLA else "observed_within_sla"
                    else:
                        case["classification"] = "observed_amount_mismatch"
                        # A partial/mismatched amount is not a completed settlement.
                        case["timing"] = "incomplete_or_mismatched"
            cases.append(case)
    unmatched = [row for row in settle if row["key"] not in payment_groups]
    counts = dict(sorted(Counter(case["classification"] for case in cases).items()))
    return {
        "status": "observed_only" if cases or unmatched else "no_observed_rows",
        "certified": False,
        "method": "selected_feed_exact_decimal_reconciliation_v1",
        "scope": {"window_start": window_start, "window_end_exclusive": window_end,
                  "observed_through_exclusive": observed_through, "sla_hours": 72,
                  "coverage": "caller_asserted_not_verified" if assert_complete_observation else "unknown"},
        "coverage": {"payment_rows": len(pay), "payout_rows": len(settle), "payment_key_groups": len(cases),
                     "classification_counts": counts, "unmatched_payout_count": len(unmatched),
                     "duplicate_payout_rows": sum(payout_counts[row["id"]] > 1 for row in settle),
                     "max_combined_source_rows": MAX_ROWS},
        "cases": cases,
        "unmatched_payout_rows": [row["row"] for row in unmatched],
        "limitations": ["Row evidence is one-based position in the selected arrays; identifiers are not returned.",
                        "Observed matches do not certify settlement, full history, source authority or tenant scope.",
                        "Unmatched payouts may refer to payments outside the selected window, not necessarily errors.",
                        "Transfers, fees, refunds, chargebacks and FX are not inferred. Amounts are exact decimal strings.",
                        "No database, provider, worker, or LLM is used. No completeness claim is made."],
    }
