"""Private document-evidence worker kept at the legacy RAG worker service name.

It only performs deterministic parsing.  The authenticated main API retains
workspace authorization and database writes.
"""

from __future__ import annotations

import asyncio
import base64
import binascii

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import get_settings
from app.middleware.request_logger import RequestLoggerMiddleware
from app.middleware.request_size import RequestSizeLimitMiddleware
from app.services.document_intelligence import DocumentValidationError, analyze_document_content
from app.workers.common import require_worker_token
from app.workers.contract import WORKER_CONTRACT_VERSION

app = FastAPI(title="MetricTrace Document Evidence Worker", version="2.0.0", docs_url=None)
# Base64 expands the original bounded document payload by roughly one third;
# leave envelope headroom while still rejecting chunked oversized bodies before
# FastAPI/Pydantic decodes the base64 string.
app.add_middleware(
    RequestSizeLimitMiddleware,
    limit_resolver=lambda: get_settings().worker_max_request_bytes * 2,
)
app.add_middleware(RequestLoggerMiddleware)


class AnalyzeRequest(BaseModel):
    document_id: str = Field(min_length=1, max_length=64)
    filename: str = Field(min_length=1, max_length=512)
    content_base64: str = Field(min_length=1)
    user_question: str | None = Field(default=None, max_length=10_000)
    has_connection: bool = False
    has_datasets: bool = False


@app.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "capability": "document_evidence", "worker_contract": WORKER_CONTRACT_VERSION,
            "worker_kind": "document_evidence"}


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
    return {**result.model_dump(mode="json"), "worker_contract": WORKER_CONTRACT_VERSION}
