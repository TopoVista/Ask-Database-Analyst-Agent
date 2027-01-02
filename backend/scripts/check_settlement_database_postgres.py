"""Disposable GitHub CI PostgreSQL only; never reads provider credentials."""
import asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.services.settlement_database import review_database

FIXTURE="postgresql+asyncpg://metric_ci:metric_ci@127.0.0.1:5432/metric_watch_ci"
KW=dict(connection_id="fixture",schema="settlement_ci",payment_table="captured",payout_table="settled",
    window_start="2025-01-01T00:00:00Z",window_end="2025-02-01T00:00:00Z",
    observed_through="2025-02-10T00:00:00Z",assert_complete_observation=False)

async def main():
    engine=create_async_engine(FIXTURE,connect_args={"timeout":5})
    try:
        async with engine.begin() as c:
            assert (await c.execute(text("SELECT current_database()"))).scalar_one()=="metric_watch_ci"
            await c.execute(text("CREATE SCHEMA settlement_ci"))
            await c.execute(text("CREATE TABLE settlement_ci.captured(payment_id text,amount numeric,currency text,captured_at timestamptz)"))
            await c.execute(text("CREATE TABLE settlement_ci.settled(payout_id text,payment_id text,amount numeric,currency text,settled_at timestamptz)"))
            await c.execute(text("INSERT INTO settlement_ci.captured VALUES ('P',.3,'INR','2025-01-02 00:00:00+00'),('M',1,'INR','2025-01-03 00:00:00+00'),('Outside',99,'INR','2025-02-01 00:00:00+00')"))
            await c.execute(text("INSERT INTO settlement_ci.settled VALUES ('S','P',.1,'INR','2025-01-03 00:00:00+00'),('T','P',.2,'INR','2025-01-07 00:00:00+00'),('U','ORPHAN',1,'INR','2025-01-03 00:00:00+00')"))
        r=await review_database(FIXTURE,**KW)
        assert r["certified"] is False
        assert r["cases"][0]["classification"]=="no_observed_payout"
        assert r["cases"][1]["classification"]=="observed_split_exact"
        assert r["cases"][1]["timing"]=="observed_late"
        assert r["coverage"]["payment_rows"]==2 and r["coverage"]["unmatched_payout_count"]==1
        assert r["source_evidence"]["snapshot"]=="repeatable_read_read_only"
        async with engine.begin() as c:
            await c.execute(text("INSERT INTO settlement_ci.captured SELECT i::text,1,'INR','2025-01-04 00:00:00+00' FROM generate_series(1,499) i"))
        try:
            await review_database(FIXTURE,**KW)
        except ValueError as exc:
            assert "500" in str(exc)
        else: raise AssertionError("row cap not enforced")
        print("PostgreSQL actual feed query: exact split, late, missing, unmatched, exclusive boundary, 500 cap passed")
    finally:
        await engine.dispose()

if __name__=="__main__":
    asyncio.run(main())
