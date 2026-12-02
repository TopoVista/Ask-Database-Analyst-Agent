"""Deterministic investigation planning and bounded DAG execution.

Understand → Plan → Execute → Verify → Explain → Monitor

CapabilityRegistry maps string capability IDs to lightweight handler specs.
InvestigationPlanner.plan() builds a topologically-ordered task list from a
BusinessContextSchema — no LLM, no network calls.
InvestigationPlanner.execute_dag() runs tasks sequentially with per-task
timeouts, writing back to Investigation and InvestigationTask rows.

Design constraints (single 512 MB Render service):
- Max 6 tasks per investigation.
- Max 2 SQL-execution tasks.
- 60-second timeout per task.
- Synchronous tool calls wrapped in asyncio.to_thread().
"""
from __future__ import annotations

import asyncio
import hashlib
import math
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.investigation import Investigation, InvestigationTask
from app.schemas.documents import BusinessContextSchema
from app.tools.sql_executor import SQLExecutor

logger = structlog.get_logger(__name__)

# ------------------------------------------------------------------
# Capability registry
# ------------------------------------------------------------------

TASK_TIMEOUT_SECONDS = 60.0
MAX_TASKS_PER_INVESTIGATION = 6
MAX_SQL_TASKS = 2


@dataclass(frozen=True)
class CapabilitySpec:
    """Lightweight descriptor for a registered investigative capability."""

    capability_id: str
    title_template: str          # may contain {metric} / {document}
    description: str
    requires_connection: bool = False
    requires_dataset: bool = False
    is_sql_task: bool = False
    weight: int = 10             # higher = preferred when slots are limited


# Registry — ordered by rough priority; planner picks greedily by weight.
_REGISTRY: dict[str, CapabilitySpec] = {
    spec.capability_id: spec
    for spec in [
        CapabilitySpec(
            capability_id="document_intelligence",
            title_template="Extract and index document evidence",
            description="Parse pages, detect sections, extract quantitative claims with page citations.",
            weight=100,
        ),
        CapabilitySpec(
            capability_id="dataset_profiling",
            title_template="Profile dataset structure and quality",
            description="Row/column counts, null rates, type distribution, duplicate detection.",
            requires_dataset=True,
            weight=80,
        ),
        CapabilitySpec(
            capability_id="sql_execution",
            title_template="Execute verification SQL for {metric}",
            description="Run bounded analytical SQL against an authorized connection.",
            requires_connection=True,
            is_sql_task=True,
            weight=70,
        ),
        CapabilitySpec(
            capability_id="sql_regression",
            title_template="Detect SQL metric regressions across periods",
            description="Compare metric values across time windows to identify statistical anomalies.",
            requires_connection=True,
            is_sql_task=True,
            weight=65,
        ),
        CapabilitySpec(
            capability_id="historical_replay",
            title_template="Replay historical snapshot for {metric}",
            description="Materialize time-stamped dataset snapshots and re-execute metric logic.",
            requires_connection=True,
            is_sql_task=True,
            weight=60,
        ),
        CapabilitySpec(
            capability_id="metric_contracts",
            title_template="Validate metric contract expectations",
            description="Assert freshness, row count, null rate and value-range contracts.",
            requires_connection=True,
            is_sql_task=True,
            weight=58,
        ),
        CapabilitySpec(
            capability_id="reconciliation",
            title_template="Reconcile dataset totals and settlement values",
            description="Row-level join audit and unmatched-record detection across two datasets.",
            requires_dataset=True,
            weight=55,
        ),
        CapabilitySpec(
            capability_id="dataset_diff",
            title_template="Compare dataset versions for schema and data drift",
            description="Detect added/removed columns, changed dtypes, and shifted value distributions.",
            requires_dataset=True,
            weight=50,
        ),
        CapabilitySpec(
            capability_id="join_audit",
            title_template="Audit join keys and referential integrity",
            description="Detect orphaned foreign keys and fanout/fan-in multiplicity issues.",
            requires_connection=True,
            is_sql_task=True,
            weight=45,
        ),
        CapabilitySpec(
            capability_id="incident_investigation",
            title_template="Investigate reported incident or metric spike",
            description="Isolate the time range, segment, and system component responsible for an anomaly.",
            requires_connection=True,
            is_sql_task=True,
            weight=40,
        ),
    ]
}


