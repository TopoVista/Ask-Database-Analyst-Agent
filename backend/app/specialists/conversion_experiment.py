"""Bounded, aggregate-only two-arm conversion review. No data access or LLM.

Independent-binomial risk-difference interval: Newcombe hybrid Wilson (method
10, without continuity correction, PMID 9595617).
Two-sided pooled two-proportion z test: NIST TN 2106, section 2.1.1.
"""

from __future__ import annotations

import math
from statistics import NormalDist

MAX_VISITORS = 1_000_000_000
ALPHA = 0.05
Z = NormalDist().inv_cdf(1.0 - ALPHA / 2.0)
MIN_EXPECTED = 10


def _count(value: int, name: str, minimum: int) -> int:
    if type(value) is not int or not minimum <= value <= MAX_VISITORS:
        raise ValueError(f"{name} must be a whole number between {minimum} and {MAX_VISITORS}.")
    return value


def _wilson(successes: int, total: int) -> tuple[float, float]:
    rate = successes / total
    z2 = Z * Z
    denominator = 1.0 + z2 / total
    center = (rate + z2 / (2 * total)) / denominator
    radius = Z * math.sqrt(rate * (1 - rate) / total + z2 / (4 * total**2)) / denominator
    return max(0.0, min(rate, center - radius)), min(1.0, max(rate, center + radius))


def conversion_experiment_review(
    control_visitors: int,
    control_successes: int,
    variant_visitors: int,
    variant_successes: int,
    practical_threshold_pp: float,
    randomized_assignment: bool = False,
    independent_unique_units: bool = False,
    fixed_horizon_single_outcome: bool = False,
    complete_comparable_measurement: bool = False,
) -> dict:
    """Review one binary conversion per unique randomized unit, fixed horizon."""
    c_n = _count(control_visitors, "Control visitors", 1)
    c_x = _count(control_successes, "Control successes", 0)
    v_n = _count(variant_visitors, "Variant visitors", 1)
    v_x = _count(variant_successes, "Variant successes", 0)
    if c_x > c_n or v_x > v_n:
        raise ValueError("Successes cannot exceed visitors in either arm.")
    if (type(practical_threshold_pp) not in (int, float)
            or not 0 < practical_threshold_pp <= 100
            or not math.isfinite(practical_threshold_pp)):
        raise ValueError("Practical threshold must be finite, greater than zero, and at most 100 percentage points.")
    assumptions = {
        "randomized_assignment": randomized_assignment,
        "independent_unique_units": independent_unique_units,
        "fixed_horizon_single_outcome": fixed_horizon_single_outcome,
        "complete_comparable_measurement": complete_comparable_measurement,
    }
    if not all(type(value) is bool for value in assumptions.values()):
        raise ValueError("Design confirmations must be boolean true or false.")
    c_p, v_p = c_x / c_n, v_x / v_n
    difference = v_p - c_p
    effect_pp = 100 * difference
    missing = [name for name, confirmed in assumptions.items() if not confirmed]
    result = {
        "summary": f"Variant {v_x}/{v_n} ({100*v_p:.2f}%) vs control {c_x}/{c_n} ({100*c_p:.2f}%): {effect_pp:+.2f} percentage points.",
        "control": {"visitors": c_n, "successes": c_x, "conversion_pct": 100*c_p},
        "variant": {"visitors": v_n, "successes": v_x, "conversion_pct": 100*v_p},
        "effect_pp": effect_pp,
        "practical_threshold_pp": practical_threshold_pp,
        "confidence_interval_pp": None,
        "significance_test": None,
        "design_confirmations": assumptions,
        "missing_confirmations": missing,
        "decision": "descriptive_only",
        "decision_reason": "Confirm the experimental design before drawing inferential conclusions.",
        "limitations": [
            "Counts are supplied by the user, not independently verified. No raw unit IDs, assignment balance, attrition, guardrail metrics or outcome definitions were checked.",
            "One binary outcome per distinct unit; no repeated, matched, clustered, or overlapping units.",
            "Nominal fixed-horizon inference; no sequential monitoring, multiple comparisons, or subgroup adjustment.",
            "A result is decision support only; it does not establish causation from aggregate counts or authorize rollout.",
        ],
    }
    if missing:
        return result

    c_lo, c_hi = _wilson(c_x, c_n)
    v_lo, v_hi = _wilson(v_x, v_n)
    lower = max(-1.0, difference - math.hypot(v_p - v_lo, c_hi - c_p))
    upper = min(1.0, difference + math.hypot(v_hi - v_p, c_p - c_lo))
    result["confidence_interval_pp"] = {
        "lower": lower*100,
        "upper": upper*100,
        "nominal_level": 0.95,
        "method": "Newcombe hybrid Wilson score, no continuity correction",
    }
    pooled = (c_x + v_x) / (c_n + v_n)
    expected = [c_n*pooled, c_n*(1-pooled), v_n*pooled, v_n*(1-pooled)]
    observed = [c_x, c_n-c_x, v_x, v_n-v_x]
    result["sample_check"] = {
        "minimum_expected_count": min(expected),
        "minimum_observed_count": min(observed),
        "required_minimum_each": MIN_EXPECTED,
    }
    # Deliberately conservative guard: both observed and expected successes
    # and failures in each arm must be at least 10 for the z approximation.
    if min(expected + observed) < MIN_EXPECTED:
        result["decision"] = "insufficient_for_z_test"
        result["decision_reason"] = (
            "At least one observed or null-expected cell count is below 10; the normal-approximation "
            "significance test is withheld. The score interval remains approximate, not an exact test."
        )
        return result
    standard_error = math.sqrt(pooled*(1-pooled)*(1/c_n + 1/v_n))
    z = difference / standard_error
    p = math.erfc(abs(z) / math.sqrt(2))
    significant = p < ALPHA
    result["significance_test"] = {
        "method": "two-sided pooled two-proportion z test",
        "null": "equal control and variant conversion probabilities",
        "alpha": ALPHA,
        "z_statistic": z,
        "p_value": p if p > 0 else None,
        "p_value_upper_bound": 1e-300 if p == 0 else None,
        "reject_equal_rates": significant,
    }
    if significant and lower*100 > practical_threshold_pp:
        result["decision"] = "practical_improvement_supported"
        result["decision_reason"] = "The interval is entirely above the supplied positive practical threshold and the equality test rejects."
    elif significant and upper*100 < -practical_threshold_pp:
        result["decision"] = "practical_decline_supported"
        result["decision_reason"] = "The interval is entirely below the negative practical threshold and the equality test rejects."
    elif lower*100 >= -practical_threshold_pp and upper*100 <= practical_threshold_pp:
        result["decision"] = "interval_within_practical_range"
        result["decision_reason"] = "The nominal interval lies within the supplied practical range. This is not a formal equivalence test."
    else:
        result["decision"] = "inconclusive_practical_effect"
        result["decision_reason"] = "The data do not establish an effect beyond the practical threshold; this is not evidence of no difference."
    return result
