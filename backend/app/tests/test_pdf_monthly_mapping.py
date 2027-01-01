"""Synthetic tests for the bounded PDF mapping lane."""
from types import SimpleNamespace
from uuid import uuid4
import json

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.services import pdf_monthly_api as api
from app.services.pdf_monthly_evidence import SourcePage, extract_monthly_targets

HEADER = "Monthly targets: Revenue (USD)\n2028-01 | 100\n2028-02 | 200"


def extract(text):
    return extract_monthly_targets(uuid4(),"a"*64,[SourcePage(1,text,"pypdf_text")])


@pytest.mark.parametrize("text", [
    HEADER+"\nAmounts in millions",
    HEADER+"\nTargets continued\n2028-03 | 300",
    HEADER+"\n2028-01 | 199",
    "Monthly targets: Revenue (USD millions)\n2028-01 | 200",
    "Monthly targets: Orders (orders)\n2028-01 | 1.2",
    HEADER+"\nMonth | Target (EUR)",
])
def test_ambiguous_layout_never_maps(text):
    assert extract(text).state != "ready_for_mapping"


def test_exact_citations_and_non_target_rows():
    c = extract(HEADER+"\nActuals\n2028-03 | 987")
    assert c.state == "ready_for_mapping"
    assert len(c.targets)==2 and c.targets[1].citation.line_number==3
    assert len(c.digest())==64


@pytest.mark.asyncio
async def test_exact_receipt_and_missing_actual(monkeypatch):
    owner=SimpleNamespace(id=uuid4())
    scope=dict(workspace_id=uuid4(),session_id=uuid4(),connection_id=uuid4(),document_id=uuid4(),content_hash="a"*64)
    candidate=extract_monthly_targets(scope["document_id"],scope["content_hash"],[SourcePage(1,HEADER,"pypdf_text")])
    calls=[]
    async def sources(user,req):
        if user!=owner or req.connection_id!=scope["connection_id"]:
            raise HTTPException(404)
        return candidate,"postgresql+asyncpg://fixture.invalid","targets.pdf"
    async def schema(self,url):
        return {"tables": {"monthly_sales":{"columns":[{"name":"month","type":"date","default":"secret"}]}}}
    async def actual(url,**kwargs):
        calls.append(kwargs)
        return [{"month":"2028-01","actual":125}],{"read_mode":"read_only_transaction"}
    monkeypatch.setattr(api,"sources",sources)
    monkeypatch.setattr(api.SchemaInspector,"get_schema",schema)
    monkeypatch.setattr(api,"read_monthly_actuals",actual)
    monkeypatch.setattr(api,"_RECEIPTS",{})
    p=await api.preview(None,owner,api.ScopeInput(**scope))
    assert p["state"]=="ready_for_mapping"
    assert p["schema_candidates"][0]["columns"][0]=={"name":"month","type":"date"}
    mapping=dict(schema="public",table="monthly_sales",month_column="month",actual_column="revenue",aggregation="monthly",
        start_month="2028-01",end_month="2028-02",metric="Revenue",unit="USD",calendar="UTC",comparison_scope="all revenue")
    request=dict(**scope,run_id=p["run_id"],receipt=p["receipt"],mapping=mapping)
    q=await api.prepare(None,owner,api.ReceiptInput(**request))
    assert not calls
    confirm={**request,"receipt":q["receipt"],"confirm_comparable":True}
    with pytest.raises(HTTPException) as rejected:
        await api.confirm(None,owner,api.ConfirmInput(**{**confirm,"mapping":{**mapping,"table":"other"}}))
    assert rejected.value.status_code==409 and not calls
    with pytest.raises(HTTPException) as rejected:
        await api.confirm(None,SimpleNamespace(id=uuid4()),api.ConfirmInput(**confirm))
    assert rejected.value.status_code==404
    result=await api.confirm(None,owner,api.ConfirmInput(**confirm))
    rows=result["artifact"]["data"]["months"]
    assert rows[0]["actual_minus_target"]==25 and rows[1]["actual"] is None and len(calls)==1
    with pytest.raises(HTTPException) as rejected:
        await api.confirm(None,owner,api.ConfirmInput(**confirm))
    assert rejected.value.status_code==409 and len(calls)==1


@pytest.mark.asyncio
async def test_real_pdf_upload_no_worker_or_pipeline(client,monkeypatch):
    from app.models.database import get_sessionmaker
    from app.models.connection import DBConnection
    from app.models.user import User
    from app.tests.test_document_intelligence import _build_text_pdf
    from app.api.v1 import documents
    from app.services.worker_client import DocumentWorkerClient
    from app.config import get_settings

    await client.get("/api/v1/connections")
    async with get_sessionmaker()() as db:
        user=(await db.execute(select(User))).scalar_one()
        conn=DBConnection(id=uuid4(),user_id=user.id,name="fixture",db_type="postgresql",
            host="fixture.invalid",port=5432,database_name="fixture",username="fixture",
            password_encrypted="unused",ssl_mode="require",is_active=True)
        db.add(conn)
        await db.commit()
        conn_id=str(conn.id)
    dsn="postgresql+asyncpg://fixture.invalid/fixture"
    monkeypatch.setattr(api.ConnectionService,"build_connection_string",lambda *_:dsn)
    async def url(self,*args):
        return dsn
    monkeypatch.setattr(api.ConnectionService,"get_decrypted_connection_string",url)
    async def schema(self,url):
        return {"tables":{}}
    monkeypatch.setattr(api.SchemaInspector,"get_schema",schema)
    monkeypatch.setattr(api,"_RECEIPTS",{})
    async def forbidden(*args,**kwargs):
        pytest.fail("Preview must not run actuals or worker")
    monkeypatch.setenv("RAG_WORKER_URL","http://worker.invalid")
    get_settings.cache_clear()
    monkeypatch.setattr(DocumentWorkerClient,"analyze",forbidden)
    monkeypatch.setattr(api,"read_monthly_actuals",forbidden)
    monkeypatch.setattr(api,"read_transaction_actuals",forbidden)
    def no_pipeline():
        pytest.fail("Explicit PDF monthly lane must not instantiate the pipeline")
    monkeypatch.setattr(documents,"AgentPipeline",no_pipeline)
    pdf=_build_text_pdf([HEADER])
    data={"connection_id":conn_id,"question":"Compare monthly actuals against targets."}
    response=await client.post("/api/v1/documents/analyze",data=data,files={"file":("targets.pdf",pdf,"application/pdf")})
    assert response.status_code==200,response.text
    events=[json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
    p=next(e["data"] for e in events if e["type"]=="pdf.monthly_mapping")
    assert p["state"]=="ready_for_mapping",p
    assert p["targets"][0]["target"]=="100"
    assert "fixture.invalid" not in response.text
    denied=await client.post("/api/v1/documents/analyze",data=data,files=[
        ("file",("targets.pdf",pdf,"application/pdf")),("files",("other.pdf",pdf,"application/pdf"))])
    assert denied.status_code==422
    get_settings.cache_clear()
