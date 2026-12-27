"""Source-preserving profiling checks using synthetic records only."""
import copy
import json
import math

from app.data.profiler import fast_profile
from app.data.profiler_deep import deep_profile


def profile(rows, columns):
    return fast_profile(columns, rows, descriptor_id="test", name="sample", source="file:csv", table_name="sample")


def test_numeric_coverage_distinguishes_missing_invalid_and_nonfinite():
    rows = [{"amount": v} for v in ("10", "20", None, "", "NaN", "Inf", "-Infinity", "unknown", True)]
    original = copy.deepcopy(rows)
    descriptor = profile(rows, ["amount"])
    assert descriptor.statistics["numeric_summary"]["amount"]["mean"] == 15.0
    assert descriptor.statistics["numeric_summary"]["amount"]["numeric_rows"] == 2
    assert descriptor.statistics["numeric_summary"]["amount"]["rows_excluded"] == 7
    assert descriptor.quality_report["column_coverage"] == [{
        "column":"amount", "rows_observed":9, "missing_rows":2,
        "finite_numeric_rows":2, "nonfinite_numeric_rows":3, "other_rows":2,
    }]
    assert descriptor.quality_report["total_missing"] == 2
    assert descriptor.columns[0].dtype == "object"
    assert rows == original
    json.dumps(descriptor.to_dict(), allow_nan=False)


def test_paired_rows_and_nonfinite_exclusions_are_explicit():
    rows = [{"x": x, "y": y} for x,y in [(1,2),(2,4), (3,6), (4,None), ("NaN",9)]]
    descriptor = deep_profile(["x","y"], rows, profile(rows, ["x","y"]))
    assert descriptor.statistics["correlations"] == [{
        "a":"x", "b":"y", "correlation":1.0, "paired_rows":3, "rows_excluded":2
    }]
    assert descriptor.statistics["correlation_scan"]["causal_inference"] is False


def test_extreme_finite_numbers_never_break_strict_json():
    rows = [{"x": x, "y": x} for x in [-1.79e308,0,1.79e308]]
    descriptor = deep_profile(["x","y"], rows, profile(rows, ["x","y"]))
    assert math.isfinite(descriptor.statistics["numeric_summary"]["x"]["mean"])
    assert descriptor.statistics["correlations"][0]["correlation"] == 1.0
    json.dumps(descriptor.to_dict(), allow_nan=False)


def test_deep_reprofile_is_idempotent_and_clears_stale_claims():
    rows = [{"x": x, "y": x*2} for x in range(3)]
    descriptor = profile(rows, ["x","y"])
    deep_profile(["x","y"], rows, descriptor)
    first = descriptor.to_dict()
    assert deep_profile(["x","y"], rows, descriptor).to_dict() == first
    altered = [{"x":None, "y":"invalid"}]*3
    deep_profile(["x","y"], altered, descriptor)
    assert descriptor.statistics["duplicate_rows"] == 2
    assert "correlations" not in descriptor.statistics
    assert "numeric_summary" not in descriptor.statistics
    assert not descriptor.relationships


def test_duplicate_count_distinguishes_null_from_literal_none():
    rows = [{"x":None},{"x":"None"},{"x":None}]
    descriptor = deep_profile(["x"], rows, profile(rows, ["x"]))
    assert descriptor.statistics["duplicate_rows"] == 1


def test_pairwise_budget_is_visible_for_wide_datasets():
    columns = ["m"+str(i) for i in range(20)]
    rows = [{col:x for col in columns} for x in range(3)]
    descriptor = deep_profile(columns, rows, profile(rows, columns))
    scan = descriptor.statistics["correlation_scan"]
    assert scan["columns_eligible"] == 20
    assert scan["columns_considered"] == columns[:16]
    assert scan["pairs_considered"] == 120
    assert len(descriptor.statistics["correlations"]) <= 20
