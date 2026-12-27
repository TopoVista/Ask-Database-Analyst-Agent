"""Synthetic retention fixture; no connected database, source or provider."""
from __future__ import annotations

import hashlib
import json
import pytest

from app.services import cohort_retention as service

CSV=b"customer,signup,activity\ncustomer-A,2024-01-01,2024-01-05\ncustomer-A,2024-01-01,2024-02-08\ncustomer-A,2024-01-01,2024-02-09\ncustomer-A,2024-01-01,2024-04-10\ncustomer-B,2024-01-20,\ncustomer-C,2024-02-02,2024-02-02\ncustomer-C,2024-02-02,2024-03-02\ncustomer-D,2024-02-29,\n"


def args():
    return dict(filename="cohorts.csv",customer_column="customer",acquisition_column="signup",activity_column="activity",cohort_start="2024-01",cohort_end="2024-03",observed_through="2024-04",confirm_complete_population=True,confirm_complete_activity=True)


def test_cohort_population_distinct_activity_and_right_censoring():
    result=service.analyze_cohort_retention(CSV,**args())
    assert result["artifact"]["kind"]=="cohort_retention"
    data=result["artifact"]["data"]
    assert data["month_offsets"]==[0,1,2,3]
    jan,feb,mar=data["cohorts"]
    assert jan["cohort_size"]==2 and jan["acquisition_month"]=="2024-01"
    assert [c["retention_pct"] for c in jan["cells"]]==[50,50,0,50]
    assert feb["cohort_size"]==2 and [c["retention_pct"] for c in feb["cells"]]==[50,50,0,None]
    assert feb["cells"][3]=={"month_offset":3,"status":"right_censored","eligible_customers":None,"active_customers":None,"retention_pct":None}
    assert mar["cells"][0]=={"month_offset":0,"status":"empty_cohort","eligible_customers":0,"active_customers":0,"retention_pct":None}
    assert mar["cells"][2]["status"]=="right_censored"
    assert [(c["eligible_customers"],c["active_customers"],c["retention_pct"],c["contributing_cohorts"]) for c in data["weighted_curve"]]==[(4,2,50,2),(4,2,50,2),(4,0,0,2),(2,1,50,1)]
    assert data["coverage"]=={"source_rows":8,"acquired_customers":4,"customers_with_activity":2,"customers_without_recorded_activity":2,"distinct_customer_activity_months":5,"duplicate_activity_month_rows":1,"blank_activity_rows":2,"nonempty_cohorts":2,"expected_cohorts":3}
    assert result["source_evidence"]["sha256"]==hashlib.sha256(CSV).hexdigest()
    serialized=json.dumps(result,allow_nan=False)
    assert all(name not in serialized for name in ("customer-A","customer-B","customer-C","customer-D"))


def test_weighted_retention_not_average_of_cohort_percentages():
    content=b"customer,signup,activity\na,2024-01-01,2024-01-02\nb,2024-02-01,\nc,2024-02-01,\nd,2024-02-01,\n"
    data=service.analyze_cohort_retention(content,**args())["artifact"]["data"]
    assert [c["cells"][0]["retention_pct"] for c in data["cohorts"]]==[100,0,None]
    assert data["weighted_curve"][0]["retention_pct"]==25


@pytest.mark.parametrize("flags",[{"confirm_complete_population":False},{"confirm_complete_activity":False},{"cohort_start":"2024-03","cohort_end":"2024-01"},{"observed_through":"2024-02"},{"observed_through":"9999-12"},{"cohort_start":"2020-01"},{"activity_column":"customer"},{"cohort_start":"2024-1"}])
def test_invalid_scope_or_coverage_refused(flags):
    with pytest.raises(service.CohortInputError):service.analyze_cohort_retention(CSV,**(args()|flags))


@pytest.mark.parametrize("row",[b"a,2024-01-01,2023-12-31\n",b"a,2024-01-01,2024-05-01\n",b"a,2024-01-01,2024-02-30\n",b"a,2024-02-30,\n",b"a,2023-12-30,\n",b"a,2024-01-01,\na,2024-01-02,\n",b"a,2024-01-01\n",b"a,2024-01-01,,extra\n",b" a,2024-01-01,\n",b"a,2024-01-01,2024-01-01T12:00:00Z\n"])
def test_invalid_source_dates_or_population_refused_without_raw_values(row):
    with pytest.raises(service.CohortInputError) as error:service.analyze_cohort_retention(b"customer,signup,activity\n"+row,**args())
    assert "Data row" in str(error.value) and "2023-12-31" not in str(error.value)


def test_empty_malformed_and_size_limits(monkeypatch):
    for content in (b"",b"customer,signup,activity\n",b"customer,signup,activity,activity\na,2024-01-01,,\n",b"customer,signup,activity\na,2024-01-01,\xff\n",b"x"*(service.MAX_COHORT_BYTES+1)):
        with pytest.raises(service.CohortInputError):service.analyze_cohort_retention(content,**args())
    monkeypatch.setattr(service,"MAX_COHORT_ROWS",2)
    with pytest.raises(service.CohortInputError,match="exceeds 2 source rows"):service.analyze_cohort_retention(CSV,**args())


@pytest.mark.asyncio
async def test_authenticated_route_returns_bounded_evidence(client):
    form=args();form.pop("filename");form["confirm_complete_population"]="true";form["confirm_complete_activity"]="true"
    route="/api/v1/analytics/cohort-retention"
    files={"file":("cohorts.csv",CSV,"text/csv")}
    missing=await client.post(route,data=form|{"confirm_complete_activity":"false"},files=files)
    assert missing.status_code==422
    accepted=await client.post(route,data=form,files=files)
    assert accepted.status_code==200,accepted.text
    assert accepted.json()["artifact"]["data"]["weighted_curve"][0]["eligible_customers"]==4
    oversized=await client.post(route,data=form,files={"file":("large.csv",b"x"*(service.MAX_COHORT_BYTES+1),"text/csv")})
    assert oversized.status_code==413


@pytest.mark.asyncio
async def test_unauthenticated_route_refuses_source_processing(monkeypatch):
    from httpx import ASGITransport, AsyncClient
    from app.config import get_settings
    from app.main import app
    monkeypatch.setenv("AUTH_BYPASS","false")
    get_settings.cache_clear()
    form=args();form.pop("filename");form["confirm_complete_population"]="true";form["confirm_complete_activity"]="true"
    async with AsyncClient(transport=ASGITransport(app=app),base_url="http://test") as client:
        denied=await client.post("/api/v1/analytics/cohort-retention",data=form,files={"file":("cohorts.csv",CSV,"text/csv")})
        assert denied.status_code in {401,403}
    get_settings.cache_clear()
