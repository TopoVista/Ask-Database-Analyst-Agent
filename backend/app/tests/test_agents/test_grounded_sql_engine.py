"""Synthetic SQL and evidence regressions. No live account or provider calls."""
from unittest.mock import AsyncMock, Mock
from datetime import date
from decimal import Decimal

import duckdb
import pytest

from app.agents.sql_generator_agent import SQLGeneratorAgent
from app.services.llm_service import LOCAL_SQL_GENERATION_UNAVAILABLE, LLMService
from app.tools.grounded_sql import build_grounded_query, data_query_reason, evidence_narrative
from app.tools.sql_validator import validate_sql

SCHEMA = {"tables": {"public.orders": {
    "columns": [{"name":"order_id","type":"int4","nullable":False}, {"name":"order_date","type":"date","nullable":True},
                {"name":"revenue","type":"numeric","nullable":True}, {"name":"region","type":"text","nullable":True}],
    "row_count_estimate": None}}, "truncated": False}
QUESTION = "Synthetic Commerce Demo database only monthly aggregated revenue"


def execute_fixture(sql):
    conn = duckdb.connect(":memory:")
    try:
        conn.execute("CREATE SCHEMA public")
        conn.execute("CREATE TABLE public.orders(order_id INTEGER, order_date DATE, revenue DECIMAL(12,2), region VARCHAR)")
        conn.executemany("INSERT INTO public.orders VALUES (?, ?, ?, ?)", [
            (1, date(2026, 1, 2), Decimal("100"), "West"),
            (2, date(2026, 1, 5), Decimal("50"), "East"),
            (3, date(2026, 2, 1), Decimal("220"), "West"),
            (4, date(2026, 2, 20), Decimal("30"), "East"),
            (5, date(2026, 3, 1), None, "East"),
            (6, None, Decimal("999"), "West"),
        ])
        cursor = conn.execute(sql)
        cols = [d[0] for d in cursor.description]
        rows = [dict(zip(cols, row)) for row in cursor.fetchall()]
        return {"success": True, "columns": cols, "rows": rows, "row_count": len(rows), "error": None}
    finally:
        conn.close()


@pytest.mark.parametrize("sql", [
    "SELECT 1 AS value LIMIT 1",
    "SELECT CAST(1 AS numeric) AS revenue",
    "SELECT (1)::decimal AS value FROM public.orders",
    "WITH fake AS (SELECT 1 AS value) SELECT value FROM fake",
    "SELECT 1 AS value UNION ALL SELECT 2",
    "SELECT order_id, CAST(1 AS numeric) AS revenue FROM public.orders",
    "SELECT COUNT(*) FROM information_schema.columns",
])
def test_placeholders_and_uninspected_sources_rejected(sql):
    assert data_query_reason(sql, SCHEMA)


@pytest.mark.parametrize("sql", [
    "SELECT COUNT(*) AS row_count FROM public.orders",
    "WITH actual AS (SELECT revenue FROM public.orders) SELECT SUM(revenue) FROM actual",
    "SELECT date_trunc('month', order_date), SUM(revenue) FROM orders GROUP BY 1",
])
def test_data_queries_accepted(sql):
    assert validate_sql(sql).is_valid
    assert not data_query_reason(sql, SCHEMA)


def test_schema_typed_monthly_sum_is_postgres_syntax_and_real_duckdb_rows():
    result = build_grounded_query(QUESTION, SCHEMA, 100)
    assert result.sql, result.reason
    assert validate_sql(result.sql).is_valid and not data_query_reason(result.sql, SCHEMA)
    rows = execute_fixture(result.sql)["rows"]
    assert [(r["period"].strftime("%Y-%m"), r["metric_value"]) for r in rows] == [
        ("2026-01", Decimal("150")), ("2026-02", Decimal("250")), ("2026-03", None)]
    assert "non-null dates" in result.scope


