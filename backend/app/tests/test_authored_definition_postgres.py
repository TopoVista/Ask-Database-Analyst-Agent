"""Run only on a newly initialized throwaway PostgreSQL test cluster; never configure a real database."""
import asyncio
from dataclasses import replace
import os
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.models import Base
from app.models.authored_definition import AuthoredMetricDefinition
from app.models.metrictrace import DatasetVersion, DurableJob, Metric, MetricDefinition, MetricSource, Workspace, WorkspaceMember
from app.models.user import User
from app.services.authored_definition_service import AuthorCommand, AuthorConflict, AuthoredDefinitionService
from app.services.authored_definition_template import Scope, Template

DSN = os.environ.get("METRICTRACE_AUTHORING_TEST_PG_DSN")
pytestmark = pytest.mark.skipif(not DSN, reason="Dedicated throwaway PG test cluster not supplied")
SCHEMA = {"tables": [{"schema":"public","table":"orders","columns":[{"column_name":"amount","data_type":"numeric"},{"column_name":"status","data_type":"text"}]}]}


@pytest.fixture
async def context():
    assert DSN.startswith("postgresql+asyncpg://mt_author_test:") and "@127.0.0.1:" in DSN and DSN.endswith("/mt_author_test")
    engine = create_async_engine(DSN)
    async with engine.begin() as conn:
        # Only a named, dedicated throwaway database is permitted.
        await conn.run_sync(Base.metadata.create_all)
    Session = async_sessionmaker(engine, expire_on_commit=False)
    async with Session() as db:
        owner, outsider, viewer = [User(clerk_id=str(uuid.uuid4()), email=f"{uuid.uuid4()}@example.invalid") for _ in range(3)]
        ws, other_ws = Workspace(name="synthetic workspace"), Workspace(name="other workspace")
        db.add_all([owner, outsider, viewer, ws, other_ws]); await db.flush()
        db.add_all([WorkspaceMember(workspace_id=ws.id, user_id=owner.id, role="owner"), WorkspaceMember(workspace_id=ws.id,user_id=viewer.id,role="viewer"), WorkspaceMember(workspace_id=other_ws.id,user_id=outsider.id,role="owner")])
        s, foreign_source = MetricSource(workspace_id=ws.id, name="orders", source_type="postgresql"), MetricSource(workspace_id=other_ws.id,name="other",source_type="postgresql")
        db.add_all([s,foreign_source]); await db.flush()
        v, foreign = [DatasetVersion(source_id=src.id,manifest_uri=f"synthetic/{uuid.uuid4()}",content_hash=uuid.uuid4().hex*2,row_count=2,byte_size=100,schema_json=SCHEMA,status="ready") for src in (s,foreign_source)]
        db.add_all([v,foreign]); await db.flush()
        legacy = Metric(workspace_id=ws.id,name="legacy")
        db.add(legacy); await db.flush()
        legacy_definition = MetricDefinition(metric_id=legacy.id,version=1,sql="SELECT COUNT(*) FROM source_data",normalized_sql_hash="0"*64,unit="count")
        db.add(legacy_definition); await db.commit()
    command = AuthorCommand(ws.id,s.id,v.id,uuid.uuid4(),"revenue",0,Scope("public","orders","one row per order","2026-12-01","2026-12-31"),Template("sum","amount"),"INR","INR",True)
    yield Session, owner.id, viewer.id, outsider.id, command, foreign_source.id, foreign.id, legacy_definition.id
    await engine.dispose()


async def submit(Session, actor, command):
    async with Session() as db:
        try:
            definition = await AuthoredDefinitionService(db).author(actor,command)
            result = (definition.id, definition.version, definition.lifecycle_state, definition.sql)
            await db.commit()
            return result
        except Exception:
            await db.rollback()
            raise


