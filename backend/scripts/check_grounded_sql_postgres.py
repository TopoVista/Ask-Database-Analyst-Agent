"""Disposable localhost PostgreSQL gate: actual inspection and read-only execution."""
import asyncio
import os
from datetime import date
from decimal import Decimal

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

FIXTURE = "postgresql+asyncpg://metric_ci:metric_ci@127.0.0.1:5432/metric_sql_ci"


async def main():
    os.environ["ENVIRONMENT"] = "test"
    os.environ["DATABASE_URL"] = FIXTURE  # deliberately never read ambient credentials
    from app.config import get_settings
    from app.tools.grounded_sql import build_grounded_query, data_query_reason
    from app.tools.schema_inspector import SchemaInspector
    from app.tools.sql_executor import SQLExecutor
    get_settings.cache_clear()

    engine = create_async_engine(FIXTURE, connect_args={"timeout": 5})
    try:
        async with engine.begin() as conn:
            assert (await conn.execute(text("SELECT current_database()"))).scalar_one() == "metric_sql_ci"
            assert (await conn.execute(text("SELECT to_regclass('public.orders')"))).scalar_one() is None
            await conn.execute(text("CREATE TABLE public.orders (order_id integer PRIMARY KEY, order_date date, revenue numeric(12,2))"))
            await conn.execute(text("INSERT INTO public.orders VALUES (:id,:day,:value)"), [
                {"id":1,"day":date(2026,1,2),"value":Decimal("100")},
                {"id":2,"day":date(2026,1,5),"value":Decimal("50")},
                {"id":3,"day":date(2026,2,1),"value":Decimal("220")},
                {"id":4,"day":date(2026,2,20),"value":Decimal("30")},
                {"id":5,"day":date(2026,3,1),"value":None},
                {"id":6,"day":None,"value":Decimal("999")},
            ])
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
            ("2026-01", Decimal("150")), ("2026-02", Decimal("250")), ("2026-03", None)]
        read_only = await executor.execute(FIXTURE, "SELECT current_setting('transaction_read_only') AS mode FROM public.orders LIMIT 1")
        assert read_only["success"] and read_only["rows"] == [{"mode":"on"}], read_only
        assert data_query_reason("SELECT CAST(1 AS numeric) AS revenue FROM public.orders", schema)
        print("PostgreSQL gate: actual schema metadata, grounded monthly revenue, preserved NULL, read-only transaction, placeholder refusal.")
    finally:
        await engine.dispose()
        get_settings.cache_clear()


if __name__ == "__main__":
    asyncio.run(main())
