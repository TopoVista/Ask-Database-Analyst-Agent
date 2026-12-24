"""Ambiguous result after reclaim must not escape the obsolete worker."""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from app.models.database import get_sessionmaker
from app.models.metrictrace import DurableJob, Workspace, WorkspaceMember
from app.models.plugin import PluginConnection
from app.models.user import User
from app.services.encryption_service import EncryptionService
from app.services.metrictrace_service import MetricTraceService
from app.workers.metrictrace import MetricTraceWorker


async def test_ambiguous_old_delivery_result_preserves_terminal_winner(client, monkeypatch):
    entered, release = asyncio.Event(), asyncio.Event()
    attempts = []
    async def ambiguous(_self, user, plugin, action, params, **kwargs):
        attempts.append(params.copy())
        entered.set()
        await release.wait()
        raise TimeoutError("synthetic ambiguous outcome")
    monkeypatch.setattr("app.services.metrictrace_service.PluginService.execute_action", ambiguous)
    async with get_sessionmaker()() as db:
        owner = User(clerk_id=str(uuid4()),email=f"{uuid4()}@example.invalid")
        workspace=Workspace(name="Private synthetic test")
        db.add_all([owner,workspace]); await db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id,user_id=owner.id,role="owner"))
        db.add(PluginConnection(user_id=owner.id,plugin_id="slack",credentials_encrypted=EncryptionService().encrypt('{"token":"synthetic"}'),account_label="Synthetic",scopes="chat:write"))
        await db.flush()
        service=MetricTraceService(db)
        await service.create_incident_notification_target(owner,workspace.id,"synthetic-channel")
        await service.create_incident(owner,workspace.id,"Synthetic title",{"private":"never-send"})
        await db.commit()
        workspace_id=workspace.id

    async def state():
        async with get_sessionmaker()() as db:
            row=(await db.execute(select(DurableJob).where(DurableJob.workspace_id == workspace_id))).scalars().one()
            return (row.status, deepcopy(row.result_reference), deepcopy(row.error), row.fencing_token,
                    row.lease_owner, row.lease_expires_at, row.finished_at, row.attempt_count)

    old=MetricTraceWorker("old-delivery-worker")
    new=MetricTraceWorker("new-delivery-worker")
    task=asyncio.create_task(old.run_once())
    try:
        await asyncio.wait_for(entered.wait(), 10)
        async with get_sessionmaker()() as db:
            row=(await db.execute(select(DurableJob).where(DurableJob.workspace_id==workspace_id))).scalars().one()
            assert row.result_reference["delivery_state"]=="DISPATCH_UNCONFIRMED"
            row.lease_expires_at=datetime.now(timezone.utc)-timedelta(seconds=2)
            await db.commit()
        assert await new.run_once()
        winner=await state()
        assert winner[0]=="FAILED" and winner[1]["delivery_state"]=="DISPATCH_UNCONFIRMED"
    finally:
        release.set()
        assert await asyncio.wait_for(task,10) is True
    assert await state()==winner
    assert len(attempts)==1 and "never-send" not in attempts[0]["text"]
    assert not await old.run_once()
    assert not await new.run_once()
    assert await state()==winner
    assert len(attempts)==1
