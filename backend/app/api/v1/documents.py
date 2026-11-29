"""PDF document upload and business-insight analysis endpoint.

Flow:
  1. Client POSTs a PDF file + connection_id (+ optional session_id) as multipart/form-data.
  2. Backend extracts text from every page using pypdf.
  3. LLMService distils the raw text into a crisp, answerable business question.
  4. That question is fed directly into AgentPipeline.run() — the same streaming
     pipeline that powers the chat interface.
  5. All SSE events (step, intent, query_result, insight_token, done, error) are
     forwarded verbatim.  An extra "pdf_context" event is emitted first so the
     frontend can display the extracted question before streaming begins.
"""
from __future__ import annotations

import asyncio
import io
import json
import re
from uuid import UUID, uuid4

import structlog
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import StreamingResponse

from app.agents.pipeline import AgentPipeline
from app.config import get_settings
from app.dependencies import get_current_user, get_db
from app.models.database import get_sessionmaker
from app.models.query_history import QueryHistory
from app.models.session import QuerySession
from app.schemas.auth import AuthenticatedUser
from app.services.connection_service import ConnectionService
from app.services.llm_service import LLMService
from app.services.user_service import ensure_user

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/documents", tags=["documents"])

# Maximum raw text to send to the LLM for question extraction.
# Avoids blowing out the context window on very long PDFs.
_MAX_EXTRACT_CHARS = 12_000

# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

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


def _extract_pdf_text(raw_bytes: bytes) -> str:
    """Extract plain text from a PDF byte payload using pypdf.

    Returns the concatenated text of all pages, stripped of excessive whitespace.
    Raises HTTPException(400) if the file is not a valid PDF or is encrypted.
    """
    try:
        from pypdf import PdfReader  # type: ignore[import]
        from pypdf.errors import PdfReadError  # type: ignore[import]
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail="PDF parsing is not available. pypdf is not installed.",
        ) from exc

    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
    except PdfReadError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Could not read PDF: {exc}",
        ) from exc

    if reader.is_encrypted:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Encrypted PDFs are not supported. Please remove the password and re-upload.",
        )

    pages: list[str] = []
    for page in reader.pages:
        try:
            text = page.extract_text() or ""
            pages.append(text)
        except Exception:
            # Skip pages that cannot be extracted (images-only, corrupted, etc.)
            continue

    combined = "\n\n".join(pages)
    # Collapse runs of whitespace and blank lines
    combined = re.sub(r"\n{3,}", "\n\n", combined)
    combined = re.sub(r"[ \t]+", " ", combined)
    return combined.strip()


_EXTRACTION_SYSTEM = """\
You are a business analyst assistant. Your job is to read a business document
and produce ONE clear, specific, answerable business question that can be
investigated by running SQL queries against a relational database.

Rules:
- Output ONLY the question — no preamble, no explanation, no bullet points.
- The question must be answerable with SQL (involves numbers, trends, comparisons, anomalies).
- Prefer questions that can be answered with the data described in the document.
- If the document describes multiple problems, pick the most analytically interesting one.
- The question should be 1–2 sentences maximum.
- Do NOT output a question that requires external data not in a database.
"""

_EXTRACTION_USER_TEMPLATE = """\
Business document (excerpt):
\"\"\"
{text}
\"\"\"

What is the single most important business question this document raises that can be answered with SQL?
"""

_SUMMARY_SYSTEM = """\
You are a business analyst. Summarise the key business context from the document in 2-3 sentences.
Focus on: what business problem exists, what data is involved, and what outcome is desired.
Be concise and factual.
"""


async def _extract_question_and_context(
    llm: LLMService, text: str
) -> tuple[str, str]:
    """
    Returns (business_question, brief_context_summary).
    Falls back gracefully when LLM is unavailable.
    """
    truncated = text[:_MAX_EXTRACT_CHARS]

    try:
        question = await llm.complete(
            system_prompt=_EXTRACTION_SYSTEM,
            user_prompt=_EXTRACTION_USER_TEMPLATE.format(text=truncated),
            temperature=0.2,
            max_tokens=200,
            use_cache=False,
        )
        question = question.strip().strip('"').strip("'")
        if not question or len(question) < 10:
            question = "What are the key trends and anomalies in the data?"

        context_summary = await llm.complete(
            system_prompt=_SUMMARY_SYSTEM,
            user_prompt=f"Document:\n{truncated[:4000]}",
            temperature=0.1,
            max_tokens=300,
            use_cache=False,
        )
        context_summary = context_summary.strip()
    except Exception as exc:
        logger.warning("pdf_llm_extraction_failed", error=str(exc))
        question = "What are the key business metrics and trends visible in this data?"
        context_summary = "Business document uploaded. Running general analysis."

    return question, context_summary


