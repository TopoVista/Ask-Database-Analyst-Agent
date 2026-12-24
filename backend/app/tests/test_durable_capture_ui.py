from uuid import UUID, uuid4

from sqlalchemy import update
from app.config import get_settings
from app.models.database import get_sessionmaker
from app.models.metrictrace import MetricSource, WorkspaceMember


async def test_source_storage_policy_and_own_capability_are_safe_and_additive(client, monkeypatch):
    monkeypatch.setenv("METRICTRACE_SMALL_DURABLE_CAPTURE_ENABLED", "false")
    get_settings.cache_clear()
    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    workspace_id = UUID(fixture["workspace_id"])
    url = f"/api/v1/metrictrace/sources?workspace_id={workspace_id}"
    response = await client.get(url)
    assert response.status_code == 200
    assert response.json()["small_durable_capture"] == {"operator_enabled": False, "workspace_owner": True}
    assert response.json()["sources"][0]["durable_small_store"] is False
    # A private synthetic metadata row only, no provider call.
    async with get_sessionmaker()() as db:
        source = MetricSource(workspace_id=workspace_id, name="fixture durable", source_type="postgresql",
            capture_config={"durable_small_store": True, "tables": [{"schema": "public", "table": "fixture"}], "password": "fixture-not-for-public-output"},
            capture_status="ready", capabilities={})
        db.add(source)
        await db.commit()
    result = (await client.get(url)).json()
    assert next(item for item in result["sources"] if item["name"] == "fixture durable")["durable_small_store"] is True
    assert "fixture-not-for-public-output" not in str(result)
    assert (await client.get(f"/api/v1/metrictrace/sources?workspace_id={uuid4()}")).status_code == 404
    monkeypatch.setenv("METRICTRACE_SMALL_DURABLE_CAPTURE_ENABLED", "true")
    get_settings.cache_clear()
    assert (await client.get(url)).json()["small_durable_capture"] == {"operator_enabled": True, "workspace_owner": True}
    async with get_sessionmaker()() as db:
        await db.execute(update(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace_id).values(role="editor"))
        await db.commit()
    assert (await client.get(url)).json()["small_durable_capture"] == {"operator_enabled": True, "workspace_owner": False}


async def test_latest_capture_recovery_is_owner_scoped_read_only_and_returns_ids_only(client, monkeypatch):
    from datetime import datetime, timezone, timedelta
    from sqlalchemy import select, func
    from app.models.metrictrace import DurableJob
    from app.models.user import User
    monkeypatch.setenv("METRICTRACE_SMALL_DURABLE_CAPTURE_ENABLED", "false")
    get_settings.cache_clear()
    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    workspace_id = UUID(fixture["workspace_id"])
    source_id, older_request, latest_request = uuid4(), uuid4(), uuid4()
    older_job, latest_job = uuid4(), uuid4()
    now = datetime.now(timezone.utc)
    async with get_sessionmaker()() as db:
        db.add(MetricSource(id=source_id,workspace_id=workspace_id,name="fixture",source_type="postgresql",capture_status="ready",
            capture_config={"durable_small_store":True,"tables":[]},capabilities={}))
        await db.flush()
        for request,job,when in [(older_request,older_job,now-timedelta(seconds=1)),(latest_request,latest_job,now)]:
            db.add(DurableJob(id=job,workspace_id=workspace_id,job_type="SNAPSHOT_CAPTURE",
                idempotency_key=f"snapshot-capture:{source_id}:{request}",status="FAILED",
                input_payload={"source_id":str(source_id),"durable_small_store":True},created_at=when,
                error={"message":"private synthetic password"},result_reference={"manifest_uri":"private synthetic path"}))
        await db.commit()
        before=await db.scalar(select(func.count()).select_from(DurableJob))
        user=(await db.execute(select(User).where(User.clerk_id=="dev-user"))).scalar_one()
        user.name="Fixture persisted name";user.email="persisted-fixture@example.invalid"
        await db.commit()
        before_users=await db.scalar(select(func.count()).select_from(User))
    url=f"/api/v1/metrictrace/sources/{source_id}/capture-recovery?workspace_id={workspace_id}"
    actual=await client.get(url)
    assert actual.status_code==200,actual.text
    assert actual.headers["Cache-Control"]=="no-store"
    assert actual.json()=={"latest":{"request_id":str(latest_request),"job_id":str(latest_job),"status":"FAILED"}}
    assert (await client.get(url.replace(str(workspace_id),str(uuid4())))).status_code==404
    assert (await client.get(url,headers={"Authorization":"Bearer synthetic-unprovisioned-reader"})).status_code==404
    async with get_sessionmaker()() as db:
        assert await db.scalar(select(func.count()).select_from(DurableJob))==before
        assert await db.scalar(select(func.count()).select_from(User))==before_users
        user=(await db.execute(select(User).where(User.clerk_id=="dev-user"))).scalar_one()
        assert user.name=="Fixture persisted name" and user.email=="persisted-fixture@example.invalid"
        await db.execute(update(WorkspaceMember).where(WorkspaceMember.workspace_id==workspace_id).values(role="editor"))
        await db.commit()
    assert (await client.get(url)).status_code==404


