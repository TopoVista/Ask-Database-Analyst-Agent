"""Explain a completed additive four-cell metric by disjoint segments.

A caller supplies complete four-cell totals and evidence-derived segment totals.
This module does not execute a query, fetch data, infer missing rows or prove
that the caller's segments partition the original data.
"""
from decimal import Decimal, localcontext
from typing import Mapping, Sequence
from metrictrace_sdk.core import four_way_attribution

_FIELDS = ("data_effect", "definition_effect", "interaction_effect",
           "data_contribution", "definition_contribution", "total_change")
_MAX_SEGMENTS = 1000

def _cells(values: Sequence[str]) -> tuple[Decimal, ...]:
    if isinstance(values, (str, bytes)) or not isinstance(values, Sequence) or len(values) != 4:
        raise ValueError("Exactly four completed cells are required.")
    result = []
    for value in values:
        if not isinstance(value, str):
            raise ValueError("Cell amounts must be exact decimal strings.")
        try:
            amount = Decimal(value)
        except ArithmeticError as exc:
            raise ValueError("Invalid decimal cell amount.") from exc
        if (not amount.is_finite() or len(amount.as_tuple().digits) > 30
                or not -12 <= amount.as_tuple().exponent <= 12):
            raise ValueError("Cell amount is outside the supported exact decimal range.")
        result.append(amount)
    return tuple(result)

def explain_segments(
    total_cells: Sequence[str],
    segment_cells: Mapping[str, Sequence[str]],
    *, metric_kind: str,
) -> dict:
    """Rank disjoint additive contributions by magnitude of net change.

    Missing segment cells must not be guessed as zero. A caller may supply
    an explicit, evidence-backed zero when an additive segment is absent.
    Nonadditive metrics (ratios, medians, distinct counts) are not supported.
    """
    if metric_kind != "additive":
        raise ValueError("Only explicitly additive metrics are supported.")
    if not isinstance(segment_cells, Mapping) or not 1 <= len(segment_cells) <= _MAX_SEGMENTS:
        raise ValueError("Provide one to 1000 complete segments.")
    with localcontext() as ctx:
        ctx.prec = 80
        expected = _cells(total_cells)
        rows = {}
        summed = [Decimal(0)] * 4
        for label, cells in segment_cells.items():
            if not isinstance(label, str) or not label or label != label.strip():
                raise ValueError("Each segment needs a nonempty label.")
            parsed = _cells(cells)
            rows[label] = parsed
            for index, value in enumerate(parsed):
                summed[index] += value
        if tuple(summed) != expected:
            raise ValueError("Segment cells do not reconcile to all four completed totals.")
        overall = four_way_attribution(*expected)
        ranked = []
        for label, cells in rows.items():
            effects = four_way_attribution(*cells)
            ranked.append({"segment": label, "cells": tuple(str(v) for v in cells), **effects})
        for field in _FIELDS:
            if sum((Decimal(row[field]) for row in ranked), Decimal(0)) != Decimal(overall[field]):
                raise ArithmeticError("Segment effects do not reconcile to overall attribution.")
        ranked.sort(key=lambda row: (-abs(Decimal(row["total_change"])), row["segment"]))
        return {"overall": overall, "segments": ranked, "reconciles": True,
                "assumption": "Caller supplied disjoint additive segment totals; partition not proven."}

