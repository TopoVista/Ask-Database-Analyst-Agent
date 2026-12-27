from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.memory.session_memory import SessionMemory
from app.models.connection import DBConnection
from app.models.database import get_sessionmaker
from app.models.query_history import QueryHistory
from app.models.session import ChatProject, QuerySession
from app.models.user import User
from app.services.query_session_service import SessionAccessError, get_or_create_query_session


async def fixture_rows():
    async with get_sessionmaker()() as db:
        owner=User(clerk_id="dev-user",email="dev@example.com")
        other=User(clerk_id="another",email="another@example.com")
        db.add_all([owner,other])
        await db.flush()
        def connection(user,name):
            return DBConnection(user_id=user.id,name=name,host="db.example.invalid",database_name="metrics",
                username="reader",password_encrypted="synthetic-only")
        one,two,foreign=connection(owner,"one"),connection(owner,"two"),connection(other,"foreign")
        db.add_all([one,two,foreign]);await db.flush()
        await db.commit()
        return owner.id,other.id,one.id,two.id,foreign.id


@pytest.mark.asyncio
async def test_project_creation_source_pinning_and_resume(client):
    owner,other,one,two,foreign=await fixture_rows()
    root="/api/v1/sessions"
    project_id,other_project,session_id=uuid4(),uuid4(),uuid4()
    payload={"id":str(project_id),"connection_id":str(one),"name":"Sales analysis"}
    assert (await client.post(root+"/projects",json={**payload,"connection_id":str(foreign)})).status_code==404
    assert (await client.post(root+"/projects",json=payload)).status_code==200
    assert (await client.post(root+"/projects",json=payload)).status_code==200
    assert (await client.post(root+"/projects",json={**payload,"connection_id":str(two)})).status_code==409
    assert (await client.post(root+"/projects",json={**payload,"id":str(other_project),"connection_id":str(two),"name":"Ops analysis"})).status_code==200
    session_url=f"{root}/projects/{project_id}/sessions"
    req={"id":str(session_id),"title":"Revenue drop"}
    assert (await client.post(session_url,json=req)).json()["project_id"]==str(project_id)
    assert (await client.post(session_url,json=req)).status_code==200
    assert (await client.post(f"{root}/projects/{other_project}/sessions",json=req)).status_code==404
    assert len((await client.get(root+"/projects")).json())==2
    assert len((await client.get(root,params={"project_id":str(project_id)})).json())==1

    async with get_sessionmaker()() as db:
        # Legacy query route can reuse the same stored session+source.
        assert (await get_or_create_query_session(db,session_id=session_id,user_id=owner,connection_id=one,title="Reuse")).project_id==project_id
        with pytest.raises(SessionAccessError):
            await get_or_create_query_session(db,session_id=session_id,user_id=owner,connection_id=two,title="Wrong")
        with pytest.raises(SessionAccessError):
            await get_or_create_query_session(db,session_id=session_id,user_id=other,connection_id=foreign,title="Wrong")
        created_at=datetime(2026,12,25,tzinfo=timezone.utc)
        ids=[uuid4() for _ in range(4)]
        db.add_all([QueryHistory(id=i,session_id=session_id,user_id=owner,user_question=f"Question {n}",final_insight="Synthetic answer",created_at=created_at) for n,i in enumerate(ids)])
        foreign_history=uuid4()
        db.add(QueryHistory(id=foreign_history,session_id=session_id,user_id=other,user_question="Foreign private history",final_insight="Foreign answer",created_at=created_at))
        await db.commit()
    legacy=(await client.get(f"{root}/{session_id}")).json()
    assert len(legacy["history"])==4 and "Foreign private history" not in str(legacy)
    assert (await client.get(root,params={"project_id":str(project_id)})).json()[0]["query_count"]==4
    page=(await client.get(f"{root}/{session_id}/resume",params={"limit":2})).json()
    assert page["has_more"] and page["can_continue"] and len(page["history"])==2
    next_page=(await client.get(f"{root}/{session_id}/resume",params={"limit":2,"before":page["next_before"]})).json()
    assert not next_page["has_more"] and len(next_page["history"])==2
    assert {r["id"] for r in page["history"]+next_page["history"]}==set(map(str,ids))
    assert (await client.get(f"{root}/{session_id}/resume",params={"before":str(foreign_history)})).status_code==404
    assert "Foreign private history" not in str(await SessionMemory(str(session_id)).get_history())
    async with get_sessionmaker()() as db:
        source=await db.get(DBConnection,one);source.is_active=False;await db.commit()
    assert not (await client.get(f"{root}/{session_id}/resume")).json()["can_continue"]
    assert (await client.post(session_url,json={"id":str(uuid4())})).status_code==404


@pytest.mark.asyncio
async def test_foreign_project_and_session_are_not_visible(client):
    owner,other,one,two,foreign=await fixture_rows()
    project_id,session_id=uuid4(),uuid4()
    async with get_sessionmaker()() as db:
        db.add(ChatProject(id=project_id,user_id=other,connection_id=foreign,name="Foreign collection"))
        await db.flush()
        db.add(QuerySession(id=session_id,user_id=other,connection_id=foreign,project_id=project_id,title="Foreign chat"))
        await db.commit()
    root="/api/v1/sessions"
    assert (await client.get(root+"/projects")).json()==[]
    assert (await client.get(root+"/projects/"+str(project_id))).status_code==404
    assert (await client.get(root,params={"project_id":str(project_id)})).status_code==404
    assert (await client.post(root+"/projects/"+str(project_id)+"/sessions",json={"id":str(uuid4())})).status_code==404
    assert (await client.get(root+"/"+str(session_id)+"/resume")).status_code==404

@pytest.mark.asyncio
async def test_project_does_not_run_unbound_external_sources(client, monkeypatch):
    from app.api.v1 import queries, documents
    from unittest.mock import AsyncMock
    owner,other,one,two,foreign=await fixture_rows()
    project_id,session_id=uuid4(),uuid4()
    root="/api/v1/sessions"
    assert (await client.post(root+"/projects",json={"id":str(project_id),"connection_id":str(one),"name":"Pinned"})).status_code==200
    assert (await client.post(f"{root}/projects/{project_id}/sessions",json={"id":str(session_id),"title":"Private"})).status_code==200
    plugin=AsyncMock(side_effect=AssertionError("Project connector access forbidden"))
    monkeypatch.setattr(queries.PluginService,"execute_action",plugin)
    ingest=AsyncMock(side_effect=AssertionError("Unbound document ingestion forbidden"))
    monkeypatch.setattr(documents.DocumentIntelligenceService,"ingest",ingest)
    for question, plugins in [("List my Google Drive files", []),("List my Google Drive files",["gdrive"]),("Summarize revenue",["gmail"])]:
        r=await client.post("/api/v1/queries/run",json={"question":question,"connection_id":str(one),"session_id":str(session_id),"enabled_plugins":plugins})
        assert r.status_code==422
        assert "pinned database" in r.text
    result=await client.post("/api/v1/documents/analyze",data={"connection_id":str(one),"session_id":str(session_id)},files={"file":("targets.csv",b"month,target\n2026-01,5\n","text/csv")})
    assert result.status_code==422
    assert "pinned database" in result.text
    assert plugin.await_count==ingest.await_count==0
