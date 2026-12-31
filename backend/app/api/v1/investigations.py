"""Investigation management and streaming execution endpoints.

POST /api/v1/investigations          — create from document_id + optional connection + question
GET  /api/v1/investigations          — list for workspace
GET  /api/v1/investigations/{id}     — full detail with task status
POST /api/v1/investigations/{id}/execute — stream DAG execution via SSE
GET  /api/v1/investigations/{id}/report  — rendered evidence-cited report
"""
from __future__ import annotations

import asyncio
import json
from uuid import UUID, uuid4

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select

from app.dependencies import get_current_user, get_db
from app.models.investigation import Investigation, InvestigationTask
from app.schemas.auth import AuthenticatedUser
from app.schemas.documents import BusinessContextSchema
from app.services.connection_service import ConnectionService
from app.services.document_intelligence import DocumentIntelligenceService
from app.services.investigation_planner import InvestigationPlanner, list_capabilities
from app.services.metrictrace_service import MetricTraceService
from app.services.user_service import ensure_user

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/investigations", tags=["investigations"])


# ------------------------------------------------------------------
# Request / response schemas
# ------------------------------------------------------------------

class CreateInvestigationRequest(BaseModel):
    question: str
    document_id: str | None = None
    connection_id: str | None = None
    operating_mode: str = "document_only"   # document_only | dataset_backed | connected_database
    interaction_mode: str = "auto"          # auto | guided | expert
    workspace_id: str | None = None


class TaskRead(BaseModel):
    id: str
    task_key: str
    capability_id: str
    title: str
    depends_on: list[str]
    status: str
    inputs: dict
    output: dict | None
    evidence_refs: list
    warnings: list[str]
    duration_ms: int
    started_at: str | None
    completed_at: str | None


class InvestigationSummaryRead(BaseModel):
    id: str
    workspace_id: str
    title: str
    question: str
    operating_mode: str
    interaction_mode: str
    status: str
    document_ids: list[str]
    task_count: int
    created_at: str
    updated_at: str
    completed_at: str | None


class InvestigationDetailRead(InvestigationSummaryRead):
    context: dict
    plan: dict
    hypotheses: list
    claims: list
    insights: list
    report: dict | None
    resource_usage: dict
    error_message: str | None
    tasks: list[TaskRead]


class CapabilityRead(BaseModel):
    capability_id: str
    title_template: str
    description: str
    requires_connection: bool
    requires_dataset: bool
    is_sql_task: bool
    weight: int


# ------------------------------------------------------------------
# Helpers
# ------------------------------------------------------------------

async def _resolve_workspace(db, user, workspace_id_str: str | None):
    mt = MetricTraceService(db)
    if workspace_id_str is None:
        return await mt.workspace_for_user(user)
    try:
        ws_uuid = UUID(workspace_id_str)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="workspace_id must be a UUID.") from exc
    return await mt._owned_workspace(user, ws_uuid)


def _task_to_read(row: InvestigationTask) -> TaskRead:
    return TaskRead(
        id=str(row.id),
        task_key=row.task_key,
        capability_id=row.capability_id,
        title=row.title,
        depends_on=list(row.depends_on_json or []),
        status=row.status,
        inputs=dict(row.inputs_json or {}),
        output=dict(row.output_json) if row.output_json else None,
        evidence_refs=list(row.evidence_refs_json or []),
        warnings=list(row.warnings_json or []),
        duration_ms=row.duration_ms,
        started_at=row.started_at.isoformat() if row.started_at else None,
        completed_at=row.completed_at.isoformat() if row.completed_at else None,
    )


def _inv_to_summary(inv: Investigation, task_count: int = 0) -> InvestigationSummaryRead:
    return InvestigationSummaryRead(
        id=str(inv.id),
        workspace_id=str(inv.workspace_id),
        title=inv.title,
        question=inv.question,
        operating_mode=inv.operating_mode,
        interaction_mode=inv.interaction_mode,
        status=inv.status,
        document_ids=list(inv.document_ids_json or []),
        task_count=task_count,
        created_at=inv.created_at.isoformat(),
        updated_at=inv.updated_at.isoformat(),
        completed_at=inv.completed_at.isoformat() if inv.completed_at else None,
    )


# ------------------------------------------------------------------
# Endpoints
# ------------------------------------------------------------------

@router.get("/capabilities", response_model=list[CapabilityRead])
async def get_capabilities():
    """Return all registered investigative capabilities in priority order."""
    return [
        CapabilityRead(
            capability_id=s.capability_id,
            title_template=s.title_template,
            description=s.description,
            requires_connection=s.requires_connection,
            requires_dataset=s.requires_dataset,
            is_sql_task=s.is_sql_task,
            weight=s.weight,
        )
        for s in list_capabilities()
    ]


