from uuid import UUID
from sqlalchemy import select, func
from app.models.database import get_sessionmaker
from app.models.metrictrace import MetricSource, Metric, MetricDefinition, DurableJob, WorkspaceMember


async def test_owner_can_register_immutable_pair_without_executing(client):
    demo = (await client.post("/api/v1/metrictrace/demo")).json()
    workspace = UUID(demo["workspace_id"])
    async with get_sessionmaker()() as db:
        source = (await db.execute(select(MetricSource).where(MetricSource.workspace_id == workspace))).scalars().first()
        source_id = str(source.id)
        jobs_before = await db.scalar(select(func.count()).select_from(DurableJob))
    payload = dict(workspace_id=str(workspace),source_id=source_id,name="January Revenue",unit="INR",currency="INR",grain="order",window_start="2027-01-01T00:00:00+05:30",window_end="2027-02-01T00:00:00+05:30",timezone_name="Asia/Kolkata",original_sql="SELECT SUM(amount_inr) FROM source_data WHERE status='paid'",revised_sql="SELECT SUM(amount_inr) FROM source_data WHERE status='paid' AND channel='direct'")
    url="/api/v1/metrictrace/metric-pairs"
    created=await client.post(url,json=payload)
    assert created.status_code==201,created.text
    result=created.json()
    assert result["status"]=="registered_not_executed"
    assert result["scope"]["window_start_utc"]=="2026-12-31T18:30:00+00:00"
    async with get_sessionmaker()() as db:
        assert await db.scalar(select(func.count()).select_from(DurableJob))==jobs_before
        defs=(await db.execute(select(MetricDefinition).where(MetricDefinition.metric_id==UUID(result["metric_id"])).order_by(MetricDefinition.version))).scalars().all()
        assert [(d.version,d.lifecycle_state) for d in defs]==[(1,"active"),(2,"candidate")]
        assert defs[0].normalized_sql_hash==result["scope"]["original_sql_sha256"]
        assert defs[1].normalized_sql_hash==result["scope"]["revised_sql_sha256"]
    duplicate=await client.post(url,json=payload)
    assert duplicate.status_code==409,duplicate.text
    options=(await client.get(f"/api/v1/metrictrace/replay-options?workspace_id={workspace}")).json()
    assert all(d["source_id"]==source_id for d in options["metric_definitions"] if d["id"] in {result["old_definition_id"],result["new_definition_id"]})
    for changes,expected in [
        ({"original_sql":"SELECT 1"},400),
        ({"original_sql":"SELECT SUM(amount_inr) FROM other"},400),
        ({"original_sql":"SELECT SUM(amount_inr)/3 FROM source_data"},400),
        ({"window_start":"2027-01-01"},400),
        ({"window_start":"0001-01-01T00:00:00+14:00"},400),
        ({"timezone_name":"Fake/Zone"},400),
        ({"source_id":"00000000-0000-0000-0000-000000000001"},404),
    ]:
        rejected=await client.post(url,json={**payload,"name":"Rejected",**changes})
        assert rejected.status_code==expected,rejected.text
    replay_payload=dict(workspace_id=str(workspace),old_version_id=demo["inputs"]["old_dataset_version"],new_version_id=demo["inputs"]["new_dataset_version"],old_definition_id=result["old_definition_id"],new_definition_id=result["new_definition_id"])
    for reversed_pair in [
        {"old_definition_id":result["new_definition_id"],"new_definition_id":result["old_definition_id"]},
        {"old_version_id":demo["inputs"]["new_dataset_version"],"new_version_id":demo["inputs"]["old_dataset_version"]},
    ]:
        invalid=await client.post("/api/v1/metrictrace/replays",json={**replay_payload,**reversed_pair})
        assert invalid.status_code==400,invalid.text
    from app.models.metrictrace import DatasetVersion
    from datetime import datetime,timezone
    async with get_sessionmaker()() as db:
        old=await db.get(DatasetVersion,UUID(replay_payload["old_version_id"]))
        new=await db.get(DatasetVersion,UUID(replay_payload["new_version_id"]))
        old_source_time,new_source_time=old.source_snapshot_at,new.source_snapshot_at
        old.source_snapshot_at=datetime(2027,2,2,tzinfo=timezone.utc)
        new.source_snapshot_at=datetime(2027,2,1,tzinfo=timezone.utc)
        await db.commit()
    contradictory=await client.post("/api/v1/metrictrace/replays",json=replay_payload)
    assert contradictory.status_code==400,contradictory.text
    async with get_sessionmaker()() as db:
        old=await db.get(DatasetVersion,UUID(replay_payload["old_version_id"]))
        new=await db.get(DatasetVersion,UUID(replay_payload["new_version_id"]))
        old.source_snapshot_at,new.source_snapshot_at=old_source_time,new_source_time
        await db.commit()
    queued=await client.post("/api/v1/metrictrace/replays",json=replay_payload)
    assert queued.status_code==202,queued.text
    from app.workers.metrictrace import MetricTraceWorker
    worker=MetricTraceWorker("test-metric-pair")
    for _ in range(4):
        assert await worker.run_once()
    replay_id=queued.json()["replay_id"]
    replay=(await client.get(f"/api/v1/metrictrace/replays/{replay_id}")).json()
    assert replay["status"]=="completed", replay
    assert replay["attribution"]["reconciles"]
    receipt=await client.post(f"/api/v1/metrictrace/replays/{replay_id}/decision-receipt")
    assert receipt.status_code==201,receipt.text
    assert "metric_scope" in receipt.text and result["scope"]["original_sql_sha256"] in receipt.text
    from metrictrace_sdk.reporting import verify_platform_decision_receipt,create_platform_decision_receipt
    from copy import deepcopy
    payload_receipt=receipt.json()["receipt"]
    assert verify_platform_decision_receipt(payload_receipt)["valid"],receipt.text
    for alteration in [
        {"original_sql_sha256":"f"*64},
        {"window_start_utc":"2028-01-01T00:00:00+00:00"},
        {"currency":"USD"},
        {"source_id":"00000000-0000-0000-0000-000000000001"},
    ]:
        forged=deepcopy(payload_receipt)
        forged.pop("integrity_sha256")
        forged["metric_scope"].update(alteration)
        check=verify_platform_decision_receipt(create_platform_decision_receipt(forged))
        assert check["integrity_valid"] and not check["valid"],check
    async with get_sessionmaker()() as db:
        other=MetricSource(workspace_id=workspace,name="synthetic postgres metadata",source_type="postgresql",capture_config={"tables":[{"schema":"metrictrace_demo","table":"replay_active"}]})
        db.add(other)
        await db.flush()
        postgres_id=str(other.id)
        await db.commit()
    postgres=await client.post(url,json={**payload,"name":"Postgres pair","source_id":postgres_id,"original_sql":"SELECT SUM(captured) FROM replay_active","revised_sql":"SELECT SUM(CASE WHEN channel='direct' THEN captured-refunded ELSE 0 END) FROM replay_active"})
    assert postgres.status_code==201,postgres.text
    wrong=await client.post("/api/v1/metrictrace/replays",json=dict(workspace_id=str(workspace),old_version_id=demo["inputs"]["old_dataset_version"],new_version_id=demo["inputs"]["new_dataset_version"],old_definition_id=postgres.json()["old_definition_id"],new_definition_id=postgres.json()["new_definition_id"]))
    assert wrong.status_code==400,wrong.text
    async with get_sessionmaker()() as db:
        member=(await db.execute(select(WorkspaceMember).where(WorkspaceMember.workspace_id==workspace))).scalars().first()
        member.role="editor"
        await db.commit()
    forbidden=await client.post(url,json={**payload,"name":"Editor pair"})
    assert forbidden.status_code==404,forbidden.text
