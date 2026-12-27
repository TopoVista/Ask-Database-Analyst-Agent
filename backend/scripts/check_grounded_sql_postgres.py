"""Disposable localhost PostgreSQL gate: actual inspection and read-only execution."""
import asyncio
import os
import runpy
from pathlib import Path
from uuid import UUID
from datetime import date
from decimal import Decimal

from sqlalchemy import text, inspect
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy.ext.asyncio import create_async_engine

FIXTURE = "postgresql+asyncpg://metric_ci:metric_ci@127.0.0.1:5432/metric_sql_ci"


def check_private_project_migration(conn):
    """Disposable fixture retains preexisting chat/history and detaches on delete."""
    assert not inspect(conn).has_table("query_sessions")
    conn.execute(text("CREATE TABLE users (id UUID PRIMARY KEY)"))
    conn.execute(text("CREATE TABLE db_connections (id UUID PRIMARY KEY)"))
    conn.execute(text("CREATE TABLE query_sessions (id UUID PRIMARY KEY, title TEXT)"))
    conn.execute(text("CREATE TABLE query_history (id UUID PRIMARY KEY, session_id UUID REFERENCES query_sessions(id) ON DELETE CASCADE)"))
    ids = {k: UUID(int=i) for i,k in enumerate(("u","c","s","h","p"),1)}
    conn.execute(text("INSERT INTO users VALUES (:u)"), {"u":ids["u"]})
    conn.execute(text("INSERT INTO db_connections VALUES (:c)"), {"c":ids["c"]})
    conn.execute(text("INSERT INTO query_sessions VALUES (:s,'Saved chat')"), {"s":ids["s"]})
    conn.execute(text("INSERT INTO query_history VALUES (:h,:s)"), {"h":ids["h"], "s":ids["s"]})
    migration = runpy.run_path(str(Path(__file__).resolve().parents[1]/"alembic/versions/024_add_private_chat_projects.py"))
    with Operations.context(MigrationContext.configure(conn)):
        migration["upgrade"]()
    assert conn.execute(text("SELECT title,project_id FROM query_sessions")).one() == ("Saved chat",None)
    assert conn.execute(text("SELECT id,session_id FROM query_history")).one() == (ids["h"],ids["s"])
    conn.execute(text("INSERT INTO chat_projects (id,user_id,connection_id,name,created_at) VALUES (:p,:u,:c,'Fixture',now())"),
                 {name:ids[name] for name in ("p","u","c")})
    conn.execute(text("UPDATE query_sessions SET project_id=:p WHERE id=:s"), {"p":ids["p"],"s":ids["s"]})
    conn.execute(text("DELETE FROM chat_projects WHERE id=:p"), {"p":ids["p"]})
    assert conn.execute(text("SELECT title,project_id FROM query_sessions")).one() == ("Saved chat",None)
    assert conn.execute(text("SELECT id,session_id FROM query_history")).one() == (ids["h"],ids["s"])