async def test_durable_capture_cas_denies_stale_owner_baseline_even_after_previous_terminal(client,monkeypatch):
    from datetime import datetime,timezone,timedelta
    from sqlalchemy import select,func
    from app.models.metrictrace import DurableJob
    from app.models.connection import DBConnection
    from app.models.user import User
    monkeypatch.setenv("METRICTRACE_SMALL_DURABLE_CAPTURE_ENABLED","true")
    get_settings.cache_clear()
    fixture=(await client.post("/api/v1/metrictrace/demo")).json()
    workspace_id=UUID(fixture["workspace_id"])
    source_id,request_a,request_b=uuid4(),uuid4(),uuid4()
    async with get_sessionmaker()() as db:
        user=(await db.execute(select(User).where(User.clerk_id=="dev-user"))).scalar_one()
        connection=DBConnection(user_id=user.id,name="fixture",db_type="postgresql",host="fixture.invalid",port=5432,database_name="synthetic",username="fixture",password_encrypted="not-used",is_active=True)
        db.add(connection);await db.flush()
        db.add(MetricSource(id=source_id,workspace_id=workspace_id,connection_id=connection.id,name="fixture",source_type="postgresql",
            capture_config={"durable_small_store":True,"tables":[]},capture_status="ready",capabilities={}))
        await db.commit()
    recovery=f"/api/v1/metrictrace/sources/{source_id}/capture-recovery?workspace_id={workspace_id}"
    capture=f"/api/v1/metrictrace/sources/{source_id}/captures?workspace_id={workspace_id}"
    async def count():
        async with get_sessionmaker()() as db:
            return await db.scalar(select(func.count()).select_from(DurableJob).where(DurableJob.idempotency_key.startswith(f"snapshot-capture:{source_id}:")))
    async def post(request,baseline=None):
        return await client.post(capture+f"&request_id={request}"+ (f"&expected_previous_job_id={baseline}" if baseline is not None else ""))
    # Two clients observed no accepted history. Neither may enqueue without
    # explicit baseline, and the losing stale client must not enqueue later.
    assert (await client.get(recovery)).json()=={"latest":None}
    assert (await client.get(recovery)).json()=={"latest":None}
    assert (await post(request_a)).status_code==409
    assert await count()==0
    first=await post(request_a,"none");assert first.status_code==202,first.text
    job_a=UUID(first.json()["job_id"])
    assert await count()==1
    assert (await post(request_b,str(job_a))).status_code==409
    async with get_sessionmaker()() as db:
        j=await db.get(DurableJob,job_a);j.status="SUCCEEDED"
        src=await db.get(MetricSource,source_id);src.capture_status="ready"
        await db.commit()
    late=await post(request_b,"none");assert late.status_code==409,late.text
    assert await count()==1
    replay=await post(request_a,"none");assert replay.status_code==202 and replay.json()["job_id"]==str(job_a)
    replay_without_baseline=await post(request_a);assert replay_without_baseline.status_code==202 and replay_without_baseline.json()["job_id"]==str(job_a)
    assert await count()==1
    assert (await client.get(recovery)).json()["latest"]["job_id"]==str(job_a)
    second=await post(request_b,str(job_a));assert second.status_code==202,second.text
    job_b=UUID(second.json()["job_id"]);assert job_b!=job_a and await count()==2
    # Transactional accepted-job pointer remains authoritative even if clocks
    # reorder creation times across independent serving processes.
    async with get_sessionmaker()() as db:
        j=await db.get(DurableJob,job_b);j.created_at=datetime.now(timezone.utc)-timedelta(days=1)
        await db.commit()
    assert (await client.get(recovery)).json()["latest"]["job_id"]==str(job_b)
    assert (await post(request_a,"none")).json()["job_id"]==str(job_a)
    assert await count()==2