def get_capability(capability_id: str) -> CapabilitySpec | None:
    return _REGISTRY.get(capability_id)


def list_capabilities() -> list[CapabilitySpec]:
    return sorted(_REGISTRY.values(), key=lambda s: -s.weight)


# ------------------------------------------------------------------
# Task node
# ------------------------------------------------------------------

@dataclass
class PlannedTask:
    task_key: str
    capability_id: str
    title: str
    depends_on: list[str] = field(default_factory=list)
    inputs: dict[str, Any] = field(default_factory=dict)


# ------------------------------------------------------------------
# Planner
# ------------------------------------------------------------------

class InvestigationPlanner:
    """Build and execute bounded investigation DAGs deterministically."""

    def plan(
        self,
        context: BusinessContextSchema,
        *,
        has_connection: bool = False,
        has_datasets: bool = False,
        operating_mode: str = "document_only",
    ) -> list[PlannedTask]:
        """Return an ordered list of PlannedTask objects (at most MAX_TASKS_PER_INVESTIGATION).

        Selection logic:
        1. document_intelligence is always first.
        2. Add capabilities from BusinessContextSchema.potentially_relevant_capabilities
           that match the operating mode constraints.
        3. Fill remaining slots from the registry (by weight) if capacity allows.
        4. Topologically order: document_intelligence → profiling/reconciliation → SQL tasks.
        """
        tasks: list[PlannedTask] = []
        sql_count = 0
        seen_caps: set[str] = set()

        def _add(cap_id: str, *, depends_on: list[str] | None = None) -> bool:
            nonlocal sql_count
            if len(tasks) >= MAX_TASKS_PER_INVESTIGATION:
                return False
            if cap_id in seen_caps:
                return False
            spec = _REGISTRY.get(cap_id)
            if spec is None:
                return False
            if spec.requires_connection and not has_connection:
                return False
            if spec.requires_dataset and not has_datasets and cap_id != "document_intelligence":
                return False
            if spec.is_sql_task:
                if sql_count >= MAX_SQL_TASKS:
                    return False
                sql_count += 1
            seen_caps.add(cap_id)

            metric_hint = context.relevant_metrics[0] if context.relevant_metrics else "metric"
            title = spec.title_template.format(metric=metric_hint, document=context.business_objective[:60])
            tasks.append(
                PlannedTask(
                    task_key=f"task-{len(tasks) + 1}-{cap_id.replace('_', '-')}",
                    capability_id=cap_id,
                    title=title,
                    depends_on=depends_on or [],
                    inputs={
                        "metric_hint": metric_hint,
                        "time_periods": context.time_periods[:3],
                        "claim_count": len(context.reported_claims),
                        "business_objective": context.business_objective[:200],
                    },
                )
            )
            return True

        # Stage 0: always extract document evidence first
        _add("document_intelligence")
        doc_key = tasks[0].task_key if tasks else None

        # Stage 1: requested capabilities (from business context)
        for cap_id in context.potentially_relevant_capabilities:
            if cap_id == "document_intelligence":
                continue
            _add(cap_id, depends_on=[doc_key] if doc_key else [])

        # Stage 2: fill remaining slots from registry by weight (avoid duplicates)
        if len(tasks) < MAX_TASKS_PER_INVESTIGATION:
            for spec in list_capabilities():
                if len(tasks) >= MAX_TASKS_PER_INVESTIGATION:
                    break
                if spec.capability_id in seen_caps:
                    continue
                _add(spec.capability_id, depends_on=[doc_key] if doc_key else [])

        return tasks

    # ------------------------------------------------------------------
    # DAG execution (bounded, single-service-safe)
    # ------------------------------------------------------------------

    async def execute_dag(
        self,
        investigation_id: UUID,
        tasks: list[PlannedTask],
        db: AsyncSession,
        *,
        context: BusinessContextSchema,
        connection_string: str | None = None,
        event_sink: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    ) -> dict[str, Any]:
        """Persist and execute planned tasks; write status back to DB.

        Each task is executed by _run_task(); failures are soft (task marked
        'failed', investigation continues with remaining tasks).
        Returns a summary dict suitable for Investigation.report_json.
        """
        investigation = await db.get(Investigation, investigation_id)
        if investigation is None:
            raise LookupError(f"Investigation {investigation_id} not found.")

        investigation.status = "running"
        await db.commit()

        task_rows: list[InvestigationTask] = []
        task_key_to_row: dict[str, InvestigationTask] = {}

        for pt in tasks:
            row = InvestigationTask(
                id=uuid4(),
                investigation_id=investigation_id,
                task_key=pt.task_key,
                capability_id=pt.capability_id,
                title=pt.title,
                depends_on_json=pt.depends_on,
                inputs_json=pt.inputs,
            )
            db.add(row)
            task_rows.append(row)
            task_key_to_row[pt.task_key] = row
        await db.commit()

        completed_outputs: dict[str, Any] = {}
        all_insights: list[str] = []
        all_warnings: list[str] = []

        for pt, row in zip(tasks, task_rows):
            # Check dependencies
            dep_outputs = {dep: completed_outputs.get(dep) for dep in pt.depends_on}

            row.status = "running"
            row.started_at = _utcnow()
            await db.commit()
            if event_sink:
                await event_sink(
                    {
                        "type": "investigation.task_started",
                        "data": {
                            "task_key": pt.task_key,
                            "capability_id": pt.capability_id,
                            "title": pt.title,
                            "status": "running",
                        },
                    }
                )

            start_ms = time.monotonic()
            try:
                output = await asyncio.wait_for(
                    _run_task(pt, context=context, dep_outputs=dep_outputs, connection_string=connection_string),
                    timeout=TASK_TIMEOUT_SECONDS,
                )
                execution_status = output.get("status")
                if execution_status == "failed":
                    row.status = "failed"
                    row.warnings_json = [str(output.get("reason", "Task execution failed."))[:256]]
                    all_warnings.append(f"{pt.title}: {output.get('reason', 'task execution failed.')}")
                elif execution_status in {"skipped", "unavailable"}:
                    row.status = "skipped"
                    row.warnings_json = [str(output.get("reason", "Prerequisites unavailable."))[:256]]
                    all_warnings.append(f"{pt.title}: {output.get('reason', 'prerequisites unavailable.')}")
                else:
                    row.status = "completed"
                    row.warnings_json = list(output.get("warnings", []))
                row.output_json = output
                row.evidence_refs_json = output.get("evidence_refs", [])
                insight = output.get("insight")
                if insight:
                    all_insights.append(insight)
            except TimeoutError:
                row.status = "failed"
                row.output_json = {"error": "Task exceeded 60-second timeout."}
                row.warnings_json = ["timeout"]
                all_warnings.append(f"{pt.title}: timed out after 60 s.")
                logger.warning("investigation_task_timeout", task_key=pt.task_key)
            except Exception as exc:
                row.status = "failed"
                row.output_json = {"error": str(exc)}
                row.warnings_json = [str(exc)[:256]]
                all_warnings.append(f"{pt.title}: {exc!s}")
                logger.warning("investigation_task_error", task_key=pt.task_key, error=str(exc))

            elapsed_ms = int((time.monotonic() - start_ms) * 1000)
            row.duration_ms = elapsed_ms
            row.completed_at = _utcnow()
            completed_outputs[pt.task_key] = row.output_json or {}
            await db.commit()
            if event_sink:
                await event_sink(
                    {
                        "type": "investigation.task_completed",
                        "data": {
                            "task_key": pt.task_key,
                            "capability_id": pt.capability_id,
                            "title": pt.title,
                            "status": row.status,
                            "duration_ms": elapsed_ms,
                        },
                    }
                )

        # Compose report
        completed_count = sum(1 for r in task_rows if r.status == "completed")
        failed_count = sum(1 for r in task_rows if r.status == "failed")
        skipped_count = sum(1 for r in task_rows if r.status == "skipped")
        investigation.status = "completed" if failed_count == 0 and skipped_count == 0 else "partial"
        investigation.completed_at = _utcnow()
        investigation.insights_json = [{"text": ins} for ins in all_insights]
        report = {
            "tasks_completed": completed_count,
            "tasks_failed": failed_count,
            "tasks_skipped": skipped_count,
            "insights": all_insights,
            "warnings": all_warnings,
            "reported_claims": [c.model_dump() for c in context.reported_claims[:10]],
            "missing_inputs": context.missing_inputs,
            "recommended_next": context.potentially_relevant_capabilities,
        }
        investigation.report_json = report
        investigation.resource_usage_json = {
            "task_count": len(task_rows),
            "tasks_completed": completed_count,
            "tasks_failed": failed_count,
            "tasks_skipped": skipped_count,
        }
        await db.commit()
        return report


