"""Private document-evidence worker kept at the legacy RAG worker service name.

It only performs deterministic parsing.  The authenticated main API retains
workspace authorization and database writes.
"""

from __future__ import annotations

import asyncio
import base64
import binascii

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.config import get_settings
from app.services.document_intelligence import DocumentValidationError, analyze_document_content
from app.workers.common import require_worker_token

app = FastAPI(title="MetricTrace Document Evidence Worker", version="2.0.0", docs_url=None)


@app.middleware("http")
async def reject_oversized_bodies(request: Request, call_next):
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            # Base64 expands the original bounded payload by roughly one third.
            if int(content_length) > get_settings().worker_max_request_bytes * 2:
                return JSONResponse(status_code=413, content={"detail": "Worker request exceeds its memory-safe limit."})
        except ValueError:
            return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length header."})
    return await call_next(request)


class AnalyzeRequest(BaseModel):
    document_id: str = Field(min_length=1, max_length=64)
    filename: str = Field(min_length=1, max_length=512)
    content_base64: str = Field(min_length=1)
    user_question: str | None = Field(default=None, max_length=10_000)
    has_connection: bool = False
    has_datasets: bool = False


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "capability": "document_evidence"}


@app.post("/v1/documents/analyze", dependencies=[Depends(require_worker_token)])
async def analyze(body: AnalyzeRequest) -> dict:
    try:
        raw_bytes = base64.b64decode(body.content_base64.encode("ascii"), validate=True)
    except (UnicodeEncodeError, binascii.Error) as exc:
        raise HTTPException(status_code=422, detail="Invalid document payload.") from exc
    if len(raw_bytes) > get_settings().worker_max_request_bytes:
        raise HTTPException(status_code=413, detail="Document exceeds the worker size limit.")
    try:
        result = await asyncio.to_thread(
            analyze_document_content,
            document_id=body.document_id,
            filename=body.filename,
            raw_bytes=raw_bytes,
            user_question=body.user_question,
            has_connection=body.has_connection,
            has_datasets=body.has_datasets,
        )
    except DocumentValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result.model_dump(mode="json")
