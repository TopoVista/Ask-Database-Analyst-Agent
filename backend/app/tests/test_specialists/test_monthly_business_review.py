"""Synthetic monthly review, no remote providers or business records."""
from __future__ import annotations

import json

import pytest

from app.specialists.monthly_business_review import monthly_business_review
from app.specialists.timeseries_specialist import TimeSeriesSpecialist


def record(month, value, metric="actual"):
    return {"month": month, metric: value}


def test_outer_join_calendar_and_evidence_preserve_unsorted_inputs():
    actual = [record("2026-03", 120), record("2026-01", "100.0"), record("2026-02", 110), record("2026-05", 50)]
    targets = [record("2026-01", 100, "target"), record("2026-03", 100, "target"), record("2026-04", 125, "target")]
    result = monthly_business_review(actual, targets, start_month="2025-12", end_month="2026-06")
    rows = {row["month"]: row for row in result["months"]}
    assert list(rows) == ["2025-12", "2026-01", "2026-02", "2026-03", "2026-04", "2026-05", "2026-06"]
    assert rows["2026-03"]["actual_minus_target"] == 20
    assert rows["2026-03"]["target_variance_pct"] == 20
    assert rows["2026-03"]["mom_change"] == 10
    assert rows["2026-03"]["mom_change_pct"] == pytest.approx(9.090909)
    assert rows["2026-03"]["trailing_3mo_mean"] == 110
    assert rows["2026-03"]["trailing_3mo_net_change"] == 20
    assert rows["2026-03"]["trailing_3mo_net_direction"] == "increasing"
    assert rows["2026-03"]["evidence"] == {"actual_row": 1, "target_row": 2, "previous_actual_row": 3, "trailing_actual_rows": [2, 3, 1]}
    assert rows["2026-04"]["actual_status"] == "missing_row" and rows["2026-04"]["actual"] is None
    assert rows["2026-04"]["target"] == 125 and rows["2026-04"]["actual_minus_target"] is None
    assert rows["2026-05"]["mom_change"] is None and rows["2026-05"]["trailing_3mo_mean"] is None
    assert result["coverage"] == {"start_month":"2025-12", "end_month":"2026-06", "expected_months":7, "actual_observed_months":4,
                                   "target_observed_months":3, "comparable_months":2, "actual_input_rows":4, "target_input_rows":3}
    assert result["summary"]["latest_review_month"] == "2026-06"
    assert result["summary"]["latest_actual_month"] == "2026-05"
    assert result["summary"]["largest_absolute_target_gap_month"] == "2026-03"
    assert result["summary"]["largest_absolute_target_gap_signed"] == 20
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_null_zero_and_negative_are_not_interchangeable():
    result = monthly_business_review(
        [record("2026-01", 0), record("2026-02", -10), record("2026-03", 20), record("2026-04", None)],
        [record("2026-01", 0, "target"), record("2026-02", -5, "target"), record("2026-03", None, "target")],
    )
    jan, feb, mar, apr = result["months"]
    assert jan["actual_status"] == "observed" and jan["actual"] == 0 and jan["target_variance_pct"] is None
    assert feb["actual_minus_target"] == -5 and feb["target_variance_pct"] is None
    assert feb["mom_change"] == -10 and feb["mom_change_pct"] is None
    assert mar["mom_change"] == 30 and mar["mom_change_pct"] is None
    assert mar["target_status"] == "missing_value" and mar["target"] is None
    assert apr["actual_status"] == "missing_value" and apr["evidence"]["actual_row"] == 4
    assert apr["mom_change"] is None and apr["trailing_3mo_mean"] is None
    assert result["coverage"]["comparable_months"] == 2


@pytest.mark.parametrize("value", [True, False, float("nan"), float("inf"), "NaN", "1,000", "20%", "", "1e8", 10**13, 1e-7, {}, []])
def test_invalid_values_rejected(value):
    with pytest.raises(ValueError):
        monthly_business_review([record("2026-01", value)], [])