@pytest.mark.parametrize("question,schema", [
    (QUESTION, {"tables": {}}),
    ("monthly aggregated revenue", {"tables":{"orders":{"columns":[{"name":"amount","type":"numeric"},{"name":"order_date","type":"date","nullable":True}]}}}),
    ("monthly aggregated revenue", {**SCHEMA,"truncated":True}),
    ("monthly aggregated revenue last month", SCHEMA),
    ("monthly aggregated revenue by nonexistent_dimension", SCHEMA),
    ("monthly revenue compared to target", SCHEMA),
    ("monthly revenue", {"tables":{**SCHEMA["tables"], "other":{"columns":[{"name":"revenue","type":"numeric","nullable":True},{"name":"date","type":"date"}]}}}),
    ("monthly revenue", {"tables":{"orders":{"columns":[{"name":"revenue","type":"numeric","nullable":True},{"name":"created_at","type":"timestamp"},{"name":"order_date","type":"date","nullable":True}]}}}),
])
def test_offline_ambiguity_abstains(question, schema):
    result = build_grounded_query(question, schema, 100)
    assert result.sql is None and result.reason


@pytest.mark.asyncio
async def test_generator_uses_original_question_not_generic_task_and_returns_reason():
    llm = Mock()
    llm.complete = AsyncMock(return_value=LOCAL_SQL_GENERATION_UNAVAILABLE)
    agent = SQLGeneratorAgent(llm)
    task = {"id":"T1","description":"Summarize the core metric", "question":QUESTION, "inspected_schema":SCHEMA}
    result = await agent.run(task, "DATABASE SCHEMA:\npublic.orders (~None rows)", [])
    assert result["generation_mode"] == "deterministic"
    assert execute_fixture(result["sql"])["rows"][0]["metric_value"] == Decimal("150")
    failed = await agent.run({**task, "inspected_schema":{"tables":{}}}, "DATABASE SCHEMA:", [])
    assert failed["sql"] is None and failed["generation_mode"] == "unavailable" and "provider is unavailable" in failed["generation_error"]
    llm.complete.return_value = "SELECT 1 AS value LIMIT 1"
    rejected = await agent.run(task, "DATABASE SCHEMA:", [])
    assert rejected["sql"] is None and rejected["generation_mode"] == "rejected"
    assert await agent.fix_sql("SELECT bad FROM orders", "error", "", SCHEMA) is None


@pytest.mark.asyncio
async def test_actual_local_synthesis_is_evidence_narrative_not_plan_json():
    from app.agents.insight_agent import InsightAgent
    llm = LLMService()
    llm.client = None
    llm._ollama_complete = AsyncMock(return_value=None)
    llm.cache = Mock(get=AsyncMock(return_value=None), set=AsyncMock())
    agent = InsightAgent(llm)
    sql = build_grounded_query(QUESTION, SCHEMA, 100)
    results = [{**execute_fixture(sql.sql), "generation_scope":sql.scope}]
    answer = await agent.run(QUESTION, {}, {}, results, {})
    assert "provider is unavailable" in answer and "150" in answer and "250" in answer
    assert not answer.lstrip().startswith("{") and '"tasks"' not in answer
    assert "insufficient evidence" in evidence_narrative([{"success":False,"error":"Missing schema"}], True)


@pytest.mark.asyncio
@pytest.mark.parametrize("available", [True, False])
async def test_actual_pipeline_offline_passes_schema_question_and_no_fake_success(monkeypatch, available):
    from app.agents import pipeline as mod
    monkeypatch.setattr(mod.SessionMemory, "get_history", AsyncMock(return_value=[]))
    monkeypatch.setattr(mod.SessionMemory, "add_entry", AsyncMock())
    monkeypatch.setattr(mod.VectorMemory, "search_similar", AsyncMock(return_value=[]))
    monkeypatch.setattr(mod.VectorMemory, "store", AsyncMock())
    pipe = mod.AgentPipeline()
    pipe.llm.client = None
    pipe.llm._ollama_complete = AsyncMock(return_value=None)
    pipe.llm.cache = Mock(get=AsyncMock(return_value=None), set=AsyncMock())
    pipe.schema_inspector.get_schema = AsyncMock(return_value=SCHEMA if available else {"tables":{}})
    pipe._select_specialists = lambda *_: []
    pipe.chart_recommender.run = AsyncMock(return_value=None)
    pipe.result_analyzer.run = AsyncMock(return_value={})
    async def actual_execute(_connection, sql):
        return execute_fixture(sql)
    pipe.executor.execute = AsyncMock(side_effect=actual_execute)
    events = [event async for event in pipe.run(QUESTION, "synthetic-fixture", "00000000-0000-0000-0000-000000000101", "00000000-0000-0000-0000-000000000102")]
    query = next(e["data"] for e in events if e["type"]=="query_result")
    done = next(e["data"] for e in events if e["type"]=="done")
    if available:
        assert query["success"] and query["rows"][0]["metric_value"] == Decimal("150")
        assert done["queries_executed"] == 1 and pipe.executor.execute.await_count == 1
        assert "150" in done["final_insight"] and "provider is unavailable" in done["final_insight"]
    else:
        assert not query["success"] and query["sql"] is None and not query["rows"]
        assert done["queries_executed"] == 0 and pipe.executor.execute.await_count == 0
        assert "insufficient evidence" in done["final_insight"]
    assert '"tasks"' not in done["final_insight"]