# ──────────────────────────────────────────────────────────────────────────────
# Semaphore (shared with the queries router via module-level singleton)
# ──────────────────────────────────────────────────────────────────────────────

_doc_semaphore: asyncio.Semaphore | None = None


def _get_doc_semaphore() -> asyncio.Semaphore:
    global _doc_semaphore
    if _doc_semaphore is None:
        _doc_semaphore = asyncio.Semaphore(get_settings().max_concurrent_agent_runs)
    return _doc_semaphore


# ──────────────────────────────────────────────────────────────────────────────
# Endpoint
# ──────────────────────────────────────────────────────────────────────────────

@router.post("/analyze", summary="Analyze a PDF and generate business insights")
async def analyze_pdf(
    file: UploadFile = File(..., description="PDF file to analyze"),
    connection_id: str = Form(..., description="ID of the database connection to query"),
    session_id: str | None = Form(default=None, description="Existing session ID (optional)"),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    """
    Upload a PDF business document. The backend will:
    1. Extract all text from the PDF.
    2. Use an LLM to identify the core business question.
    3. Run the full analytical pipeline against your connected database.
    4. Stream back SSE events (step, query_result, insight_token, done) —
       the same format as /queries/run, with an additional "pdf_context" event
       emitted first containing the extracted question and document summary.
    """
    settings = get_settings()

    # Validate file type
    filename = file.filename or "upload.pdf"
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files are supported.",
        )

    # Read bytes
    raw_bytes = await _read_upload_with_limit(file, settings.max_upload_bytes)
    if len(raw_bytes) < 100:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The uploaded file appears to be empty or too small.",
        )

    # Resolve user and database connection
    user = await ensure_user(db, current_user)
    conn_service = ConnectionService(db)
    connection_string = await conn_service.get_decrypted_connection_string(
        connection_id, user.id
    )
    if not connection_string:
        raise HTTPException(status_code=404, detail="Connection not found.")

    # Parse PDF (synchronous, offloaded to thread pool)
    try:
        pdf_text = await asyncio.to_thread(_extract_pdf_text, raw_bytes)
    except HTTPException:
        raise
    except Exception as exc:
        logger.error("pdf_parse_error", filename=filename, error=str(exc))
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Failed to parse PDF content.",
        ) from exc

    if not pdf_text or len(pdf_text) < 20:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="No readable text found in the PDF. The document may consist entirely of images.",
        )

    # Prepare session
    resolved_session_id = session_id or str(uuid4())
    try:
        connection_uuid = UUID(str(connection_id))
        session_uuid = UUID(str(resolved_session_id))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="connection_id and session_id must be UUIDs") from exc

    existing_session = await db.get(QuerySession, session_uuid)
    if existing_session is None:
        db.add(QuerySession(
            id=session_uuid,
            user_id=user.id,
            connection_id=connection_uuid,
            title=f"PDF: {filename[:80]}",
        ))
        await db.flush()

    llm = LLMService()
    pipeline = AgentPipeline()
    sessionmaker = get_sessionmaker()

    async def event_generator():
        # ── Step 1: extract question from PDF ──────────────────────────────
        yield f"data: {json.dumps({'type': 'step', 'data': {'step': 'pdf_parsing', 'message': f'Extracting text from {filename}…'}})}\n\n"

        try:
            question, context_summary = await _extract_question_and_context(llm, pdf_text)
        except Exception as exc:
            yield f"data: {json.dumps({'type': 'error', 'data': {'message': f'Failed to extract business question: {exc}'}})}\n\n"
            return

        yield f"data: {json.dumps({'type': 'step', 'data': {'step': 'pdf_parsing', 'message': 'Business question identified — starting analysis…'}})}\n\n"

        # ── Step 2: emit pdf_context event (frontend shows extracted question) ─
        yield f"data: {json.dumps({'type': 'pdf_context', 'data': {'filename': filename, 'question': question, 'context_summary': context_summary, 'page_count': len(pdf_text) // 2000 + 1}})}\n\n"

        # ── Step 3: run the full analytical pipeline ───────────────────────
        final_data = None
        error_message = None
        try:
            async with _get_doc_semaphore():
                async with asyncio.timeout(settings.agent_timeout_seconds):
                    async for event in pipeline.run(
                        user_question=question,
                        connection_string=connection_string,
                        session_id=resolved_session_id,
                        user_id=str(user.id),
                        connection_id=connection_id,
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

        # ── Step 4: persist to query history ──────────────────────────────
        async with sessionmaker() as history_db:
            history = QueryHistory(
                session_id=session_uuid,
                user_id=user.id,
                user_question=f"[PDF: {filename}] {question}",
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