async def test_scope_versions_idempotency_and_no_side_effects(context):
    Session, owner, viewer, outsider, cmd, foreign_source, foreign, legacy_id = context
    for actor in (outsider, viewer):
        with pytest.raises(LookupError):
            await submit(Session, actor, cmd)
    with pytest.raises(LookupError):
        await submit(Session, owner, replace(cmd,source_id=foreign_source,reference_version_id=foreign))
    with pytest.raises(AuthorConflict):
        await submit(Session, owner, replace(cmd,attest_existing_baseline=False))
    baseline = await submit(Session, owner,cmd)
    assert baseline[1:3] == (1,"active")
    assert await submit(Session,owner,cmd) == baseline
    with pytest.raises(AuthorConflict):
        await submit(Session,owner,replace(cmd,metric_name="different"))
    with pytest.raises(AuthorConflict):
        await submit(Session,owner,replace(cmd,metric_name="legacy",expected_version=1,attest_existing_baseline=False,request_id=uuid.uuid4()))
    candidate=replace(cmd,expected_version=1,attest_existing_baseline=False,request_id=uuid.uuid4(),template=Template("sum","amount","status","paid"))
    # Two independently committed DB sessions race on the same idempotency key.
    results=await asyncio.gather(submit(Session,owner,candidate),submit(Session,owner,candidate))
    assert results[0] == results[1] and results[0][1:3] == (2,"candidate")
    contenders=[replace(candidate,request_id=uuid.uuid4(),expected_version=2,template=Template("sum","amount","status",x)) for x in ("settled","confirmed")]
    results=await asyncio.gather(*(submit(Session,owner,c) for c in contenders),return_exceptions=True)
    assert sum(isinstance(r,AuthorConflict) for r in results) == 1
    assert sum(isinstance(r,tuple) and r[1:3]==(3,"candidate") for r in results) == 1
    with pytest.raises(AuthorConflict):
        await submit(Session,owner,replace(candidate,request_id=uuid.uuid4(),expected_version=3,unit="USD",currency="USD"))
    with pytest.raises(AuthorConflict):
        await submit(Session,owner,replace(candidate,request_id=uuid.uuid4(),expected_version=3,scope=replace(cmd.scope,grain="other grain")))
    async with Session() as db:
        metric=(await db.execute(select(Metric).where(Metric.workspace_id==cmd.workspace_id,Metric.name=="revenue"))).scalar_one()
        rows=list((await db.execute(select(MetricDefinition).where(MetricDefinition.metric_id==metric.id).order_by(MetricDefinition.version))).scalars())
        assert [row.version for row in rows]==[1,2,3]
        assert [row.lifecycle_state for row in rows]==["active","candidate","candidate"]
        assert rows[0].sql==baseline[3]
        provenance=list((await db.execute(select(AuthoredMetricDefinition).where(AuthoredMetricDefinition.workspace_id==cmd.workspace_id))).scalars())
        assert len(provenance)==3 and all(p.source_id==cmd.source_id and p.reference_version_id==cmd.reference_version_id for p in provenance)
        legacy=await db.get(MetricDefinition,legacy_id)
        assert legacy.sql=="SELECT COUNT(*) FROM source_data" and legacy.lifecycle_state=="active"
        assert (await db.execute(select(func.count()).select_from(DurableJob))).scalar_one()==0
        assert (await db.execute(select(func.count()).select_from(DatasetVersion).where(DatasetVersion.source_id==cmd.source_id))).scalar_one()==1


@pytest.mark.parametrize("bad_field", [
    "actor_user_id", "source_id", "reference_version_id", "reference_content_hash", "template_hash",
    "request_hash", "scope", "template", "definition_sql", "definition_hash", "metric_name",
    "reference_not_ready", "reference_hash_nonhex", "reference_hash_changed", "reference_hash_both_changed", "reference_schema_changed",
    "owner_revoked",
])
async def test_retry_revalidates_corrupt_or_stale_origin(context, bad_field):
    Session, owner, viewer, outsider, cmd, foreign_source, foreign, _ = context
    saved = await submit(Session, owner, cmd)
    assert await submit(Session, owner, cmd) == saved
    async with Session() as db:
        origin = await db.get(AuthoredMetricDefinition, saved[0])
        definition = await db.get(MetricDefinition, saved[0])
        metric = await db.get(Metric, definition.metric_id)
        version = await db.get(DatasetVersion, cmd.reference_version_id)
        corrupt = {
            "actor_user_id": viewer, "source_id": foreign_source, "reference_version_id": foreign,
            "reference_content_hash": "b"*64, "template_hash": "z"*64, "request_hash": "z"*64,
            "scope": {**origin.scope, "grain": "wrong grain"},
            "template": {**origin.template, "aggregate": "count"},
        }
        if bad_field in corrupt:
            setattr(origin, bad_field, corrupt[bad_field])
        elif bad_field == "definition_sql":
            definition.sql = "SELECT COUNT(*) FROM orders"
        elif bad_field == "definition_hash":
            definition.normalized_sql_hash = "a"*64
        elif bad_field == "metric_name":
            metric.name = "changed metric"
        elif bad_field == "reference_not_ready":
            version.status = "failed"
        elif bad_field == "reference_hash_nonhex":
            version.content_hash = "z"*64
            origin.reference_content_hash = "z"*64
        elif bad_field == "reference_hash_changed":
            version.content_hash = "2"*64
        elif bad_field == "reference_hash_both_changed":
            version.content_hash = "3"*64
            origin.reference_content_hash = "3"*64
        elif bad_field == "reference_schema_changed":
            version.schema_json = {"tables":[]}
        elif bad_field == "owner_revoked":
            member = (await db.execute(select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == cmd.workspace_id, WorkspaceMember.user_id == owner))).scalar_one()
            member.role = "viewer"
        await db.commit()
    with pytest.raises((AuthorConflict, LookupError, ValueError)):
        await submit(Session, owner, cmd)


async def test_corrupt_previous_template_blocks_append(context):
    Session, owner, _, _, cmd, _, _, _ = context
    saved = await submit(Session, owner, cmd)
    async with Session() as db:
        origin = await db.get(AuthoredMetricDefinition, saved[0])
        origin.template_hash = "f"*64
        await db.commit()
    with pytest.raises(AuthorConflict):
        await submit(Session, owner, replace(cmd, expected_version=1, attest_existing_baseline=False,
            request_id=uuid.uuid4(), template=Template("sum","amount","status","paid")))