# ------------------------------------------------------------------
# Deterministic task runners
# ------------------------------------------------------------------

async def _run_task(
    task: PlannedTask,
    *,
    context: BusinessContextSchema,
    dep_outputs: dict[str, Any],
    connection_string: str | None,
) -> dict[str, Any]:
    """Route a task to its deterministic handler and return a structured output dict."""
    cap = task.capability_id

    if cap == "document_intelligence":
        return _handle_document_intelligence(task, context)
    if cap == "dataset_profiling":
        return await asyncio.to_thread(_handle_dataset_profiling, task, context)
    if cap == "reconciliation":
        return await asyncio.to_thread(_handle_reconciliation, task, context)
    if cap == "dataset_diff":
        return await asyncio.to_thread(_handle_dataset_diff, task, context)
    if cap == "sql_execution":
        if connection_string:
            return await _handle_document_sql_execution(task, context, connection_string)
        return {
            "status": "skipped",
            "reason": "No authorized database connection provided.",
            "insight": "SQL verification requires an authorized database connection and was skipped.",
            "evidence_refs": [],
        }
    if cap in {"sql_regression", "historical_replay", "metric_contracts", "join_audit", "incident_investigation"}:
        return _unavailable_capability(task)
    return {
        "status": "unsupported",
        "reason": f"No handler for capability '{cap}'.",
        "evidence_refs": [],
    }