@router.post("", response_model=InvestigationDetailRead, status_code=status.HTTP_201_CREATED)
async def create_investigation(
    body: CreateInvestigationRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Create a planned investigation. Use POST /{id}/execute to run the DAG."""
    user = await ensure_user(db, current_user)
    try:
        workspace = await _resolve_workspace(db, user, body.workspace_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    # Resolve optional document context
    business_context = BusinessContextSchema()
    document_ids: list[str] = []
    if body.document_id:
        try:
            doc_uuid = UUID(body.document_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="document_id must be a UUID.") from exc
        doc_svc = DocumentIntelligenceService(db)
        detail = await doc_svc.get_detail(workspace.id, doc_uuid)
        if detail is None:
            raise HTTPException(status_code=404, detail="Document not found.")
        business_context = detail.business_context
        document_ids = [body.document_id]

    # Validate connection if provided
    connection_id: UUID | None = None
    has_connection = False
    if body.connection_id:
        try:
            connection_id = UUID(body.connection_id)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="connection_id must be a UUID.") from exc
        conn_str = await ConnectionService(db).get_decrypted_connection_string(connection_id, user.id)
        has_connection = bool(conn_str)
        if not has_connection:
            raise HTTPException(status_code=404, detail="Connection not found.")

    planner = InvestigationPlanner()
    planned_tasks = planner.plan(
        business_context,
        has_connection=has_connection,
        operating_mode=body.operating_mode,
    )

    title = (
        body.question[:120]
        if len(body.question) <= 120
        else f"{body.question[:117]}…"
    )
    inv_id = uuid4()
    inv = Investigation(
        id=inv_id,
        workspace_id=workspace.id,
        user_id=user.id,
        title=title,
        question=body.question,
        operating_mode=body.operating_mode,
        interaction_mode=body.interaction_mode,
        connection_id=connection_id,
        document_ids_json=document_ids,
        context_json=business_context.model_dump(),
        plan_json={"tasks": [{"task_key": t.task_key, "capability_id": t.capability_id, "title": t.title, "depends_on": t.depends_on} for t in planned_tasks]},
    )
    db.add(inv)
    await db.commit()

    return InvestigationDetailRead(
        id=str(inv.id),
        workspace_id=str(inv.workspace_id),
        title=inv.title,
        question=inv.question,
        operating_mode=inv.operating_mode,
        interaction_mode=inv.interaction_mode,
        status=inv.status,
        document_ids=document_ids,
        task_count=len(planned_tasks),
        created_at=inv.created_at.isoformat(),
        updated_at=inv.updated_at.isoformat(),
        completed_at=None,
        context=business_context.model_dump(),
        plan=inv.plan_json,
        hypotheses=[],
        claims=[c.model_dump() for c in business_context.reported_claims[:10]],
        insights=[],
        report=None,
        resource_usage={},
        error_message=None,
        tasks=[],
    )


@router.get("", response_model=list[InvestigationSummaryRead])
async def list_investigations(
    workspace_id: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """List investigations for the authenticated user's workspace."""
    user = await ensure_user(db, current_user)
    try:
        workspace = await _resolve_workspace(db, user, workspace_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    rows = list(
        (
            await db.execute(
                select(Investigation)
                .where(Investigation.workspace_id == workspace.id)
                .order_by(Investigation.created_at.desc())
                .limit(limit)
            )
        ).scalars()
    )

    summaries = []
    for inv in rows:
        task_result = await db.execute(
            select(InvestigationTask).where(InvestigationTask.investigation_id == inv.id)
        )
        task_count = len(list(task_result.scalars()))
        summaries.append(_inv_to_summary(inv, task_count))
    return summaries


@router.get("/{investigation_id}", response_model=InvestigationDetailRead)
async def get_investigation(
    investigation_id: UUID,
    workspace_id: str | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Return full investigation detail including all task states and evidence."""
    user = await ensure_user(db, current_user)
    try:
        workspace = await _resolve_workspace(db, user, workspace_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    inv = (
        await db.execute(
            select(Investigation).where(
                Investigation.id == investigation_id,
                Investigation.workspace_id == workspace.id,
            )
        )
    ).scalars().first()
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found.")

    task_rows = list(
        (
            await db.execute(
                select(InvestigationTask)
                .where(InvestigationTask.investigation_id == inv.id)
                .order_by(InvestigationTask.started_at.asc())
            )
        ).scalars()
    )

    return InvestigationDetailRead(
        id=str(inv.id),
        workspace_id=str(inv.workspace_id),
        title=inv.title,
        question=inv.question,
        operating_mode=inv.operating_mode,
        interaction_mode=inv.interaction_mode,
        status=inv.status,
        document_ids=list(inv.document_ids_json or []),
        task_count=len(task_rows),
        created_at=inv.created_at.isoformat(),
        updated_at=inv.updated_at.isoformat(),
        completed_at=inv.completed_at.isoformat() if inv.completed_at else None,
        context=dict(inv.context_json or {}),
        plan=dict(inv.plan_json or {}),
        hypotheses=list(inv.hypotheses_json or []),
        claims=list(inv.claims_json or []),
        insights=list(inv.insights_json or []),
        report=dict(inv.report_json) if inv.report_json else None,
        resource_usage=dict(inv.resource_usage_json or {}),
        error_message=inv.error_message,
        tasks=[_task_to_read(r) for r in task_rows],
    )


@router.post("/{investigation_id}/execute", summary="Stream DAG execution as SSE")
async def execute_investigation(
    investigation_id: UUID,
    workspace_id: str | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Execute the investigation DAG and stream progress events (Server-Sent Events)."""
    user = await ensure_user(db, current_user)
    try:
        workspace = await _resolve_workspace(db, user, workspace_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    inv = (
        await db.execute(
            select(Investigation).where(
                Investigation.id == investigation_id,
                Investigation.workspace_id == workspace.id,
            )
        )
    ).scalars().first()
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    if inv.operating_mode == "metric_replay":
        raise HTTPException(status_code=409, detail="Reopen the stored metric investigation; use the replay entry to start a new one.")
    if inv.status in {"running"}:
        raise HTTPException(status_code=409, detail="Investigation is already running.")

    # Resolve connection if set
    connection_string: str | None = None
    if inv.connection_id:
        connection_string = await ConnectionService(db).get_decrypted_connection_string(
            str(inv.connection_id), user.id
        )

    # Reconstruct context from stored JSON
    context = BusinessContextSchema.model_validate(inv.context_json or {})

    # Rebuild plan from plan_json (already stored) or re-plan
    planner = InvestigationPlanner()
    has_connection = bool(connection_string)
    planned_tasks = planner.plan(
        context,
        has_connection=has_connection,
        operating_mode=inv.operating_mode,
    )

    async def event_generator():
        yield f"data: {json.dumps({'type': 'investigation.started', 'data': {'investigation_id': str(investigation_id), 'task_count': len(planned_tasks)}})}\n\n"
        events: asyncio.Queue[dict] = asyncio.Queue()

        async def emit(event: dict) -> None:
            await events.put(event)

        async def run_execution() -> None:
            try:
                from app.models.database import get_sessionmaker

                sessionmaker = get_sessionmaker()
                async with sessionmaker() as exec_db:
                    report = await InvestigationPlanner().execute_dag(
                        investigation_id,
                        planned_tasks,
                        exec_db,
                        context=context,
                        connection_string=connection_string,
                        event_sink=emit,
                    )
                await events.put({"type": "investigation.done", "data": report})
            except Exception:
                logger.exception("investigation_execute_error", investigation_id=str(investigation_id))
                await events.put(
                    {
                        "type": "error",
                        "data": {"message": "Investigation execution failed. Retry the investigation or contact support with the request ID."},
                    }
                )

        execution = asyncio.create_task(run_execution(), name=f"investigation-{investigation_id}")
        try:
            while True:
                event = await events.get()
                yield f"data: {json.dumps(event, default=str)}\n\n"
                if event["type"] in {"investigation.done", "error"}:
                    break
            await execution
        finally:
            if not execution.done():
                execution.cancel()
                await asyncio.gather(execution, return_exceptions=True)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/{investigation_id}/report")
async def get_investigation_report(
    investigation_id: UUID,
    workspace_id: str | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Return the final rendered evidence-cited report for a completed investigation."""
    user = await ensure_user(db, current_user)
    try:
        workspace = await _resolve_workspace(db, user, workspace_id)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    inv = (
        await db.execute(
            select(Investigation).where(
                Investigation.id == investigation_id,
                Investigation.workspace_id == workspace.id,
            )
        )
    ).scalars().first()
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found.")
    if inv.report_json is None:
        raise HTTPException(status_code=404, detail="Report not yet available. Execute the investigation first.")
    return inv.report_json

