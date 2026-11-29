"""Structured document ingestion, preview, and investigation analysis endpoints."""
from __future__ import annotations

import asyncio
import json
from uuid import UUID, uuid4

import structlog
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse

from app.agents.pipeline import AgentPipeline
from app.config import get_settings
from app.dependencies import get_current_user, get_db
from app.models.database import get_sessionmaker
from app.models.query_history import QueryHistory
from app.models.session import QuerySession
from app.schemas.auth import AuthenticatedUser
from app.schemas.documents import DocumentDetailRead, DocumentSummaryRead
from app.services.connection_service import ConnectionService
from app.services.document_intelligence import (
    DocumentIntelligenceService,
    DocumentValidationError,
)
from app.services.metrictrace_service import MetricTraceService
from app.services.user_service import ensure_user

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

_doc_semaphore: asyncio.Semaphore | None = None


def _get_doc_semaphore() -> asyncio.Semaphore:
    global _doc_semaphore
    if _doc_semaphore is None:
        _doc_semaphore = asyncio.Semaphore(get_settings().max_concurrent_agent_runs)
    return _doc_semaphore


async def _read_upload_with_limit(file: UploadFile, max_bytes: int) -> bytes:
    """Read multipart body, rejecting payloads that exceed max_bytes."""
    chunks: list[bytes] = []
    received = 0
    while chunk := await file.read(64 * 1024):
        received += len(chunk)
        if received > max_bytes:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"Upload exceeds the {max_bytes // (1024 * 1024)} MB limit.",
            )
        chunks.append(chunk)
    return b"".join(chunks)


async def _resolve_workspace(db, user, workspace_id: UUID | None):
    mt = MetricTraceService(db)
    if workspace_id is None:
        return await mt.workspace_for_user(user)
    return await mt._owned_workspace(user, workspace_id)


