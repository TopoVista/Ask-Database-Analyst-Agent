"""Explicit workbench access to aggregate conversion experiment review."""
from __future__ import annotations

from app.core.registry import skill
from app.specialists.conversion_experiment import conversion_experiment_review


class ExperimentSpecialist:
    @skill("conversion_experiment_review")
    async def conversion_experiment_review(
        self, control_visitors: int, control_successes: int,
        variant_visitors: int, variant_successes: int, practical_threshold_pp: float,
        randomized_assignment: bool = False,
        independent_unique_units: bool = False,
        fixed_horizon_single_outcome: bool = False,
        complete_comparable_measurement: bool = False,
    ) -> dict:
        return conversion_experiment_review(
            control_visitors, control_successes, variant_visitors, variant_successes,
            practical_threshold_pp, randomized_assignment, independent_unique_units,
            fixed_horizon_single_outcome, complete_comparable_measurement,
        )
