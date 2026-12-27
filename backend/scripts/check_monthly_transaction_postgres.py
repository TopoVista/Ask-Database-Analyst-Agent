"""Disposable CI PostgreSQL only; never reads DATABASE_URL or provider credentials."""
import asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine
from app.services.monthly_transaction_actuals import fetch_transaction_groups, decode_transaction_groups, TransactionReviewInputError

FIXTURE = "postgresql+asyncpg://metric_ci:metric_ci@127.0.0.1:5432/metric_watch_ci"
SCHEMA = "metric_transactions_ci"

async def read(mode, table="orders"):
    groups, _, _ = await fetch_transaction_groups(FIXTURE,schema=SCHEMA,table_name=table,date_column="ordered_at",measure_column="amount" if mode=="sum" else "",aggregation=mode,start="2026-01",end="2026-03")
    return decode_transaction_groups(groups,aggregation=mode)

async def main():
    engine=create_async_engine(FIXTURE,connect_args={"timeout":5})
    try:
        async with engine.begin() as conn:
            assert (await conn.execute(text("SELECT current_database()"))).scalar_one()=="metric_watch_ci"
            await conn.execute(text("CREATE SCHEMA metric_transactions_ci"))
            await conn.execute(text("CREATE TABLE metric_transactions_ci.orders (ordered_at TIMESTAMPTZ, amount NUMERIC(24,6))"))
            await conn.execute(text("INSERT INTO metric_transactions_ci.orders VALUES ('2025-12-31 19:59:59-04',999),('2025-12-31 20:00:00-04',10),('2026-01-01 00:00:00+00',10),('2026-01-31 20:00:00-04',20),('2026-02-28 23:59:59+00',NULL),('2026-03-31 19:59:59-04',30),('2026-03-31 20:00:00-04',999),(NULL,99)"))
            await conn.execute(text("CREATE TABLE metric_transactions_ci.overflow (ordered_at DATE, amount INTEGER)"))
            await conn.execute(text("INSERT INTO metric_transactions_ci.overflow SELECT DATE '2026-01-01',1 FROM generate_series(1,10001)"))
        rows, coverage,total=await read("sum")
        assert total==5 and [row["actual"] for row in rows]==["20.000000",None,"30.000000"] and coverage[1]["actual_withheld"]
        rows,coverage,total=await read("count")
        assert total==5 and [row["actual"] for row in rows]==[2,2,1] and coverage[1]["null_measure_rows"] is None
        try:
            await read("count","overflow")
        except TransactionReviewInputError as exc:
            assert "No partial result" in str(exc)
        else:
            raise AssertionError("overflow should refuse partial result")
        print("PostgreSQL actual transactions: UTC boundary, SUM/COUNT duplicate rows and NULL policy, real read-only query, overflow refusal")
    finally:
        await engine.dispose()

if __name__=="__main__":
    asyncio.run(main())
