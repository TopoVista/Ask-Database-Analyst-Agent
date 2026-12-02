"""Tests for InvestigationPlanner — deterministic DAG planning and task routing."""
from __future__ import annotations

import pytest

from app.schemas.documents import BusinessContextSchema, ReportedClaimSchema, SourceCitationSchema
from app.services.investigation_planner import (
    MAX_SQL_TASKS,
    MAX_TASKS_PER_INVESTIGATION,
    CapabilitySpec,
    InvestigationPlanner,
    get_capability,
    list_capabilities,
)


# ------------------------------------------------------------------
# Fixtures
# ------------------------------------------------------------------

def _make_context(
    *,
    metrics: list[str] | None = None,
    periods: list[str] | None = None,
    caps: list[str] | None = None,
    claims: int = 0,
) -> BusinessContextSchema:
    claim_objs = []
    for i in range(claims):
        cite = SourceCitationSchema(
            document_id="doc-1",
            content_hash="abc123",
            page_number=1,
            excerpt=f"Revenue declined by {i + 1}%.",
            extraction_method="pypdf_text",
        )
        claim_objs.append(
            ReportedClaimSchema(
                claim_id=f"claim-{i + 1}",
                claim_text=f"Revenue declined by {i + 1}%.",
                numerical_value=f"{i + 1}%",
                direction="decrease",
                validation_status="unverified_document_claim",
                evidence_type="reported_claim",
                citation=cite,
            )
        )
    return BusinessContextSchema(
        business_objective="Investigate revenue decline",
        relevant_metrics=metrics or ["revenue", "margin"],
        time_periods=periods or ["Q2 2024", "Q3 2024"],
        potentially_relevant_capabilities=caps or ["document_intelligence"],
        reported_claims=claim_objs,
    )


# ------------------------------------------------------------------
# Registry tests
# ------------------------------------------------------------------

def test_capability_registry_has_expected_capabilities():
    caps = {s.capability_id for s in list_capabilities()}
    assert "document_intelligence" in caps
    assert "sql_execution" in caps
    assert "historical_replay" in caps
    assert "metric_contracts" in caps
    assert "reconciliation" in caps


def test_registry_sorted_by_descending_weight():
    caps = list_capabilities()
    weights = [c.weight for c in caps]
    assert weights == sorted(weights, reverse=True)


def test_get_capability_returns_spec():
    spec = get_capability("sql_execution")
    assert isinstance(spec, CapabilitySpec)
    assert spec.is_sql_task is True
    assert spec.requires_connection is True


def test_get_capability_unknown_returns_none():
    assert get_capability("nonexistent_cap") is None


# ------------------------------------------------------------------
# Planner tests — document-only mode
# ------------------------------------------------------------------

def test_plan_document_only_always_starts_with_document_intelligence():
    planner = InvestigationPlanner()
    ctx = _make_context(caps=["document_intelligence"])
    tasks = planner.plan(ctx, has_connection=False)
    assert tasks[0].capability_id == "document_intelligence"


def test_plan_document_only_excludes_connection_tasks():
    planner = InvestigationPlanner()
    ctx = _make_context(caps=["document_intelligence", "sql_execution", "historical_replay"])
    tasks = planner.plan(ctx, has_connection=False)
    cap_ids = {t.capability_id for t in tasks}
    assert "sql_execution" not in cap_ids
    assert "historical_replay" not in cap_ids


def test_plan_connected_includes_sql_up_to_max():
    planner = InvestigationPlanner()
    ctx = _make_context(
        caps=[
            "document_intelligence",
            "sql_execution",
            "sql_regression",
            "historical_replay",
            "metric_contracts",
        ]
    )
    tasks = planner.plan(ctx, has_connection=True)
    sql_tasks = [t for t in tasks if get_capability(t.capability_id) and get_capability(t.capability_id).is_sql_task]
    assert len(sql_tasks) <= MAX_SQL_TASKS


def test_plan_caps_total_tasks():
    planner = InvestigationPlanner()
    ctx = _make_context(
        caps=[
            "document_intelligence",
            "sql_execution",
            "sql_regression",
            "historical_replay",
            "metric_contracts",
            "reconciliation",
            "dataset_diff",
            "join_audit",
        ]
    )
    tasks = planner.plan(ctx, has_connection=True, has_datasets=True)
    assert len(tasks) <= MAX_TASKS_PER_INVESTIGATION


def test_plan_no_duplicate_capabilities():
    planner = InvestigationPlanner()
    ctx = _make_context(
        caps=["document_intelligence", "document_intelligence", "sql_execution"]
    )
    tasks = planner.plan(ctx, has_connection=True)
    cap_ids = [t.capability_id for t in tasks]
    assert len(cap_ids) == len(set(cap_ids))


