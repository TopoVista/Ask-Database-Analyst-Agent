"""Explicit, owner-bound PDF monthly comparison. No external provider or generated SQL."""
from __future__ import annotations

import asyncio
from dataclasses import asdict
import hashlib
import hmac
import json
import re
import secrets
from threading import Lock
import time
from typing import Literal
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from app.models.database import get_sessionmaker
from app.models.investigation import Document, DocumentPage
from app.models.session import QuerySession
from app.services.connection_service import ConnectionService
from app.services.metrictrace_service import MetricTraceService
from app.services.monthly_document_review import MonthlyReviewInputError, read_monthly_actuals, read_transaction_actuals, validate_actual_selection
from app.services.pdf_monthly_evidence import SourcePage, extract_monthly_targets
from app.specialists.monthly_business_review import monthly_business_review
from app.tools.schema_inspector import SchemaInspector

_LOCK = Lock()
_RECEIPTS = {}
_KEY = secrets.token_bytes(32)


class ScopeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace_id: UUID
    session_id: UUID
    connection_id: UUID
    document_id: UUID
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class MappingInput(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)
    schema_name: str = Field(alias="schema", max_length=63)
    table: str = Field(max_length=63)
    month_column: str = Field(max_length=63)
    actual_column: str = Field(max_length=63)
    aggregation: Literal["monthly", "sum", "count"]
    start_month: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    end_month: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    metric: str = Field(min_length=1, max_length=100)
    unit: str = Field(min_length=1, max_length=16)
    calendar: Literal["UTC"]
    comparison_scope: str = Field(min_length=1, max_length=128)


class ReceiptInput(ScopeInput):
    run_id: UUID
    receipt: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    mapping: MappingInput


class ConfirmInput(ReceiptInput):
    confirm_comparable: Literal[True]
    confirm_transaction_rows: bool = False


def is_monthly_review_question(question):
    q = question.lower()
    return bool(re.search(r"\b(?:monthly|month[- ]by[- ]month|time[ -]series|per month)\b", q)
                and re.search(r"\b(?:targets?|budget|goals?|plan(?:ned)?)\b", q)
                and re.search(r"\b(?:actuals?|against|compare|variance|versus|vs|gap|track)\b", q))


def binding(user, req, run_id, candidate, url, mapping):
    scope = {k: str(getattr(req,k)) for k in ScopeInput.model_fields}
    payload = json.dumps([str(user.id), scope, str(run_id), candidate.digest(), url,
                          mapping.model_dump(by_alias=True) if mapping else None], sort_keys=True)
    return hmac.new(_KEY, payload.encode(), hashlib.sha256).hexdigest()


def issue(user, digest):
    with _LOCK:
        now = time.monotonic()
        for key, entry in list(_RECEIPTS.items()):
            if entry[2] <= now:
                del _RECEIPTS[key]
        if len(_RECEIPTS) >= 128 or sum(e[0] == user.id for e in _RECEIPTS.values()) >= 8:
            raise HTTPException(429, "Review capacity reached. Retry after receipts expire.")
        token = secrets.token_urlsafe(32)
        _RECEIPTS[hashlib.sha256(token.encode()).hexdigest()] = (user.id, digest, now + 600)
        return token


def consume(user, token, digest):
    key = hashlib.sha256(token.encode()).hexdigest()
    with _LOCK:
        entry = _RECEIPTS.get(key)
        if not entry or entry[0] != user.id or not hmac.compare_digest(entry[1], digest) or entry[2] <= time.monotonic():
            raise HTTPException(409, "Review receipt expired, changed or used. Preview again.")
        del _RECEIPTS[key]


async def sources(user, req):
    """Use a fresh app session for every source authority/evidence check."""
    async with get_sessionmaker()() as db:
        try:
            await MetricTraceService(db)._owned_workspace(user, req.workspace_id)
        except LookupError:
            raise HTTPException(404, "Review source not found.") from None
        session = await db.get(QuerySession, req.session_id)
        doc = await db.get(Document, req.document_id)
        if (session is None or session.user_id != user.id or session.connection_id != req.connection_id
                or session.project_id is not None or doc is None or doc.user_id != user.id
                or doc.workspace_id != req.workspace_id or doc.content_hash != req.content_hash or doc.file_type != "pdf"):
            raise HTTPException(404, "Review source not found.")
        if (doc.readiness_status != "ready" or doc.extraction_status != "text_based"
                or any("truncat" in str(w).lower() for w in doc.warnings_json or [])):
            raise HTTPException(409, "Incomplete PDF extraction. Re-upload a complete selectable-text PDF.")
        rows = (await db.execute(select(DocumentPage).where(DocumentPage.document_id == doc.id)
                                 .order_by(DocumentPage.page_number))).scalars().all()
        if (len(rows) != doc.page_count or not rows or any(r.page_number != i or r.is_likely_scanned
                or any("truncat" in str(w).lower() or "extraction_error" in str(w).lower() for w in r.warnings_json or [])
                for i,r in enumerate(rows,1))):
            raise HTTPException(409, "Incomplete PDF page extraction. Re-upload.")
        service = ConnectionService(db)
        conn = await service.get_connection(str(req.connection_id), user.id)
        if not conn or not conn.is_active or conn.db_type.lower() not in {"postgres","postgresql"}:
            raise HTTPException(404, "Review source not found.")
        try:
            url = service.build_connection_string(conn)
        except Exception:
            raise HTTPException(422, "Selected connection is not usable.") from None
        if not url.startswith("postgresql+asyncpg://"):
            raise HTTPException(422, "Select an owned PostgreSQL connection.")
        candidate = extract_monthly_targets(doc.id, doc.content_hash,
            [SourcePage(r.page_number,r.extracted_text,r.extraction_method) for r in rows])
        return candidate, url, doc.filename