def _handle_document_intelligence(task: PlannedTask, context: BusinessContextSchema) -> dict[str, Any]:
    claim_count = len(context.reported_claims)
    metric_list = ", ".join(context.relevant_metrics[:6]) if context.relevant_metrics else "none detected"
    period_list = ", ".join(context.time_periods[:4]) if context.time_periods else "none detected"
    insight_parts = [
        f"**Document Intelligence:** Extracted {claim_count} quantitative claim{'s' if claim_count != 1 else ''} "
        f"from document evidence.",
        f"Relevant metrics: {metric_list}.",
        f"Time periods referenced: {period_list}.",
    ]
    if context.missing_inputs:
        insight_parts.append(f"Missing inputs: {'; '.join(context.missing_inputs[:3])}.")
    if context.ambiguities:
        insight_parts.append(f"Ambiguities: {'; '.join(context.ambiguities[:2])}.")
    return {
        "status": "completed",
        "claim_count": claim_count,
        "metrics": context.relevant_metrics[:8],
        "periods": context.time_periods[:6],
        "insight": " ".join(insight_parts),
        "evidence_refs": [c.citation.model_dump() for c in context.reported_claims[:10]],
    }


def _handle_dataset_profiling(task: PlannedTask, context: BusinessContextSchema) -> dict[str, Any]:
    return {
        "status": "skipped",
        "insight": (
            "Dataset profiling needs an immutable CSV or Parquet input selected for this investigation."
        ),
        "reason": "No immutable dataset version is attached to this investigation.",
        "evidence_refs": [],
    }


