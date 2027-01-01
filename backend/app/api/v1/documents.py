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
from app.schemas.auth import AuthenticatedUser
from app.schemas.documents import DocumentDetailRead, DocumentSummaryRead
from app.services.connection_service import ConnectionService
from app.services.document_intelligence import (
    DocumentIntelligenceService,
    DocumentValidationError,
)
from app.services.document_investigation import (
    check_schema_relevance,
    execute_document_and_companion_investigation,
)
from app.services.metrictrace_service import MetricTraceService
from app.services.monthly_document_review import MAX_CSV_BYTES, MonthlyReviewInputError, execute_monthly_review, parse_target_csv, validate_actual_selection
from app.services.drive_text_source import validate_selection
from app.services.monthly_drive_context import build_monthly_drive_context
from app.services.plugin_service import PluginService
from app.services import pdf_monthly_api
from app.services.user_service import ensure_user
from app.services.query_session_service import SessionAccessError, existing_session_for_source_boundary
from app.services.query_session_service import SessionAccessError, get_or_create_query_session
from app.tools.schema_inspector import SchemaInspector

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


def _sse(event_type: str, data: object) -> str:
    return f"data: {json.dumps({'type': event_type, 'data': data}, default=str)}\n\n"


def _parse_role_map(raw: str | None) -> dict[str, str]:
    if not raw or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items() if isinstance(v, str)}
    except json.JSONDecodeError:
        pass
    return {}