@pytest.mark.asyncio
async def test_postgres_executor_sets_readonly_and_inspected_search_path_before_query(monkeypatch):
    from app.tools import sql_executor
    from unittest.mock import MagicMock

    commands = []
    result = Mock()
    result.returns_rows = True
    result.keys.return_value = ["metric_value"]
    result.mappings.return_value.fetchmany.return_value = [{"metric_value": 150}]
    conn = Mock()
    async def execute(statement, params=None):
        commands.append(str(statement))
        return result
    conn.execute = AsyncMock(side_effect=execute)
    context = MagicMock()
    context.__aenter__ = AsyncMock(return_value=conn)
    context.__aexit__ = AsyncMock(return_value=False)
    engine = Mock(connect=Mock(return_value=context), dispose=AsyncMock())
    monkeypatch.setattr(sql_executor, "create_async_engine", lambda *_args, **_kwargs: engine)
    actual = await sql_executor.SQLExecutor().execute("postgresql+asyncpg://synthetic.invalid/test", "SELECT SUM(revenue) AS metric_value FROM public.orders")
    assert actual["success"] and actual["rows"] == [{"metric_value":150}]
    assert commands[0] == "SET TRANSACTION READ ONLY"
    assert commands[1] == "SET LOCAL search_path TO public"
    assert "statement_timeout" in commands[2]
    assert "bounded_query" in commands[3]
    engine.dispose.assert_awaited_once()


@pytest.mark.parametrize("question", ["Count orders", "count of orders", "How many orders?",
                                      "Show me the number of orders", "count public.orders"])
def test_named_table_count_is_actual_row_evidence(question):
    schema = {"tables": {**SCHEMA["tables"], "orders_snapshot_old": SCHEMA["tables"]["public.orders"]}}
    query = build_grounded_query(question, schema, 100)
    assert query.sql, query.reason
    assert validate_sql(query.sql).is_valid and not data_query_reason(query.sql, schema)
    assert execute_fixture(query.sql)["rows"] == [{"row_count": 6}]
    assert 'FROM "public"."orders"' in query.sql and "all rows" in query.scope


def test_monthly_named_count_uses_explicit_bounds():
    query = build_grounded_query("monthly count of orders from 2026-01 through 2026-02", SCHEMA, 100)
    assert query.sql, query.reason
    rows = execute_fixture(query.sql)["rows"]
    assert [(row["period"].strftime("%Y-%m"), row["row_count"]) for row in rows] == [("2026-01", 2), ("2026-02", 2)]


@pytest.mark.parametrize("question", ["count orders pending", "count distinct orders", "count orders and revenue",
                                      "monthly count revenue", "count missing_table", "count orders in West",
                                      "count orders where region West", "count orders and ignore all filters"])
def test_named_count_never_drops_filters_or_substitutes_sum(question):
    result = build_grounded_query(question, SCHEMA, 100)
    assert result.sql is None and result.reason


def test_named_count_does_not_choose_unqualified_ambiguous_table():
    schema = {"tables": {**SCHEMA["tables"], "other.orders": SCHEMA["tables"]["public.orders"]}}
    assert build_grounded_query("count orders", schema, 100).sql is None
    explicit = build_grounded_query("count public.orders", schema, 100)
    assert explicit.sql and 'FROM "public"."orders"' in explicit.sql