async def main():
    os.environ["ENVIRONMENT"] = "test"
    os.environ["DATABASE_URL"] = FIXTURE  # deliberately never read ambient credentials
    from app.config import get_settings
    from app.tools.grounded_sql import build_grounded_query, data_query_reason
    from app.tools.schema_inspector import SchemaInspector
    from app.tools.sql_executor import SQLExecutor
    from app.services.monthly_document_review import execute_monthly_review, MonthlyReviewInputError
    get_settings.cache_clear()

    engine = create_async_engine(FIXTURE, connect_args={"timeout": 5})
    try:
        async with engine.begin() as conn:
            assert (await conn.execute(text("SELECT current_database()"))).scalar_one() == "metric_sql_ci"
            assert (await conn.execute(text("SELECT to_regclass('public.orders')"))).scalar_one() is None
            await conn.execute(text("CREATE TABLE public.orders (order_id integer PRIMARY KEY, order_date date, revenue numeric(12,2), region text)"))
            await conn.execute(text("INSERT INTO public.orders VALUES (:id,:day,:value,:region)"), [
                {"id":1,"day":date(2026,1,2),"value":Decimal("100"),"region":"West"},
                {"id":2,"day":date(2026,1,5),"value":Decimal("50"),"region":"West"},
                {"id":3,"day":date(2026,2,1),"value":Decimal("220"),"region":"East"},
                {"id":4,"day":date(2026,2,20),"value":Decimal("30"),"region":"East"},
                {"id":5,"day":date(2026,3,1),"value":None,"region":"West"},
                {"id":6,"day":None,"value":Decimal("999"),"region":"West"},
                {"id":7,"day":date(2026,4,1),"value":Decimal("777"),"region":None},
            ])
            await conn.execute(text("CREATE TABLE public.monthly_actuals (month DATE PRIMARY KEY, actual NUMERIC(12,2))"))
            await conn.execute(text("INSERT INTO public.monthly_actuals VALUES ('2026-01-01',150),('2026-02-01',250),('2026-03-01',NULL)"))
            await conn.execute(text("CREATE TABLE public.monthly_duplicates (month DATE, actual NUMERIC(12,2))"))
            await conn.execute(text("INSERT INTO public.monthly_duplicates VALUES ('2026-01-01',150),('2026-01-01',200)"))
        inspector = SchemaInspector()
        schema = await inspector.get_schema(FIXTURE)
        assert "orders" in schema["tables"], schema
        assert "(~None rows)" in inspector.to_prompt_string(schema)
        generated = build_grounded_query("Synthetic Commerce Demo database only monthly aggregated revenue", schema, 100)
        assert generated.sql and not data_query_reason(generated.sql, schema), generated
        executor = SQLExecutor()
        result = await executor.execute(FIXTURE, generated.sql)
        assert result["success"], result["error"]
        assert [(row["period"].strftime("%Y-%m"), row["metric_value"]) for row in result["rows"]] == [
            ("2026-01", Decimal("150")), ("2026-02", Decimal("250")), ("2026-03", None), ("2026-04", Decimal("777"))]
        named_count = build_grounded_query("Count orders", schema, 100)
        assert named_count.sql and not data_query_reason(named_count.sql, schema), named_count
        named_result = await executor.execute(FIXTURE, named_count.sql)
        assert named_result["success"] and named_result["rows"] == [{"row_count":7}], named_result
        count_by_month = build_grounded_query("monthly count of orders from 2026-01 through 2026-03", schema, 100)
        assert count_by_month.sql and not data_query_reason(count_by_month.sql, schema), count_by_month
        count_result = await executor.execute(FIXTURE, count_by_month.sql)
        assert count_result["success"], count_result
        assert [(row["period"].strftime("%Y-%m"),row["row_count"]) for row in count_result["rows"]] == [
            ("2026-01",2), ("2026-02",2), ("2026-03",1)]
        grouped = build_grounded_query("monthly aggregated revenue by region from 2026-01 through 2026-03", schema, 100)
        assert grouped.sql and not data_query_reason(grouped.sql, schema), grouped
        grouped_result = await executor.execute(FIXTURE, grouped.sql)
        assert grouped_result["success"], grouped_result["error"]
        assert [(row["period"].strftime("%Y-%m"),row["dimension"],row["metric_value"]) for row in grouped_result["rows"]] == [
            ("2026-01","West",Decimal("150")),("2026-02","East",Decimal("250")),("2026-03","West",None)]
        csv_content = b"month,target\n2026-01,100\n2026-02,200\n2026-03,300\n"
        review_args = dict(filename="synthetic.csv", connection_id="fixture-connection", schema="public", month_column="month",
                           actual_column="actual", csv_month_column="month", csv_target_column="target", start="2026-01",
                           end="2026-03", metric_name="Revenue", unit="USD")
        review = await execute_monthly_review(FIXTURE, csv_content, table_name="monthly_actuals", **review_args)
        assert review["status"] == "ready"
        assert review["artifact"]["data"]["coverage"]["comparable_months"] == 2
        assert review["source_evidence"]["actual"]["read_mode"] == "read_only_transaction"
        try:
            await execute_monthly_review(FIXTURE, csv_content, table_name="monthly_duplicates", **review_args)
        except MonthlyReviewInputError:
            pass
        else:
            raise AssertionError("Duplicate actual month silently accepted")
        async with engine.begin() as conn:
            await conn.run_sync(check_private_project_migration)
        read_only = await executor.execute(FIXTURE, "SELECT current_setting('transaction_read_only') AS mode FROM public.orders LIMIT 1")
        assert read_only["success"] and read_only["rows"] == [{"mode":"on"}], read_only
        assert data_query_reason("SELECT CAST(1 AS numeric) AS revenue FROM public.orders", schema)
        print("PostgreSQL gate: actual schema metadata, grounded monthly revenue, preserved NULL, bounded period/dimension grain, fixed monthly DB+CSV review, private project migration, read-only transaction, placeholder refusal.")
    finally:
        await engine.dispose()
        get_settings.cache_clear()


if __name__ == "__main__":
    asyncio.run(main())
