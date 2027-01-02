"""HTTP boundary tests; no production database credentials or calls."""
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import AsyncMock, patch
from datetime import datetime, timezone
import pytest
from sqlalchemy import DateTime, Integer, Numeric, Float, String
from sqlalchemy.dialects import postgresql
from app.services import settlement_database as service
from app.services.connection_service import ConnectionService

PATH="/api/v1/analytics/settlement-review/database"
CID=str(uuid4())
BODY=dict(connection_id=CID, schema="public",payment_table="captured",payout_table="settled",
          window_start="2025-01-01T00:00:00Z",window_end="2025-02-01T00:00:00Z",
          observed_through="2025-02-10T00:00:00Z",confirm_selected_feeds=True,assert_complete_observation=False)
PAY=[dict(payment_id="SECRET-P",amount="0.3",currency="INR",captured_at="2025-01-02T00:00:00Z"),
     dict(payment_id="SECRET-MISSING",amount="1",currency="INR",captured_at="2025-01-03T00:00:00Z")]
PAYOUT=[dict(payout_id="SECRET-S",payment_id="SECRET-P",amount="0.1",currency="INR",settled_at="2025-01-03T00:00:00Z"),
        dict(payout_id="SECRET-T",payment_id="SECRET-P",amount="0.2",currency="INR",settled_at="2025-01-07T00:00:00Z"),
        dict(payout_id="SECRET-U",payment_id="SECRET-ORPHAN",amount="1",currency="INR",settled_at="2025-01-03T00:00:00Z")]

def observed():
    return service.observed_result(PAY,PAYOUT,**{k:v for k,v in BODY.items() if k!="confirm_selected_feeds"})

@pytest.mark.asyncio
async def test_owned_database_scope_and_observed_result(client):
    connection=SimpleNamespace(is_active=True,db_type="postgresql")
    with patch.object(ConnectionService,"get_connection",new=AsyncMock(return_value=connection)) as lookup, patch.object(ConnectionService,"build_connection_string",return_value="postgresql+asyncpg://fixture") as build, patch.object(service,"review_database",new=AsyncMock(return_value=observed())) as review:
        response=await client.post(PATH,json=BODY)
        assert response.status_code==200,response.text
        assert lookup.await_args.args[0]==CID and lookup.await_args.args[1] is not None
        build.assert_called_once_with(connection)
        assert review.await_args.kwargs["connection_id"]==CID
        result=response.json()
        assert result["certified"] is False and result["source_evidence"]["connection_id"]==CID
        assert result["cases"][0]["classification"]=="observed_split_exact"
        assert result["cases"][0]["timing"]=="observed_late"
        assert result["cases"][1]["timing"]=="coverage_unknown"
        assert result["coverage"]["unmatched_payout_count"]==1
        assert "SECRET-" not in response.text
        assert response.headers["Cache-Control"]=="no-store"

@pytest.mark.asyncio
async def test_denied_connection_never_queries_database(client):
    with patch.object(ConnectionService,"get_connection",new=AsyncMock(return_value=None)), patch.object(service,"review_database",new=AsyncMock()) as review:
        response=await client.post(PATH,json=BODY)
        assert response.status_code==404
        review.assert_not_awaited()

@pytest.mark.asyncio
@pytest.mark.parametrize("change",[{"confirm_selected_feeds":False},{"assert_complete_observation":"false"},
                                  {"payment_table":"x;DROP TABLE y"},{"payout_table":"captured"},
                                  {"window_end":"2024-01-01T00:00:00Z"},{"connection_id":"not-a-uuid"}])
async def test_invalid_scope_is_rejected_before_db_lookup(client,change):
    with patch.object(ConnectionService,"get_connection",new=AsyncMock()) as lookup:
        assert (await client.post(PATH,json=BODY|change)).status_code==422
        lookup.assert_not_awaited()

def test_sql_compiler_limits_and_type_guards():
    types=dict(payment_id=String(),amount=Numeric(),currency=String(),captured_at=DateTime(timezone=True))
    start,end,_=service.validate_selection("public","captured","settled",BODY["window_start"],BODY["window_end"],BODY["observed_through"])
    query=service.build_feed_query("public","captured",types,service.FIELDS[0],start,end,20)
    sql=str(query.compile(dialect=postgresql.dialect()))
    assert 'LIMIT' in sql and 'ORDER BY' in sql and 'public.captured' in sql
    assert 21 in query.compile(dialect=postgresql.dialect()).params.values()
    for invalid in (types|{"amount":Float()},types|{"captured_at":DateTime()}):
        with pytest.raises(ValueError):service.build_feed_query("public","captured",invalid,service.FIELDS[0],start,end,20)

def test_duplicates_and_digests():
    a=observed()
    b=service.observed_result(PAY+PAY[:1],PAYOUT,**{k:v for k,v in BODY.items() if k!="confirm_selected_feeds"})
    assert b["cases"][0]["classification"]=="ambiguous_duplicate_payment"
    assert a["source_evidence"]["payments"]["sha256"]!=b["source_evidence"]["payments"]["sha256"]
    assert a["source_evidence"]["payouts"]==b["source_evidence"]["payouts"]

@pytest.mark.asyncio
async def test_database_route_requires_auth(monkeypatch):
    from httpx import AsyncClient, ASGITransport
    from app.config import get_settings
    from app.main import app
    monkeypatch.setenv("AUTH_BYPASS","false")
    get_settings.cache_clear()
    try:
        async with AsyncClient(transport=ASGITransport(app=app),base_url="http://test") as c:
            response=await c.post(PATH,json=BODY)
        assert response.status_code==401
    finally:
        get_settings.cache_clear()

@pytest.mark.asyncio
async def test_database_selection_size_limit(client):
    res=await client.post(PATH,json=BODY|{"schema":"x"*5000})
    assert res.status_code==413 and "x"*100 not in res.text