@pytest.mark.parametrize("month", ["0000-01", "2026-00", "2026-13", "2026-3", "2026-01-01", "26-01", None, 202601])
def test_invalid_grain_rejected(month):
    with pytest.raises(ValueError, match="YYYY-MM"):
        monthly_business_review([record(month, 1)], [])


@pytest.mark.parametrize("actual,targets", [([record("2026-01", 2), record("2026-01", 3)], []), ([], [record("2026-01", 2, "target"), record("2026-01", 3, "target")])])
def test_duplicate_months_rejected(actual, targets):
    with pytest.raises(ValueError, match="Duplicate"):
        monthly_business_review(actual, targets)


def test_limits_and_explicit_range():
    with pytest.raises(ValueError, match="120 months"):
        monthly_business_review([record("2000-01", 1), record("2010-01", 2)], [])
    with pytest.raises(ValueError, match="excludes"):
        monthly_business_review([record("2026-01", 1)], [], start_month="2026-02", end_month="2026-03")
    with pytest.raises(ValueError, match="500 monthly rows"):
        monthly_business_review([], [{}] * 501)
    with pytest.raises(ValueError, match="at least one"):
        monthly_business_review([], [])
    with pytest.raises(ValueError, match="required"):
        monthly_business_review([{"month":"2026-01"}], [])
    with pytest.raises(ValueError, match="must differ"):
        monthly_business_review([record("2026-01", 1)], [], actual_column="month")


@pytest.mark.asyncio
async def test_registered_skill_custom_columns_and_target_only():
    specialist = TimeSeriesSpecialist()
    skill = specialist.monthly_business_review
    assert skill.__skill_name__ == "monthly_business_review"
    result = await skill([], [{"period":"2026-01", "budget":"12.50"}], period_column="month", target_column="budget", target_period_column="period")
    assert result["months"][0]["target"] == 12.5
    assert result["months"][0]["actual"] is None
    assert result["evidence"]["target_period_column"] == "period"


@pytest.mark.asyncio
async def test_monthly_review_public_local_specialist_contract(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("SPECIALIST_WORKER_URLS", "")
    get_settings.cache_clear()
    path = "/api/v1/specialists/time_series_forecaster"
    metadata = await client.get(path)
    assert metadata.status_code == 200, metadata.text
    inputs = metadata.json()["skill_inputs"]["monthly_business_review"]
    assert [field for field in inputs if field["required"]] == [
        {"name":"rows", "kind":"rows", "required":True, "default":None},
        {"name":"targets", "kind":"rows", "required":True, "default":None},
    ]
    body = {"skill":"monthly_business_review", "params":{"rows":[record("2026-01", 100)], "targets":[record("2026-01", 90, "target")]}}
    response = await client.post(path + "/invoke", json=body)
    assert response.status_code == 200, response.text
    assert response.json()["result"]["months"][0]["actual_minus_target"] == 10
    body["params"]["targets"] = [{}] * 501
    response = await client.post(path + "/invoke", json=body)
    assert response.status_code == 422, response.text
    get_settings.cache_clear()


@pytest.mark.asyncio
async def test_monthly_review_worker_contract(monkeypatch):
    from httpx import ASGITransport, AsyncClient
    from app.config import get_settings
    from app.workers.specialist_service import app

    monkeypatch.setenv("WORKER_SHARED_TOKEN", "monthly-fixture-token")
    monkeypatch.setenv("WORKER_SPECIALISTS", "time_series_forecaster")
    get_settings.cache_clear()
    path = "/v1/specialists/time_series_forecaster/invoke"
    body = {"skill":"monthly_business_review", "params":{"rows":[record("2026-01", 100)], "targets":[record("2026-01", 90, "target")]}}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://worker") as client:
        assert (await client.post(path, json=body)).status_code == 401
        response = await client.post(path, json=body, headers={"X-Worker-Token":"monthly-fixture-token"})
        assert response.status_code == 200, response.text
        assert response.json()["result"]["months"][0]["actual_minus_target"] == 10
        body["params"]["rows"] *= 2
        invalid = await client.post(path, json=body, headers={"X-Worker-Token":"monthly-fixture-token"})
        assert invalid.status_code == 422, invalid.text
    get_settings.cache_clear()