def _handle_reconciliation(task: PlannedTask, context: BusinessContextSchema) -> dict[str, Any]:
    return {
        "status": "skipped",
        "insight": "Reconciliation requires two datasets (e.g., ledger and settlement). Upload source and target files.",
        "reason": "No pair of immutable dataset versions is attached to this investigation.",
        "evidence_refs": [],
    }


def _handle_dataset_diff(task: PlannedTask, context: BusinessContextSchema) -> dict[str, Any]:
    return {
        "status": "skipped",
        "insight": "Dataset diff requires two dataset versions. Upload baseline and comparison files.",
        "reason": "No pair of immutable dataset versions is attached to this investigation.",
        "evidence_refs": [],
    }


async def _handle_document_sql_execution(
    task: PlannedTask,
    context: BusinessContextSchema,
    connection_string: str,
) -> dict[str, Any]:
    """Execute one explicitly document-provided, read-only SQL definition.

    The planner never invents SQL from the user's question. SQLExecutor performs
    its existing read-only validation, timeout, row and byte bounds. Persisted
    task evidence intentionally retains only numeric scalar cells rather than
    arbitrary rows from the connected database.
    """
    definitions = context.metric_definitions
    if not definitions:
        return {
            "status": "skipped",
            "reason": "The document does not contain a labeled read-only SQL definition.",
            "insight": "No SQL was generated or executed because the supplied document has no explicit metric SQL.",
            "evidence_refs": [],
        }

    preferred_keys = [key for key in ("v1", "v2") if key in definitions]
    definition_key = preferred_keys[0] if preferred_keys else sorted(definitions)[0]
    sql = definitions[definition_key]
    result = await SQLExecutor().execute(connection_string, sql)
    sql_hash = hashlib.sha256(sql.encode("utf-8")).hexdigest()
    evidence_ref = {"kind": "document_metric_definition", "key": definition_key, "sql_sha256": sql_hash}
    if not result["success"]:
        return {
            "status": "failed",
            "reason": str(result["error"]),
            "insight": f"Document SQL definition `{definition_key}` did not execute successfully.",
            "evidence_refs": [evidence_ref],
        }

    numeric_values: dict[str, int | float | str | None] = {}
    omitted_non_numeric = False
    for column, value in (result["rows"][0].items() if result["rows"] else []):
        if isinstance(value, bool) or value is None:
            numeric_values[column] = value
        elif isinstance(value, Decimal):
            numeric_values[column] = str(value)
        elif isinstance(value, (int, float)) and (not isinstance(value, float) or math.isfinite(value)):
            numeric_values[column] = value
        else:
            omitted_non_numeric = True
    warnings = ["Non-numeric result values were not retained in the investigation evidence."] if omitted_non_numeric else []
    return {
        "status": "completed",
        "capability": task.capability_id,
        "definition_key": definition_key,
        "sql_sha256": sql_hash,
        "row_count": result["row_count"],
        "numeric_values": numeric_values,
        "execution_time_ms": result["execution_time_ms"],
        "warnings": warnings,
        "insight": (
            f"Executed the document-provided `{definition_key}` metric definition "
            f"in {result['execution_time_ms']} ms and returned {result['row_count']} row(s)."
        ),
        "evidence_refs": [evidence_ref],
    }


def _unavailable_capability(task: PlannedTask) -> dict[str, Any]:
    requirements = {
        "sql_regression": "immutable baseline and candidate dataset versions plus explicit baseline/candidate SQL",
        "historical_replay": "two immutable dataset versions and two retained metric definition versions",
        "metric_contracts": "an immutable dataset version and an explicit contract definition",
        "join_audit": "an immutable dataset version and an explicit read-only join query",
        "incident_investigation": "retained incident evidence or an immutable evaluation result",
    }
    requirement = requirements[task.capability_id]
    return {
        "status": "skipped",
        "reason": f"This investigation does not include {requirement}.",
        "insight": f"{task.capability_id.replace('_', ' ').title()} was not run because its evidence prerequisites are absent.",
        "evidence_refs": [],
    }


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

def _utcnow():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc)