@router.post("/ingest", response_model=DocumentDetailRead, status_code=status.HTTP_201_CREATED)
async def ingest_document(
    file: UploadFile = File(...),
    workspace_id: UUID | None = Form(default=None),
    question: str | None = Form(default=None),
    has_connection: bool = Form(default=False),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Ingest and index a PDF, CSV, Parquet, JSON, or text document with page-aware evidence."""
    settings = get_settings()
    raw_bytes = await _read_upload_with_limit(file, settings.max_upload_bytes)
    user = await ensure_user(db, current_user)
    try:
        workspace = await _resolve_workspace(db, user, workspace_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    service = DocumentIntelligenceService(db)
    try:
        _, detail = await service.ingest(
            user=user,
            workspace_id=workspace.id,
            filename=file.filename or "upload.pdf",
            mime_type=file.content_type or "application/octet-stream",
            raw_bytes=raw_bytes,
            user_question=question,
            has_connection=has_connection,
        )
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    await db.commit()
    return detail


@router.get("", response_model=list[DocumentSummaryRead])
async def list_documents(
    workspace_id: UUID | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """List structured documents owned by the authenticated user's workspace."""
    user = await ensure_user(db, current_user)
    try:
        workspace = await _resolve_workspace(db, user, workspace_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return await DocumentIntelligenceService(db).list_for_workspace(workspace.id)


@router.get("/{document_id}", response_model=DocumentDetailRead)
async def get_document_detail(
    document_id: UUID,
    workspace_id: UUID | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Return page-by-page extracted text, tables, BusinessContext, and evidence for one owned document."""
    user = await ensure_user(db, current_user)
    try:
        workspace = await _resolve_workspace(db, user, workspace_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    detail = await DocumentIntelligenceService(db).get_detail(workspace.id, document_id)
    if detail is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return detail


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: UUID,
    workspace_id: UUID | None = Query(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    user = await ensure_user(db, current_user)
    try:
        workspace = await _resolve_workspace(db, user, workspace_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    deleted = await DocumentIntelligenceService(db).delete_document(workspace.id, document_id)
    if not deleted:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    await db.commit()


def _format_document_only_report(detail: DocumentDetailRead, active_question: str) -> str:
    ctx = detail.business_context
    claims_lines = [
        f"- **[{c.claim_id}]** (p.{c.citation.page_number}, `{c.validation_status}`): {c.claim_text}"
        for c in ctx.reported_claims[:12]
    ]
    claims_block = "\n".join(claims_lines) if claims_lines else "- No quantitative claims detected."
    missing_block = "\n".join(f"- {m}" for m in ctx.missing_inputs) or "- None"
    warnings_block = "\n".join(f"- {w}" for w in detail.warnings)
    caps_block = ", ".join(detail.recommended_capabilities) or "document_intelligence"

    parts = [
        f"### Document-Only Investigation: {detail.filename}",
        f"**Document Type:** `{detail.document_kind}` · **Pages:** {detail.page_count} · **Extraction:** `{detail.extraction_status}`",
        f"**Business Objective / Question:** {active_question}",
        f"**Reported Claims (Unverified Document Evidence):**\n{claims_block}",
        f"**Recommended Capabilities:** {caps_block}",
        f"**Missing Inputs for External Verification:**\n{missing_block}",
    ]
    if warnings_block:
        parts.append(f"**Parsing & Security Warnings:**\n{warnings_block}")
    return "\n\n".join(parts)


@router.post("/analyze", summary="Ingest a document and stream structured investigation insights")
async def analyze_pdf(
    file: UploadFile = File(..., description="Document file to analyze"),
    connection_id: str | None = Form(default=None, description="Optional database connection UUID"),
    question: str | None = Form(default=None, description="Optional explicit business question"),
    mode: str = Form(default="auto", description="Interaction mode (auto, guided, expert)"),
    session_id: str | None = Form(default=None, description="Existing session ID (optional)"),
    workspace_id: UUID | None = Form(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Ingest document into page-aware evidence and stream investigation SSE events."""
    settings = get_settings()
    raw_bytes = await _read_upload_with_limit(file, settings.max_upload_bytes)
    user = await ensure_user(db, current_user)
    try:
        workspace = await _resolve_workspace(db, user, workspace_id)
    except LookupError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    normalized_conn_id = connection_id.strip() if connection_id and connection_id.strip() else None
    connection_string: str | None = None
    connection_uuid: UUID | None = None
    if normalized_conn_id:
        try:
            connection_uuid = UUID(str(normalized_conn_id))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="connection_id must be a UUID") from exc
        connection_string = await ConnectionService(db).get_decrypted_connection_string(
            normalized_conn_id, user.id
        )
        if not connection_string:
            raise HTTPException(status_code=404, detail="Connection not found.")

    try:
        _, detail = await DocumentIntelligenceService(db).ingest(
            user=user,
            workspace_id=workspace.id,
            filename=file.filename or "upload.pdf",
            mime_type=file.content_type or "application/octet-stream",
            raw_bytes=raw_bytes,
            user_question=question,
            has_connection=bool(connection_string),
        )
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    if detail.readiness_status in {"ocr_required", "rejected"}:
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=detail.warnings[0] if detail.warnings else "Document requires OCR or could not be parsed.",
        )

    resolved_session_id = session_id or str(uuid4())
    try:
        session_uuid = UUID(str(resolved_session_id))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="session_id must be a UUID") from exc

    if connection_uuid is not None:
        existing_session = await db.get(QuerySession, session_uuid)
        if existing_session is None:
            db.add(
                QuerySession(
                    id=session_uuid,
                    user_id=user.id,
                    connection_id=connection_uuid,
                    title=f"Doc: {detail.filename[:80]}",
                )
            )
    await db.commit()

    active_question = (
        question.strip()
        if question and question.strip()
        else (
            detail.business_context.primary_questions[0]
            if detail.business_context.primary_questions
            else f"Analyze {detail.filename}"
        )
    )
    pipeline = AgentPipeline()
    sessionmaker = get_sessionmaker()

    async def event_generator():
        yield f"data: {json.dumps({'type': 'document.parsed', 'data': {'document_id': detail.id, 'filename': detail.filename, 'page_count': detail.page_count, 'document_kind': detail.document_kind, 'extraction_status': detail.extraction_status, 'readiness_status': detail.readiness_status, 'warnings': detail.warnings}})}\n\n"
        yield f"data: {json.dumps({'type': 'context.ready', 'data': detail.business_context.model_dump()})}\n\n"
        yield f"data: {json.dumps({'type': 'pdf_context', 'data': {'document_id': detail.id, 'filename': detail.filename, 'question': active_question, 'context_summary': detail.business_context.business_objective, 'page_count': detail.page_count, 'operating_mode': 'connected_database' if connection_string else 'document_only', 'interaction_mode': mode, 'claim_count': len(detail.business_context.reported_claims)}})}\n\n"

        if not connection_string:
            yield f"data: {json.dumps({'type': 'step', 'data': {'step': 'document_analysis', 'message': 'Composing evidence-cited document-only investigation report…'}})}\n\n"
            doc_report = _format_document_only_report(detail, active_question)
            yield f"data: {json.dumps({'type': 'insight_token', 'data': {'token': doc_report}})}\n\n"
            yield f"data: {json.dumps({'type': 'done', 'data': {'execution_time_ms': 0, 'final_insight': doc_report, 'operating_mode': 'document_only', 'document_id': detail.id}})}\n\n"
            return

        final_data = None
        error_message = None
        try:
            async with _get_doc_semaphore():
                async with asyncio.timeout(settings.agent_timeout_seconds):
                    async for event in pipeline.run(
                        user_question=active_question,
                        connection_string=connection_string,
                        session_id=resolved_session_id,
                        user_id=str(user.id),
                        connection_id=normalized_conn_id,
                    ):
                        if event["type"] == "done":
                            final_data = event["data"]
                        yield f"data: {json.dumps(event, default=str)}\n\n"
        except TimeoutError:
            error_message = "Analysis timed out. The document may have generated a very complex query plan."
            yield f"data: {json.dumps({'type': 'error', 'data': {'message': error_message}})}\n\n"
        except Exception as exc:
            error_message = ConnectionService.describe_connection_error(str(exc))
            yield f"data: {json.dumps({'type': 'error', 'data': {'message': error_message}})}\n\n"

        async with sessionmaker() as history_db:
            history = QueryHistory(
                session_id=session_uuid,
                user_id=user.id,
                user_question=f"[Doc: {detail.filename}] {active_question}",
                intent_type=(
                    final_data.get("intent", {}).get("intent")
                    if isinstance(final_data, dict) and isinstance(final_data.get("intent"), dict)
                    else None
                ),
                task_plan=final_data.get("plan") if final_data else None,
                generated_queries=final_data.get("query_results") if final_data else None,
                analysis_result=final_data.get("analysis") if final_data else None,
                hypotheses=final_data.get("hypotheses") if final_data else None,
                final_insight=final_data.get("final_insight") if final_data else None,
                anomalies_detected=(
                    final_data.get("analysis", {}).get("statistical_anomalies", [])
                    if final_data else []
                ),
                execution_time_ms=final_data.get("execution_time_ms") if final_data else None,
                total_tokens_used=(
                    len(final_data.get("final_insight", "").split()) if final_data else 0
                ),
                error=error_message,
            )
            history_db.add(history)
            await history_db.commit()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