async def recheck(user, req, candidate, url):
    new, new_url, _ = await sources(user, req)
    if new != candidate or new_url != url:
        raise HTTPException(409, "Sources changed during review. Preview again.")


def row(r):
    return {"month":r.month,"target":format(r.value,"f"),"citation":asdict(r.citation)}


async def preview(db, user, req):
    candidate, url, filename = await sources(user, req)
    scope = {k:getattr(req,k) for k in ScopeInput.model_fields}
    result = {"state":candidate.state,"source_scope":scope,"filename":filename,"metric":candidate.metric,
        "unit":candidate.unit,"issues":list(candidate.issues),"targets":[],
        "context_citations":[asdict(c) for c in candidate.context_citations]}
    if candidate.state != "ready_for_mapping":
        return result
    try:
        schema = await SchemaInspector().get_schema(url)
        result["schema_candidates"] = [{"schema":"public","table":name,
            "columns":[{"name":c["name"],"type":c["type"]} for c in info["columns"]][:128]}
            for name,info in list(schema.get("tables",{}).items())[:128]]
        result["schema_state"] = "bounded_metadata"
    except Exception:
        result["schema_state"] = "metadata_unavailable"
        result["schema_candidates"] = []
    await recheck(user, req, candidate, url)
    run = uuid4()
    result.update(run_id=run,receipt=issue(user,binding(user,req,run,candidate,url,None)),
                  targets=[row(r) for r in candidate.mapping_rows()])
    return result


def validate(req, candidate):
    m = req.mapping
    try:
        if m.metric != candidate.metric or m.unit != candidate.unit:
            raise ValueError("Metric and unit must match the PDF.")
        if not m.comparison_scope.strip():
            raise ValueError("Confirm the intended comparison scope.")
        if any(not m.start_month <= r.month <= m.end_month for r in candidate.mapping_rows()):
            raise ValueError("Include every extracted target month.")
        if m.aggregation == "count" and m.unit not in {"count","orders","customers","users","transactions"}:
            raise ValueError("COUNT cannot represent currency or rates.")
        validate_actual_selection(schema=m.schema_name,table_name=m.table,month_column=m.month_column,actual_column=m.actual_column,
            aggregation=m.aggregation,calendar_timezone="" if m.aggregation=="monthly" else "UTC",
            confirm_transaction_rows=m.aggregation!="monthly",start=m.start_month,end=m.end_month)
    except ValueError as exc:
        raise HTTPException(422,str(exc)) from None
    return m


async def prepare(db,user,req):
    candidate,url,_ = await sources(user,req)
    m = validate(req,candidate)
    consume(user,req.receipt,binding(user,req,req.run_id,candidate,url,None))
    return {"state":"awaiting_confirmation","run_id":req.run_id,
        "receipt":issue(user,binding(user,req,req.run_id,candidate,url,m)),
        "mapping":m.model_dump(by_alias=True),"limitations":["No database actuals were read. Confirm scope and unit."]}


async def confirm(db,user,req):
    candidate,url,filename = await sources(user,req)
    m = validate(req,candidate)
    if req.confirm_transaction_rows != (m.aggregation != "monthly"):
        raise HTTPException(422,"Confirm one source row per intended transaction for SUM/COUNT only.")
    consume(user,req.receipt,binding(user,req,req.run_id,candidate,url,m))
    args = dict(schema=m.schema_name,table_name=m.table,month_column=m.month_column,actual_column=m.actual_column,start=m.start_month,end=m.end_month)
    targets = candidate.mapping_rows()
    try:
        if m.aggregation=="monthly":
            actual,evidence = await read_monthly_actuals(url,**args)
        else:
            actual,evidence = await read_transaction_actuals(url,aggregation=m.aggregation,**args)
        result = monthly_business_review(actual,[{"month":r.month,"target":format(r.value,"f")} for r in targets],
                                         start_month=m.start_month,end_month=m.end_month)
    except (MonthlyReviewInputError,ValueError):
        raise HTTPException(422,"Selected actuals are unsuitable for monthly review.") from None
    except asyncio.TimeoutError:
        raise HTTPException(504,"Database review timed out. Preview again.") from None
    except Exception:
        raise HTTPException(503,"Database review could not be completed. Preview again.") from None
    await recheck(user,req,candidate,url)
    result["evidence"]["row_reference"] = ("Actual references identify ordered month aggregates, not individual transactions. "
        if m.aggregation!="monthly" else "") + "Target references identify candidate rows and persisted normalized page/line citations."
    return {"status":"ready" if result["coverage"]["comparable_months"] else "insufficient_overlap",
        "artifact":{"kind":"monthly_business_review","title":"PDF targets vs database actuals","data":result},
        "source_evidence":{"metric_name":m.metric,"unit":m.unit,"user_asserted_comparison_scope":m.comparison_scope,
            "actual_scope":"All selected table rows in the date range; no filter or entity deduplication.",
            "actual":{"connection_id":str(req.connection_id),**evidence},
            "target":{"kind":"pdf","document_id":str(req.document_id),"content_hash":req.content_hash,"filename":filename,
                "rows":[row(r) for r in targets],"context_citations":[asdict(c) for c in candidate.context_citations],
                "row_reference":"Persisted normalized extracted page/line text; not visual PDF coordinates."}},
        "limitations":["Comparability is user asserted, not independently verified. Missing actuals are not zero.",
            "Only one selected database table. No joins, filters, FX conversion, causal claim, forecast or settlement analysis.",
            "Receipt is process-local, one-use and expires. No Drive or external provider calls."]}
