"""Synthetic, actual DuckDB tests of the narrow calendar/grain fallback."""
from datetime import date, datetime, timezone
from decimal import Decimal

import duckdb
import pytest

from app.tools.grounded_sql import build_grounded_query, data_query_reason
from app.tools.sql_validator import validate_sql

TABLE = {"columns":[
    {"name":"order_date","type":"date","nullable":True},
    {"name":"revenue","type":"numeric","nullable":True},
    {"name":"region","type":"text","nullable":True},
    {"name":"product","type":"text","nullable":False},
]}
SCHEMA = {"tables":{"orders":TABLE},"truncated":False}


def run_query(question, schema=SCHEMA, rows=None, ddl="order_date DATE, revenue DECIMAL(12,2), region VARCHAR, product VARCHAR", limit=100):
    query = build_grounded_query(question, schema, limit)
    assert query.sql, query.reason
    assert validate_sql(query.sql).is_valid and data_query_reason(query.sql, schema) == ""
    con = duckdb.connect(":memory:")
    try:
        con.execute("CREATE SCHEMA public")
        con.execute(f"CREATE TABLE public.orders ({ddl})")
        con.executemany("INSERT INTO public.orders VALUES (?, ?, ?, ?)", rows or [
            (date(2025,12,31),Decimal("999"),"East","a"),
            (date(2026,1,1),Decimal("100"),"West","a"),
            (date(2026,1,31),Decimal("50"),"West","b"),
            (date(2026,1,15),Decimal("100"),None,"a"),
            (date(2026,2,1),Decimal("220"),"East","a"),
            (date(2026,2,28),Decimal("30"),"East","b"),
            (date(2026,3,1),None,"West","b"),
            (date(2026,3,31),Decimal("40"),None,"a"),
            (date(2026,4,1),Decimal("999"),"West","b"),
            (None,Decimal("888"),"West","b"),
        ])
        return query, con.execute(query.sql).fetchall()
    finally:
        con.close()


def test_explicit_calendar_month_region_honors_boundaries_nullable_grain_and_null_metric():
    query, rows = run_query("monthly aggregated revenue by region from 2026-01 through 2026-03")
    assert [(r[0].strftime("%Y-%m"),r[1],r[2]) for r in rows] == [
        ("2026-01","West",Decimal("150")),
        ("2026-01",None,Decimal("100")),
        ("2026-02","East",Decimal("250")),
        ("2026-03","West",None),
        ("2026-03",None,Decimal("40")),
    ]
    assert "2026-01-01 inclusive to 2026-04-01 exclusive" in query.scope
    assert "one row per observed grain" in query.scope and "possibly partial" in query.scope
    assert ">= DATE '2026-01-01'" in query.sql and "< DATE '2026-04-01'" in query.sql


@pytest.mark.parametrize("question", ["total revenue by region for 2026-02",
                                     "sum revenue by region during 2026-02",
                                     "aggregate revenue by region in 2026-02"])
def test_single_month_dimension_only(question):
    query, rows = run_query(question)
    assert rows == [("East",Decimal("250"))]
    assert "date_trunc" not in query.sql


def test_scalar_filtered_sum_and_count_and_bounded_group_limit():
    assert run_query("sum revenue between 2026-01 and 2026-02")[1] == [(Decimal("500"),)]
    assert run_query("count rows from orders by region for 2026-01")[1] == [("West",2),(None,1)]
    query, rows = run_query("monthly revenue by month and region between 2026-01 and 2026-03", limit=2)
    assert len(rows) == 2 and "possibly partial" in query.scope
    assert "LIMIT 2" in query.sql


@pytest.mark.parametrize("question",[
    "monthly revenue from 2026-03 through 2026-01",
    "monthly revenue from 2026-00 to 2026-03",
    "monthly revenue from 2026-01-02 to 2026-01-31",
    "monthly revenue from 2010-01 to 2026-03",
    "monthly revenue for 2026-02 and for 2026-03",
    "monthly revenue last month",
    "monthly revenue by region and product from 2026-01 to 2026-03",
    "monthly revenue by region, product from 2026-01 to 2026-03",
    "monthly revenue by region in West from 2026-01 to 2026-03",
    "total revenue for East",
    "total revenue in USD",
    "monthly revenue by revenue from 2026-01 to 2026-03",
    "monthly revenue by nonexistent_dimension from 2026-01 to 2026-03",
    "monthly revenue by region from 2026-01 to 2026-03 order by revenue",
    "monthly revenue from 2026-01 to 2026-03 and profit",
    "monthly revenue join another_table",
])
def test_malformed_or_unsupported_never_silently_substitutes(question):
    query = build_grounded_query(question, SCHEMA, 100)
    assert query.sql is None and query.reason


def test_ambiguous_date_and_currency_refuse_and_exact_explicit_mapping_works():
    multi_date = {"tables":{"orders":{"columns":[*TABLE["columns"], {"name":"receipt_date","type":"date"}]}}}
    assert build_grounded_query("total revenue for 2026-01", multi_date, 100).sql is None
    explicit = build_grounded_query("total revenue using order_date for 2026-01", multi_date, 100)
    assert explicit.sql and 't."order_date" >= DATE' in explicit.sql
    currency = {"tables":{"orders":{"columns":[*TABLE["columns"],{"name":"currency","type":"text","nullable":False}]}}}
    assert build_grounded_query("monthly revenue by region for 2026-01", currency, 100).sql is None
    unit_grain = build_grounded_query("monthly revenue by currency for 2026-01", currency, 100)
    assert unit_grain.sql and 't."currency" AS dimension' in unit_grain.sql
    nullable = {"tables":{"orders":{"columns":[*TABLE["columns"],{"name":"currency","type":"text","nullable":True}]}}}
    assert build_grounded_query("monthly revenue by currency for 2026-01", nullable, 100).sql is None


def test_zoned_timestamp_requires_explicit_utc_and_month_boundary_is_utc():
    zoned = {"tables":{"orders":{"columns":[{"name":"order_date","type":"timestamptz","nullable":True},*TABLE["columns"][1:]]}}}
    assert build_grounded_query("monthly revenue for 2026-01", zoned, 100).sql is None
    query, rows = run_query("monthly revenue for 2026-01 in UTC", zoned,
        ddl="order_date TIMESTAMPTZ, revenue DECIMAL(12,2), region VARCHAR, product VARCHAR",
        rows=[(datetime(2025,12,31,23,59,tzinfo=timezone.utc),Decimal("999"),"East","a"),
              (datetime(2026,1,1,0,0,tzinfo=timezone.utc),Decimal("150"),"East","a"),
              (datetime(2026,2,1,0,0,tzinfo=timezone.utc),Decimal("999"),"East","a")])
    assert [(r[0].strftime("%Y-%m"),r[1]) for r in rows] == [("2026-01",Decimal("150"))]
    assert "AT TIME ZONE 'UTC'" in query.sql and "TIMESTAMPTZ '2026-01-01 00:00:00+00'" in query.sql


def test_explicit_date_cannot_borrow_metadata_from_another_table():
    schema = {"tables":{**SCHEMA["tables"], "events":{"columns":[{"name":"event_date","type":"date"}]}}}
    assert build_grounded_query("total revenue from orders using event_date for 2026-01", schema, 100).sql is None
    unit = {"tables":{"orders":{"columns":[*TABLE["columns"],{"name":"billing_currency","type":"text","nullable":False}]}}}
    assert build_grounded_query("total revenue for 2026-01", unit, 100).sql is None
