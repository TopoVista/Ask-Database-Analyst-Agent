"""Disposable local PostgreSQL integration harness; never use a live provider."""
from __future__ import annotations
import asyncio
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import hashlib
import io
import json
import os
from pathlib import Path
import zipfile
from uuid import uuid4,UUID
from unittest.mock import patch

def require_local():
    from urllib.parse import urlparse
    metadata=os.environ["DATABASE_URL"].replace("postgresql+asyncpg://","postgresql://")
    source=os.environ["METRICTRACE_LOCAL_SOURCE_DSN"]
    for raw,name in [(metadata,"metrictrace_app_metadata_test6"),(source,"metrictrace_app_source_test6")]:
        parsed=urlparse(raw)
        assert parsed.hostname=="127.0.0.1" and parsed.port and parsed.port>=49152 and parsed.path=="/"+name and parsed.password is None
    return source

async def main():
    source_dsn=require_local()
    import asyncpg
    import pyarrow.parquet as pq
    from sqlalchemy import select,func
    from app.config import get_settings
    from app.models.database import get_sessionmaker,dispose_engine
    from app.models.user import User
    from app.models.connection import DBConnection
    from app.models.metrictrace import Workspace, WorkspaceMember, MetricSource,DatasetVersion,DurableJob,ReplayJob,ReplayCell,SnapshotByteQuota,SnapshotByteObject
    from app.services.metrictrace_service import MetricTraceService
    from app.services.connection_service import ConnectionService
    from app.infrastructure.capture import CaptureTable,PostgresSnapshotCapture
    from app.infrastructure.storage import durable_small as ds
    from app.workers.metrictrace import MetricTraceWorker
    # Local synthetic-only diagnostics for private regression harness.
    import traceback
    original_stage=ds.staged_snapshot
    original_publish=ds.publish_objects
    def diagnostic_stage(*args,**kwargs):
        try:return original_stage(*args,**kwargs)
        except Exception:traceback.print_exc();raise
    async def diagnostic_publish(*args,**kwargs):
        try:return await original_publish(*args,**kwargs)
        except Exception:traceback.print_exc();raise
    ds.staged_snapshot=diagnostic_stage
    ds.publish_objects=diagnostic_publish
    assert get_settings().metrictrace_small_durable_capture_enabled
    src=await asyncpg.connect(source_dsn)
    await src.execute("CREATE TABLE orders(order_id integer PRIMARY KEY, channel text NOT NULL, amount numeric(18,2) NOT NULL, valid_at date NOT NULL DEFAULT DATE '2027-01-01')")
    await src.execute("INSERT INTO orders(order_id,channel,amount) VALUES (1,'direct',100.00),(2,'marketplace',30.00)")
    try:
        async with get_sessionmaker()() as db:
            user=User(clerk_id="durable-local-owner",email="durable-owner@example.invalid",name="Synthetic owner")
            workspace=Workspace(name="Synthetic local durable test")
            db.add_all([user,workspace]);await db.flush()
            db.add(WorkspaceMember(workspace_id=workspace.id,user_id=user.id,role="owner"))
            connection=DBConnection(user_id=user.id,name="Local synthetic source",db_type="postgresql",host="127.0.0.1",port=int(source_dsn.rsplit(":",1)[1].split("/",1)[0]),database_name="metrictrace_app_source_test6",username="agent",password_encrypted="synthetic-not-used",ssl_mode="disable")
            # The production external-host validation must not be weakened.
            # The harness patches only the service's DSN builder to the checked local test URL.
            connection.port=int(source_dsn.rsplit(":",1)[1].split("/",1)[0])
            db.add(connection);await db.flush()
            db.add_all([SnapshotByteQuota(scope="global",limit_bytes=8*1024*1024,used_bytes=0),
                        SnapshotByteQuota(scope=f"workspace:{workspace.id}",limit_bytes=8*1024*1024,used_bytes=0)])
            await db.commit();user_id,workspace_id,connection_id=user.id,workspace.id,connection.id
        async with get_sessionmaker()() as db:
            user=await db.get(User,user_id)
            service=MetricTraceService(db)
            source=await service.create_postgres_source(user,workspace_id,connection_id,"New durable test",[CaptureTable("public","orders",valid_from_column="valid_at")],durable_small_store=True)
            await db.commit();source_id=source.id
        def local_dsn(_self,record,*_args,**_kwargs):
            assert record.host=="127.0.0.1" and record.database_name=="metrictrace_app_source_test6"
            return source_dsn
        worker=MetricTraceWorker("durable-integration-worker")
        async def inventory():
            async with get_sessionmaker()() as db:
                return (dict((await db.execute(select(SnapshotByteQuota.scope,SnapshotByteQuota.used_bytes))).all()),
                    await db.scalar(select(func.count()).select_from(DatasetVersion).where(DatasetVersion.source_id==source_id)),
                    await db.scalar(select(func.count()).select_from(SnapshotByteObject)))
        async def enqueue(req):
            async with get_sessionmaker()() as db:
                user=await db.get(User,user_id)
                service=MetricTraceService(db)
                latest=await service.latest_durable_capture_for_owner(user,workspace_id,source_id)
                job=await service.enqueue_postgres_capture(user,workspace_id,source_id,req,latest["job_id"] if latest else "none")
                await db.commit()
                return job.id
        async def readjob(jobid):
            async with get_sessionmaker()() as db:
                user=await db.get(User,user_id)
                job=await MetricTraceService(db).capture_job_for_user(user,workspace_id,source_id,jobid)
                return job.status,job.result_reference,job.error
        async def capture(req):
            jobid=await enqueue(req)
            assert await enqueue(req)==jobid
            with patch.object(ConnectionService,"build_connection_string",local_dsn):
                assert await worker.run_once()
            status,result,error=await readjob(jobid)
            assert status=="SUCCEEDED",(status,error)
            assert result["storage_backend"]==ds.BACKEND
            before=await inventory()
            assert await enqueue(req)==jobid and await inventory()==before
            return UUID(result["dataset_version_id"])
        original=await capture(uuid4())
        await src.execute("UPDATE orders SET amount=CASE channel WHEN 'direct' THEN 80.00 ELSE 20.00 END")
        corrected=await capture(uuid4())
        assert original!=corrected
        totals,count,objects=await inventory()
        assert count==2 and objects==4 and totals["global"]==totals[f"workspace:{workspace_id}"]>0
        print("durable capture + stable request retry: 2 versions, 4 immutable objects, reserved raw bytes",totals["global"])
        async with get_sessionmaker()() as db:
            user=await db.get(User,user_id)
            service=MetricTraceService(db)
            pair=await service.create_metric_pair(user,workspace_id,source_id,name="Durable revenue",unit="INR",currency="INR",grain="order",window_start="2027-01-01T00:00:00Z",window_end="2027-02-01T00:00:00Z",timezone_name="UTC",original_sql="SELECT SUM(amount) FROM orders",revised_sql="SELECT SUM(amount) FROM orders WHERE channel='direct'")
            replay=await service.submit_replay(user,workspace_id,original,corrected,UUID(pair["old_definition_id"]),UUID(pair["new_definition_id"]))
            await db.commit();replay_id=replay.id
        for _ in range(4):assert await worker.run_once()
        async with get_sessionmaker()() as db:
            r=await db.get(ReplayJob,replay_id)
            cells=(await db.execute(select(ReplayCell).where(ReplayCell.replay_job_id==replay_id))).scalars().all()
            assert r.status=="completed",[(c.label,c.status,c.error) for c in cells]
            assert {c.label:Decimal(c.result_text) for c in cells}=={"old_data_old_definition":Decimal("130"),"old_data_new_definition":Decimal("100"),"new_data_old_definition":Decimal("100"),"new_data_new_definition":Decimal("80")}
            assert Decimal(r.attribution["total_change"])==-50
            user=await db.get(User,user_id);service=MetricTraceService(db)
            receipt=await service.create_decision_receipt(user,replay_id)
            assert receipt["verification"]["valid"]
            backup=await service.export_local_dataset_version(user,workspace_id,source_id,original)
            version=await db.get(DatasetVersion,original)
            prepared=await ds.load_objects(db,workspace_id,version)
            with zipfile.ZipFile(io.BytesIO(backup)) as z:
                for key,data in prepared.body_by_key.items():
                    assert z.read(key)==data
                manifest=json.loads(z.read(version.manifest_uri))
                key=manifest["tables"][0]["object"]["key"]
                assert sum(Decimal(x) for x in pq.read_table(io.BytesIO(z.read(key))).to_pydict()["amount"])==130
            # Independent heldout rehashed forged evidence must be refused before reservation.
            raw=prepared.body_by_key[prepared.manifest_key]
            obj_bodies={k:v for k,v in prepared.body_by_key.items() if k!=prepared.manifest_key}
            def rejects(mutated,objects):
                try:ds.prepare_snapshot(workspace_id,source_id,json.dumps(mutated,sort_keys=True,separators=(",",":")).encode(),objects)
                except ds.DurableSnapshotError:return
                raise AssertionError("Forged artifact admitted")
            forged=json.loads(raw);forged["row_count"]=999;forged["tables"][0]["row_count"]=999
            rejects(forged,obj_bodies)
            forged=json.loads(raw);bad=b"not parquet";forged["byte_size"]=len(bad);forged["tables"][0]["object"].update(bytes=len(bad),sha256=ds.sha(bad))
            rejects(forged,{key:bad})
            forged=json.loads(raw);forged["tables"][0]["columns"][0]["data_type"]="text";forged["tables"][0]["columns"][0]["udt_name"]="text"
            rejects(forged,obj_bodies)
            try:ds.prepare_snapshot(workspace_id,source_id,raw[:-1]+b',"row_count":1}',obj_bodies)
            except ds.DurableSnapshotError:pass
            else:raise AssertionError("Duplicate manifest key admitted")
            try:ds.prepare_snapshot(workspace_id,source_id,raw[:-1]+b',"extra":NaN}',obj_bodies)
            except ds.DurableSnapshotError:pass
            else:raise AssertionError("Nonfinite manifest admitted")
            for field,value in [("source_snapshot_at","bad"),("source_snapshot",{}),("captured_at","2027-01-01")]:
                forged=json.loads(raw);forged[field]=value;rejects(forged,obj_bodies)
            forged=json.loads(raw);del forged["captured_at"];rejects(forged,obj_bodies)
            forged=json.loads(raw);forged["tables"][0]["primary_key"]=["not_a_column"];rejects(forged,obj_bodies)
            forged=json.loads(raw);forged["tables"][0]["valid_time"]["valid_from_min"]="2026-01-01";rejects(forged,obj_bodies)
            forged=json.loads(raw);forged["tables"][0]["columns"][0]["data_type"]="text";rejects(forged,obj_bodies)
            forged=json.loads(raw);body=obj_bodies[key];footer=int.from_bytes(body[-8:-4],"little")
            bad=body[:4]+b"\xff"*(len(body)-footer-12)+body[-footer-8:]
            forged["tables"][0]["object"]["sha256"]=ds.sha(bad);rejects(forged,{key:bad})
            for field,value in [("source_snapshot_at",datetime(2000,1,1,tzinfo=timezone.utc)),
                                ("consistency_level","import"),("temporal_summary",{}),("capture_job_id",None)]:
                old=getattr(version,field);setattr(version,field,value)
                try:await ds.load_objects(db,workspace_id,version)
                except ds.DurableSnapshotError:pass
                else:raise AssertionError(f"Retained tampering admitted: {field}")
                setattr(version,field,old)
            job=await db.get(DurableJob,version.capture_job_id);old=job.result_reference
            job.result_reference={**old,"manifest_sha256":"0"*64}
            try:await ds.load_objects(db,workspace_id,version)
            except ds.DurableSnapshotError:pass
            else:raise AssertionError("Wrong job receipt admitted")
            job.result_reference=old
            await db.commit()
            expected={"workspace":str(workspace_id),"source":str(source_id),"version":str(original),"manifest_sha256":prepared.content_hash,"object_sha256":ds.sha(obj_bodies[key])}
            Path(os.environ["METRICTRACE_LOCAL_RESTART_EXPECTED"]).write_text(json.dumps(expected))
        print("four-cell actual durable replay A130 B100 C100 D80, exact receipt and export; forged row/hash/schema/JSON blocked")
        # Expire real lease *after* actual source capture, immediately before publication.
        prior=await inventory();jobid=await enqueue(uuid4());original_capture=PostgresSnapshotCapture.capture
        async def expire_after_capture(self,*args,**kwargs):
            result=await original_capture(self,*args,**kwargs)
            async with get_sessionmaker()() as db:
                job=await db.get(DurableJob,jobid);job.lease_expires_at=datetime.now(timezone.utc)-timedelta(seconds=1);await db.commit()
            return result
        with patch.object(ConnectionService,"build_connection_string",local_dsn),patch.object(PostgresSnapshotCapture,"capture",expire_after_capture):
            assert await worker.run_once()
        assert await inventory()==prior
        assert (await readjob(jobid))[0]=="RUNNING"
        with patch.object(ConnectionService,"build_connection_string",side_effect=AssertionError("must not recapture history")):
            assert await worker.run_once()
        assert (await readjob(jobid))[0]=="FAILED" and await inventory()==prior
        print("real expired fence after capture: no version/quota/blob; retry failed without source re-read")
        # Reserve global then force workspace capacity rejection, rolling back global reservation.
        async with get_sessionmaker()() as db:
            row=await db.get(SnapshotByteQuota,f"workspace:{workspace_id}");row.limit_bytes=row.used_bytes;await db.commit()
        prior=await inventory();jobid=await enqueue(uuid4())
        with patch.object(ConnectionService,"build_connection_string",local_dsn):
            assert await worker.run_once()
        assert (await readjob(jobid))[0]=="FAILED" and await inventory()==prior
        print("actual quota rejection after capture: no partial version/quota/blob")
        # Existing local fixture path remains legacy null and intact.
        async with get_sessionmaker()() as db:
            user=await db.get(User,user_id);service=MetricTraceService(db)
            demo=await service.demo(user);old=await db.get(DatasetVersion,UUID(demo["inputs"]["old_dataset_version"]))
            assert old.storage_backend is None and demo["status"]=="completed"
            archive=await service.export_local_dataset_version(user,workspace_id,old.source_id,old.id)
            assert zipfile.is_zipfile(io.BytesIO(archive));await db.commit()
        print("legacy local fixture still replays and exports")
    finally:
        await src.close()
        await dispose_engine()

if __name__=="__main__":asyncio.run(main())