def test_plan_non_first_tasks_depend_on_first():
    planner = InvestigationPlanner()
    ctx = _make_context(caps=["document_intelligence", "sql_execution"])
    tasks = planner.plan(ctx, has_connection=True)
    if len(tasks) > 1:
        first_key = tasks[0].task_key
        for task in tasks[1:]:
            assert first_key in task.depends_on


def test_plan_task_keys_are_unique():
    planner = InvestigationPlanner()
    ctx = _make_context(caps=["document_intelligence", "sql_execution", "reconciliation"])
    tasks = planner.plan(ctx, has_connection=True, has_datasets=True)
    keys = [t.task_key for t in tasks]
    assert len(keys) == len(set(keys))


def test_plan_inputs_contain_metric_hint():
    planner = InvestigationPlanner()
    ctx = _make_context(metrics=["revenue"], caps=["document_intelligence"])
    tasks = planner.plan(ctx)
    assert tasks[0].inputs.get("metric_hint") == "revenue"


def test_plan_with_claims_records_claim_count():
    planner = InvestigationPlanner()
    ctx = _make_context(caps=["document_intelligence"], claims=5)
    tasks = planner.plan(ctx)
    assert tasks[0].inputs.get("claim_count") == 5


def test_plan_financial_report_recommends_sql():
    """Financial document context should include SQL capabilities when connection present."""
    planner = InvestigationPlanner()
    ctx = _make_context(
        caps=["document_intelligence", "sql_execution", "historical_replay", "metric_contracts"]
    )
    tasks = planner.plan(ctx, has_connection=True)
    cap_ids = {t.capability_id for t in tasks}
    assert "sql_execution" in cap_ids


# ------------------------------------------------------------------
# Task runner integration (synchronous stubs)
# ------------------------------------------------------------------

@pytest.mark.asyncio
async def test_run_document_intelligence_task():
    from app.services.investigation_planner import _run_task, PlannedTask

    task = PlannedTask(
        task_key="task-1-document-intelligence",
        capability_id="document_intelligence",
        title="Extract document evidence",
    )
    ctx = _make_context(claims=3)
    output = await _run_task(task, context=ctx, dep_outputs={}, connection_string=None)
    assert output["status"] == "completed"
    assert output["claim_count"] == 3
    assert "insight" in output
    assert isinstance(output["evidence_refs"], list)


@pytest.mark.asyncio
async def test_run_sql_task_without_connection_returns_skipped():
    from app.services.investigation_planner import _run_task, PlannedTask

    task = PlannedTask(
        task_key="task-2-sql-execution",
        capability_id="sql_execution",
        title="Execute SQL verification",
    )
    ctx = _make_context()
    output = await _run_task(task, context=ctx, dep_outputs={}, connection_string=None)
    assert output["status"] == "skipped"
    assert "connection" in output["reason"].lower()


@pytest.mark.asyncio
async def test_run_document_sql_executes_only_explicit_metric_definition(monkeypatch):
    from app.services.investigation_planner import _run_task, PlannedTask

    async def fake_execute(self, connection_string: str, sql: str, timeout=None):
        assert connection_string == "postgresql+asyncpg://authorized"
        assert sql == "SELECT 42 AS revenue;"
        return {
            "success": True,
            "rows": [{"revenue": 42, "customer_name": "not-retained"}],
            "columns": ["revenue", "customer_name"],
            "row_count": 1,
            "error": None,
            "execution_time_ms": 4,
        }

    monkeypatch.setattr("app.services.investigation_planner.SQLExecutor.execute", fake_execute)
    task = PlannedTask(task_key="task-2-sql", capability_id="sql_execution", title="Execute SQL")
    context = _make_context()
    context.metric_definitions = {"v1": "SELECT 42 AS revenue;"}

    output = await _run_task(
        task,
        context=context,
        dep_outputs={},
        connection_string="postgresql+asyncpg://authorized",
    )

    assert output["status"] == "completed"
    assert output["numeric_values"] == {"revenue": 42}
    assert output["evidence_refs"][0]["kind"] == "document_metric_definition"


@pytest.mark.asyncio
async def test_run_historical_replay_without_immutable_evidence_is_skipped():
    from app.services.investigation_planner import _run_task, PlannedTask

    output = await _run_task(
        PlannedTask(task_key="task-3-replay", capability_id="historical_replay", title="Replay"),
        context=_make_context(),
        dep_outputs={},
        connection_string="postgresql+asyncpg://authorized",
    )

    assert output["status"] == "skipped"
    assert "immutable dataset versions" in output["reason"]


@pytest.mark.asyncio
async def test_run_unknown_capability_returns_unsupported():
    from app.services.investigation_planner import _run_task, PlannedTask

    task = PlannedTask(
        task_key="task-3-unknown",
        capability_id="totally_unknown_cap",
        title="Unknown",
    )
    ctx = _make_context()
    output = await _run_task(task, context=ctx, dep_outputs={}, connection_string=None)
    assert output["status"] == "unsupported"

