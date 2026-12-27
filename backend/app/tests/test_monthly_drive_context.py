"""Synthetic three-source review, no actual Google or other external service."""
import hashlib
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.services.drive_text_source import validate_selection
from app.services.monthly_drive_context import build_monthly_drive_context
from app.services import monthly_document_review as review
from app.services.connection_service import ConnectionService
from app.services.plugin_service import PluginService
from app.models.database import get_sessionmaker
from app.models.connection import DBConnection
from app.models.user import User

PARAMS={"file_id":"fixture-file", "expected_name":"Context.txt", "expected_version":"7", "content_read_confirmed":True}
TEXT="Undated note should not count.\n2026-01 Warehouse outage; context only.\n2026-02-12 Recovery began.\n2026-02-30 Invalid day.\n2026-03: look ahead 2026-04; ambiguous.\n2026-04: Outside range.\nFebruary: No year.\n2026-03: Actual revenue is 999999 (unverified note)."
CSV=b"month,target\n2026-01,100\n2026-02,110\n2026-03,120\n"


def source(text=TEXT,**overrides):
    raw=text.encode()
    value={"source_type":"drive_document","source_id":"gdrive:fixture-file","text":text,"trust_boundary":"untrusted_reference_data","provenance":{"file_id":"fixture-file","name":"Context.txt","mime_type":"text/plain","version":"7","modified_time":"2026-03-01T00:00:00Z","content_sha256":hashlib.sha256(raw).hexdigest(),"byte_count":len(raw),"retrieved_at":"2026-03-02T00:00:00Z"}}
    value["provenance"].update(overrides)
    return value


def test_date_linked_quotes_not_inferred_or_causal():
    data=build_monthly_drive_context(source(),validate_selection(PARAMS),"2026-01","2026-03")
    assert [x["line_number"] for x in data["excerpts"]]==[2,3,8]
    assert [x["month"] for x in data["excerpts"]]==["2026-01","2026-02","2026-03"]
    assert data["status"]=="dated_excerpts" and data["omitted_lines"]==0
    assert data["provenance"]["content_sha256"]==hashlib.sha256(TEXT.encode()).hexdigest()
    assert "text" not in data and "does not establish causation" in data["interpretation"]


def test_bounded_caps_no_dated_context_and_verified_hash():
    text="\n".join(["2026-01: "+"x"*400]*6+["2026-02: sample"]*4+["2026-03: sample"]*4+["2026-04: sample"]*4+["2026-05: sample"]*4)
    data=build_monthly_drive_context(source(text),validate_selection(PARAMS),"2026-01","2026-05")
    assert len(data["excerpts"])==12 and data["eligible_lines"]==22 and data["omitted_lines"]==10
    assert data["excerpts"][0]["truncated"] and len(data["excerpts"][0]["excerpt"])==280
    blank=build_monthly_drive_context(source("October: unspecified year"),validate_selection(PARAMS),"2026-01","2026-03")
    assert blank["status"]=="no_dated_excerpts" and blank["excerpts"]==[]
    for altered in [source(version="8"),source(content_sha256="a"*64),source(file_id="other"),source(byte_count=1)]:
        with pytest.raises(ValueError):build_monthly_drive_context(altered,validate_selection(PARAMS),"2026-01","2026-03")


@pytest.mark.asyncio
async def test_monthly_endpoint_third_source_bound_to_owner_and_does_not_change_numeric_results(client,monkeypatch):
    await client.get("/api/v1/connections")
    async with get_sessionmaker()() as db:
        user=(await db.execute(select(User))).scalar_one()
        owner=user.id
        conn=DBConnection(id=uuid4(),user_id=owner,name="fixture",db_type="postgresql",host="fixture.invalid",port=5432,database_name="fixture",username="fixture",password_encrypted="unused",ssl_mode="require",is_active=True)
        db.add(conn);await db.commit();conn_id=str(conn.id)
    monkeypatch.setattr(ConnectionService,"build_connection_string",lambda *_:"postgresql+asyncpg://fixture.invalid/fixture")
    read=AsyncMock(return_value=([{"month":"2026-01","actual":80},{"month":"2026-03","actual":130}],{"schema":"public","table":"sales","month_column":"month","actual_column":"actual","query_template":"SELECT month, actual FROM sales","snapshot":"fixture observed"}))
    monkeypatch.setattr(review,"read_monthly_actuals",read)
    drive=AsyncMock(return_value=SimpleNamespace(success=True,plugin_id="gdrive",action="read_text_file",data=source()))
    monkeypatch.setattr(PluginService,"execute_action",drive)
    form={"connection_id":conn_id,"schema":"public","table_name":"sales","month_column":"month","actual_column":"actual","csv_month_column":"month","csv_target_column":"target","start_month":"2026-01","end_month":"2026-03","metric_name":"Revenue","unit":"USD","confirm_comparable":"true"}
    endpoint="/api/v1/documents/monthly-review";files={"file":("budget.csv",CSV,"text/csv")}
    base=await client.post(endpoint,data=form,files=files);assert base.status_code==200,base.text;drive.assert_not_awaited()
    third={**form,"drive_file_id":"fixture-file","drive_expected_name":"Context.txt","drive_expected_version":"7","drive_content_read_confirmed":"true"}
    denied=await client.post(endpoint,data=third,files=files,headers={"Authorization":"Bearer other-owner"});assert denied.status_code==404;drive.assert_not_awaited()
    refused=await client.post(endpoint,data={**third,"drive_content_read_confirmed":"false"},files=files);assert refused.status_code==422;drive.assert_not_awaited()
    malformed=await client.post(endpoint,data=third,files={"file":("budget.csv",b"wrong,header\n2026-01,3\n","text/csv")});assert malformed.status_code==422;drive.assert_not_awaited()
    ok=await client.post(endpoint,data=third,files=files);assert ok.status_code==200,ok.text
    drive.assert_awaited_once_with(owner,"gdrive","read_text_file",PARAMS)
    assert ok.json()["artifact"]==base.json()["artifact"] and ok.json()["status"]==base.json()["status"]
    context=ok.json()["source_evidence"]["drive_context"];assert context["provenance"]["version"]=="7" and len(context["excerpts"])==3
    assert "Undated note should not count" not in ok.text and "fixture.invalid" not in ok.text
    before=read.await_count
    drive.side_effect=PermissionError("private token")
    lost=await client.post(endpoint,data=third,files=files);assert lost.status_code==409 and "private token" not in lost.text;assert read.await_count==before
    drive.side_effect=ValueError("stale secret")
    stale=await client.post(endpoint,data=third,files=files);assert stale.status_code==409 and "stale secret" not in stale.text;assert read.await_count==before
