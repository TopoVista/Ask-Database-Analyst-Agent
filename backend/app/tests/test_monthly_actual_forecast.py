"""Synthetic actual-only forecast adapter contract and existing skill reuse."""
from copy import deepcopy

import pytest

from app.specialists.timeseries_specialist import TimeSeriesSpecialist


def rows(values=None):
    return [{
        "month": f"2025-{i:02d}", "actual": v, "metric": "Revenue", "unit": "USD",
        "scope": "All supplied orders", "evidence_id": f"synthetic-{i}",
        "kind": "actual", "closed": True, "calendar": "UTC",
    } for i, v in enumerate(values or [10, 20, 30, 40, 50, 60], 1)]


async def run(series=None, **overrides):
    inputs = dict(rows=rows() if series is None else series, metric="Revenue", unit="USD",
                  scope="All supplied orders", as_of_utc="2025-07-01", horizon=3)
    return await TimeSeriesSpecialist().monthly_actual_forecast(**{**inputs, **overrides})


@pytest.mark.asyncio
async def test_linear_series_uses_existing_forecast_and_holds_out_actuals():
    result = await run()
    assert result["observed_months"] == 6
    assert result["preferred_method"] == "linear_regression"
    assert result["source_verification"] == "caller_supplied_not_verified"
    assert result["historical_evaluation"]["linear_mae"] == 0
    assert result["historical_evaluation"]["last_value_mae"] == 10
    assert [x["month"] for x in result["historical_evaluation"]["samples"]] == [
        "2025-04", "2025-05", "2025-06",
    ]
    assert [x["linear_projection"] for x in result["chart"][6:]] == [70, 80, 90]
    assert [x["last_value_projection"] for x in result["chart"][6:]] == [60, 60, 60]
    assert [x["evidence_id"] for x in result["chart"][:6]] == [f"synthetic-{i}" for i in range(1, 7)]
    assert all("actual" not in x and "evidence_id" not in x for x in result["chart"][6:])
    assert all("linear_projection" not in x for x in result["chart"][:6])


@pytest.mark.asyncio
async def test_exact_decimal_citation_survives_chart_float_conversion():
    series = rows()
    series[0]["actual"] = "100000000000.000001"
    result = await run(series)
    assert result["chart"][0]["actual_decimal"] == "100000000000.000001"
    assert "floating-point" in " ".join(result["limitations"])


@pytest.mark.asyncio
async def test_flat_tie_prefers_last_value_and_horizon_is_bounded():
    result = await run(rows([10] * 6), horizon=1)
    assert result["preferred_method"] == "last_value"
    assert result["historical_evaluation"]["linear_mae"] == 0
    assert result["historical_evaluation"]["last_value_mae"] == 0
    assert result["chart"][-1]["preferred_projection"] == 10
    assert len(result["chart"]) == 7


@pytest.mark.asyncio
async def test_binding_changes_with_actual_evidence_and_scope():
    result = await run()
    altered = rows()
    altered[-1]["actual"] = 61
    assert (await run(altered))["evidence_binding_sha256"] != result["evidence_binding_sha256"]
    altered = rows()
    altered[-1]["evidence_id"] = "replacement"
    assert (await run(altered))["evidence_binding_sha256"] != result["evidence_binding_sha256"]
    altered = rows()
    for row in altered:
        row["scope"] = "Only supplied confirmed orders"
    assert (await run(altered, scope="Only supplied confirmed orders"))["evidence_binding_sha256"] != result["evidence_binding_sha256"]
    assert (await run())["evidence_binding_sha256"] == result["evidence_binding_sha256"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("field", "value"), [
    ("actual", None), ("actual", True), ("actual", "NaN"), ("actual", "1.1234567"),
    ("actual", 10**400), ("kind", "target"), ("closed", False), ("closed", 1),
    ("calendar", "local"), ("metric", "Cost"), ("unit", "EUR"), ("scope", "All customers"),
    ("evidence_id", ""), ("evidence_id", "synthetic-1"), ("month", "2025-07"),
    ("month", "2025-05"), ("month", "2025-06-extra"),
])
async def test_invalid_observations_abstain(field, value):
    series = rows()
    series[-1][field] = value
    with pytest.raises(ValueError):
        await run(series)


@pytest.mark.asyncio
@pytest.mark.parametrize("variant", [
    {"horizon": 0}, {"horizon": 4}, {"horizon": True}, {"horizon": "2"},
    {"as_of_utc": "2025-06-30"}, {"as_of_utc": "2025-08-01"},
    {"as_of_utc": "9999-01-01"}, {"as_of_utc": "2025-07-01T00:00:00"},
    {"scope": ""}, {"metric": " Revenue"}, {"unit": "USD\n"},
])
async def test_invalid_admission_refused(variant):
    with pytest.raises(ValueError):
        await run(**variant)


@pytest.mark.asyncio
async def test_missing_duplicate_out_of_order_and_extra_fields_refused():
    series = rows()
    for malformed in (series[:-1], series[:2] + series[3:] + [series[-1]], list(reversed(series)),
                      series[:5] + [{**series[-1], "target": 60}], series[:5] + [
                          {key: value for key, value in series[-1].items() if key != "closed"}]):
        with pytest.raises(ValueError):
            await run(malformed)


@pytest.mark.asyncio
async def test_negative_count_projection_does_not_become_preferred():
    series = rows([6, 5, 4, 3, 2, 1])
    for row in series:
        row["unit"] = "orders"
    result = await run(series, unit="orders")
    assert result["preferred_method"] == "last_value"
    assert result["chart"][-1]["preferred_projection"] == 1
    for bad in (-1, 0.5):
        changed = deepcopy(series)
        changed[-1]["actual"] = bad
        with pytest.raises(ValueError):
            await run(changed, unit="orders")


@pytest.mark.asyncio
async def test_authenticated_direct_skill_never_dispatches_evidence_to_worker(client, monkeypatch):
    async def forbidden(*args, **kwargs):
        pytest.fail("Evidence-bearing monthly adapter must remain local.")
    monkeypatch.setattr("app.services.worker_client.specialist_worker_url", lambda _: "https://worker.invalid")
    monkeypatch.setattr("app.services.worker_client.SpecialistWorkerClient.invoke", forbidden)
    response = await client.post("/api/v1/specialists/time_series_forecaster/invoke", json={
        "skill": "monthly_actual_forecast",
        "params": {"rows": rows(), "metric": "Revenue", "unit": "USD",
                   "scope": "All supplied orders", "as_of_utc": "2025-07-01", "horizon": 1},
    })
    assert response.status_code == 200, response.text
    assert response.json()["execution_mode"] == "local"
    assert response.json()["result"]["chart"][-1]["linear_projection"] == 70
    invalid = await client.post("/api/v1/specialists/time_series_forecaster/invoke", json={
        "skill": "monthly_actual_forecast",
        "params": {"rows": rows(), "metric": "Revenue", "unit": "USD",
                   "scope": "All supplied orders", "as_of_utc": "2025-07-01", "horizon": 100},
    })
    assert invalid.status_code == 422