@router.post("/ingest", response_model=DocumentDetailRead, status_code=status.HTTP_201_CREATED)
async def ingest_document(
    file: UploadFile = File(...),
    workspace_id: UUID | None = Form(default=None),
    question: str | None = Form(default=None),
    has_connection: bool = Form(default=False),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Ingest and index a PDF, CSV, Parquet, JSON, SQL, or text document with page-aware evidence."""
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


@router.post("/analyze", summary="Ingest document(s) and stream structured investigation insights")
@router.post("/analyze/", include_in_schema=False)
async def analyze_pdf(
    file: UploadFile | None = File(default=None, description="Primary document or dataset file"),
    files: list[UploadFile] = File(default_factory=list, description="Additional companion documents, datasets, or SQL files"),
    connection_id: str | None = Form(default=None, description="Optional database connection UUID"),
    question: str | None = Form(default=None, description="Optional explicit business question"),
    mode: str = Form(default="auto", description="Interaction mode (auto, guided, expert)"),
    session_id: str | None = Form(default=None, description="Existing session ID (optional)"),
    workspace_id: UUID | None = Form(default=None),
    attachment_roles: str | None = Form(default=None, description="JSON mapping filename -> role"),
    old_sql: str | None = Form(default=None),
    new_sql: str | None = Form(default=None),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Ingest uploaded files into page-aware evidence and stream structured SSE investigation events."""
    settings = get_settings()
    uploads: list[UploadFile] = []
    if file is not None:
        uploads.append(file)
    for item in files:
        if item is not None:
            uploads.append(item)
    if not uploads:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="At least one document or dataset file is required.",
        )

    monthly_intent = bool(question and (connection_id or "").strip()
                          and any((u.filename or "").lower().endswith(".pdf") for u in uploads)
                          and pdf_monthly_api.is_monthly_review_question(question))
    if monthly_intent and (len(uploads) != 1 or old_sql or new_sql):
        raise HTTPException(422, "PDF monthly comparisons require one PDF, one selected database and no companion or SQL attachments. No data was read.")
    user = await ensure_user(db, current_user)
    try:
        existing = await existing_session_for_source_boundary(db, user.id, session_id)
    except SessionAccessError:
        raise HTTPException(status_code=404, detail="Session not found") from None
    if existing is not None and existing.project_id is not None:
        raise HTTPException(status_code=422, detail="Saved project conversations currently use only their pinned database. Start a standalone investigation for attachments.")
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

    role_map = _parse_role_map(attachment_roles)
    doc_svc = DocumentIntelligenceService(db)
    ingested: list[tuple[DocumentDetailRead, bytes, str | None]] = []
    has_tabular_files = False

    for upload in uploads:
        raw_bytes = await _read_upload_with_limit(upload, settings.max_upload_bytes)
        fname = upload.filename or "upload.pdf"
        if fname.lower().endswith((".csv", ".parquet")):
            has_tabular_files = True
        try:
            _, det = await doc_svc.ingest(
                user=user,
                workspace_id=workspace.id,
                filename=fname,
                mime_type=upload.content_type or "application/octet-stream",
                raw_bytes=raw_bytes,
                user_question=question,
                has_connection=bool(connection_string),
                has_datasets=has_tabular_files or len(uploads) > 1,
                local_only=monthly_intent,
            )
        except DocumentValidationError as exc:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

        if det.file_type == "pdf" and det.readiness_status in {"ocr_required", "rejected"}:
            await db.commit()
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=det.warnings[0] if det.warnings else "Document requires OCR or could not be parsed.",
            )
        ingested.append((det, raw_bytes, role_map.get(det.filename) or role_map.get(fname)))

    # Pick PDF as primary document when available, else first file
    primary_detail = next((det for det, _, _ in ingested if det.file_type == "pdf"), ingested[0][0])

    resolved_session_id = session_id or str(uuid4())
    try:
        session_uuid = UUID(str(resolved_session_id))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="session_id must be a UUID") from exc

    if connection_uuid is not None:
        try:
            await get_or_create_query_session(
                db,
                session_id=session_uuid,
                user_id=user.id,
                connection_id=connection_uuid,
                title=f"Doc: {primary_detail.filename[:80]}",
            )
        except SessionAccessError as exc:
            raise HTTPException(status_code=404, detail="Session not found") from exc
    await db.commit()

    active_question = (
        question.strip()
        if question and question.strip()
        else (
            primary_detail.business_context.primary_questions[0]
            if primary_detail.business_context.primary_questions
            else f"Analyze {primary_detail.filename}"
        )
    )
    monthly_proposal = None
    if monthly_intent:
        monthly_proposal = await pdf_monthly_api.preview(db, user, pdf_monthly_api.ScopeInput(
            workspace_id=workspace.id, session_id=session_uuid, connection_id=connection_uuid,
            document_id=UUID(primary_detail.id), content_hash=primary_detail.content_hash,
        ))
    sessionmaker = get_sessionmaker()

    async def event_generator():
        yield _sse("stage", {"stage": "PARSING", "message": f"Parsed {len(ingested)} attachment{'s' if len(ingested) != 1 else ''} ({primary_detail.page_count} page{'s' if primary_detail.page_count != 1 else ''})."})
        yield _sse("document.parsed", {
            "document_id": primary_detail.id,
            "filename": primary_detail.filename,
            "page_count": primary_detail.page_count,
            "document_kind": primary_detail.document_kind,
            "extraction_status": primary_detail.extraction_status,
            "readiness_status": primary_detail.readiness_status,
            "warnings": primary_detail.warnings,
        })
        yield _sse("attachments.parsed", [
            {
                "document_id": det.id,
                "filename": det.filename,
                "file_type": det.file_type,
                "byte_size": det.byte_size,
                "page_count": det.page_count,
                "role": explicit_r or det.document_kind,
                "extraction_status": det.extraction_status,
                "readiness_status": det.readiness_status,
                "warnings": det.warnings,
            }
            for det, _, explicit_r in ingested
        ])
        yield _sse("context.ready", primary_detail.business_context.model_dump())

        if monthly_proposal is not None:
            ready = monthly_proposal["state"] == "ready_for_mapping"
            message = ("PDF target evidence extracted. Confirm the actual table, date and measure before reading actuals."
                       if ready else "PDF target evidence needs clarification. No database actuals were read.")
            yield _sse("pdf_context", {
                "document_id": primary_detail.id, "filename": primary_detail.filename,
                "question": active_question, "operating_mode": "pdf_monthly_mapping",
                "page_count": primary_detail.page_count, "claim_count": 0,
            })
            yield _sse("pdf.monthly_mapping", monthly_proposal)
            yield _sse("insight_token", {"token": message})
            yield _sse("done", {"execution_time_ms": 0, "final_insight": message,
                               "operating_mode": "pdf_monthly_mapping", "document_id": primary_detail.id,
                               "artifacts": [], "capabilities": []})
            return

        db_relevance: dict | None = None
        if connection_string:
            yield _sse("step", {"step": "schema_inspection", "message": "Checking whether connected database schema matches document domain…"})
            try:
                schema = await SchemaInspector().get_schema(connection_string)
                db_relevance = check_schema_relevance(schema, primary_detail)
            except Exception as exc:
                db_relevance = {
                    "relevant": False,
                    "reason": f"Connected database unavailable or uninspectable ({ConnectionService.describe_connection_error(str(exc))}). Proceeding with attached files/document.",
                    "matched_tables": [],
                    "matched_columns": [],
                    "checked_table_count": 0,
                }

        has_datasets = any(det.file_type in {"csv", "parquet"} for det, _, _ in ingested)
        effective_mode = (
            "dataset_backed"
            if has_datasets
            else ("connected_database" if (connection_string and db_relevance and db_relevance.get("relevant")) else "document_only")
        )

        yield _sse("pdf_context", {
            "document_id": primary_detail.id,
            "filename": primary_detail.filename,
            "question": active_question,
            "context_summary": primary_detail.business_context.business_objective,
            "page_count": primary_detail.page_count,
            "operating_mode": effective_mode,
            "interaction_mode": mode,
            "claim_count": len(primary_detail.business_context.reported_claims),
        })

        # When datasets are supplied OR DB is absent/irrelevant, run deterministic document + dataset engine
        if has_datasets or not connection_string or not (db_relevance and db_relevance.get("relevant")):
            yield _sse("stage", {"stage": "PLANNING", "message": "Selecting feasible analytical capabilities from supplied evidence…"})
            if has_datasets:
                yield _sse("step", {"step": "task_planning", "message": "Executing deterministic replay, dataset diff, regression, and reconciliation checks…"})
            else:
                yield _sse("step", {"step": "document_analysis", "message": "Verifying document arithmetic & compiling evidence-cited report…"})

            result_bundle = await asyncio.to_thread(
                execute_document_and_companion_investigation,
                primary_detail=primary_detail,
                attachments=ingested,
                role_map=role_map,
                question=active_question,
                explicit_old_sql=old_sql,
                explicit_new_sql=new_sql,
                db_relevance=db_relevance,
                has_connection=bool(connection_string),
            )

            yield _sse("capability.plan", result_bundle["capabilities"])
            yield _sse("stage", {"stage": "VERIFYING", "message": "Validating calculation reconciliation & evidence citations…"})
            for art in result_bundle["artifacts"]:
                yield _sse("artifact", art)

            yield _sse("report.ready", result_bundle["report"])
            yield _sse("insight_token", {"token": result_bundle["narrative"]})
            yield _sse("done", {
                "execution_time_ms": result_bundle["execution_time_ms"],
                "final_insight": result_bundle["narrative"],
                "operating_mode": result_bundle["operating_mode"],
                "document_id": primary_detail.id,
                "report": result_bundle["report"],
                "artifacts": result_bundle["artifacts"],
                "capabilities": result_bundle["capabilities"],
            })
            return

        # Connected relevant DB without separate companion datasets: stream AgentPipeline
        pipeline = AgentPipeline()
        yield _sse("stage", {"stage": "EXECUTING", "message": "Running SQL investigation pipeline against matching connected database…"})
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
            yield _sse("error", {"message": error_message, "code": "TIMEOUT"})
        except Exception as exc:
            error_message = ConnectionService.describe_connection_error(str(exc))
            yield _sse("error", {"message": error_message, "code": "INTERNAL_ERROR"})

        async with sessionmaker() as history_db:
            history = QueryHistory(
                session_id=session_uuid,
                user_id=user.id,
                user_question=f"[Doc: {primary_detail.filename}] {active_question}",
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
        headers={"Cache-Control": "no-store, no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/monthly-review", summary="Review explicitly mapped database monthly actuals against an uploaded target CSV")
async def monthly_review_document(
    file: UploadFile = File(...),
    connection_id: UUID = Form(...),
    schema_name: str = Form(..., alias="schema"),
    table_name: str = Form(...),
    month_column: str = Form(...),
    actual_column: str = Form(default=""),
    csv_month_column: str = Form(...),
    csv_target_column: str = Form(...),
    start_month: str = Form(...),
    end_month: str = Form(...),
    metric_name: str = Form(...),
    unit: str = Form(...),
    confirm_comparable: bool = Form(default=False),
    aggregation: str = Form(default="monthly", max_length=10),
    calendar_timezone: str = Form(default="", max_length=32),
    confirm_transaction_rows: bool = Form(default=False),
    drive_file_id: str | None = Form(default=None, max_length=200),
    drive_expected_name: str | None = Form(default=None, max_length=255),
    drive_expected_version: str | None = Form(default=None, max_length=24),
    drive_content_read_confirmed: bool = Form(default=False),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """Explicit DB actuals and CSV targets, optionally one confirmed Drive context file."""
    if not confirm_comparable:
        raise HTTPException(status_code=422, detail="Confirm that both sources represent the same metric, scope, unit and calendar-month grain.")
    try:
        validate_actual_selection(schema=schema_name,table_name=table_name,month_column=month_column,actual_column=actual_column,
            aggregation=aggregation,calendar_timezone=calendar_timezone,confirm_transaction_rows=confirm_transaction_rows,
            start=start_month,end=end_month)
    except MonthlyReviewInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    filename = file.filename or "target.csv"
    if not filename.lower().endswith(".csv"):
        raise HTTPException(status_code=422, detail="Upload a target CSV file.")
    content = await file.read(MAX_CSV_BYTES + 1)
    if len(content) > MAX_CSV_BYTES:
        raise HTTPException(status_code=413, detail="Target CSV exceeds the 64 KiB review limit.")
    user = await ensure_user(db, current_user)
    try:
        service = ConnectionService(db)
        connection = await service.get_connection(str(connection_id), user.id)
        connection_string = service.build_connection_string(connection) if connection and connection.is_active and connection.db_type.lower() in {"postgres", "postgresql"} else None
    except Exception as exc:
        raise HTTPException(status_code=422, detail="The selected connection is not usable for this review.") from exc
    if not connection_string:
        raise HTTPException(status_code=404, detail="Connection not found.")
    # Never use a user-supplied SQLite path to access the service filesystem.
    if not connection_string.startswith("postgresql+asyncpg://"):
        raise HTTPException(status_code=422, detail="Choose an owned PostgreSQL connection for monthly review.")
    drive_context = None
    if any(value is not None for value in (drive_file_id, drive_expected_name, drive_expected_version)) or drive_content_read_confirmed:
        try:
            selection = validate_selection({"file_id":drive_file_id, "expected_name":drive_expected_name,
                "expected_version":drive_expected_version, "content_read_confirmed":drive_content_read_confirmed})
            # Reject invalid numeric-source request before reading Drive content.
            parse_target_csv(content, csv_month_column, csv_target_column, start_month, end_month)
        except (ValueError, PermissionError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from None
        try:
            response = await PluginService(db).execute_action(user.id, "gdrive", "read_text_file", selection.model_dump())
            if not response.success or response.plugin_id != "gdrive" or response.action != "read_text_file":
                raise ValueError("Selected Drive source could not be read.")
            drive_context = build_monthly_drive_context(response.data, selection, start_month, end_month)
        except PermissionError:
            raise HTTPException(status_code=409, detail="Drive read permission is not verified. Reconnect Drive or explicitly remove the optional source.") from None
        except ValueError as exc:
            # Adapter errors contain bounded public text, but never forward arbitrary provider errors.
            raise HTTPException(status_code=409, detail="Selected Drive source is unavailable, changed or invalid. Refresh the file selection or explicitly remove it.") from None
        except Exception:
            raise HTTPException(status_code=503, detail="Selected Drive source could not be read. Retry or explicitly remove it; no comparison was run.") from None
    try:
        result = await execute_monthly_review(
            connection_string, content, filename=filename, connection_id=str(connection_id),
            schema=schema_name, table_name=table_name, month_column=month_column, actual_column=actual_column,
            csv_month_column=csv_month_column, csv_target_column=csv_target_column, start=start_month, end=end_month,
            metric_name=metric_name, unit=unit, aggregation=aggregation, calendar_timezone=calendar_timezone,
            confirm_transaction_rows=confirm_transaction_rows,
        )
        if drive_context is not None:
            result["source_evidence"]["drive_context"] = drive_context
            result["limitations"] = [
                ("One explicitly selected monthly table, one supplied target CSV and one confirmed Drive text source were read." if aggregation=="monthly" else "One explicitly selected transaction table, one supplied monthly target CSV and one confirmed Drive text source were read."),
                *result["limitations"][1:-1],
                "Drive context contains only bounded, explicitly dated quotations; it does not alter numerical calculations or establish cause.",
                "No unrelated SQL or other Drive files were queried; no data or review was persisted by this endpoint.",
            ]
        return result
    except MonthlyReviewInputError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except asyncio.TimeoutError as exc:
        raise HTTPException(status_code=504, detail="Monthly database review timed out. Try a smaller indexed period.") from exc
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Monthly database review could not be completed; verify the selected schema and connection.") from exc


@router.post("/monthly-mapping/preview")
async def preview_pdf_monthly_mapping(request: pdf_monthly_api.ScopeInput,
    current_user: AuthenticatedUser = Depends(get_current_user), db=Depends(get_db)):
    return await pdf_monthly_api.preview(db, await ensure_user(db, current_user), request)


@router.post("/monthly-mapping/prepare")
async def prepare_pdf_monthly_mapping(request: pdf_monthly_api.ReceiptInput,
    current_user: AuthenticatedUser = Depends(get_current_user), db=Depends(get_db)):
    return await pdf_monthly_api.prepare(db, await ensure_user(db, current_user), request)


@router.post("/monthly-mapping/confirm")
async def confirm_pdf_monthly_mapping(request: pdf_monthly_api.ConfirmInput,
    current_user: AuthenticatedUser = Depends(get_current_user), db=Depends(get_db)):
    return await pdf_monthly_api.confirm(db, await ensure_user(db, current_user), request)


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

