from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.database import get_sessionmaker
from app.models.metrictrace import CdcCheckpoint, MetricSource, Workspace, WorkspaceMember
from app.models.user import User
from app.services.metrictrace_service import MetricTraceService


@pytest.mark.asyncio
async def test_opt_in_cdc_ingestion_persists_checkpoint_and_rejects_regression(client):
    async with get_sessionmaker()() as db:
        user = User(clerk_id=f"cdc-{uuid4()}", email=f"cdc-{uuid4()}@example.test")
        workspace = Workspace(name="cdc")
        db.add_all([user, workspace])
        await db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
        source = MetricSource(workspace_id=workspace.id, name="events", source_type="postgresql", capture_config={"cdc_ingestion_enabled": True})
        db.add(source)
        await db.flush()
        service = MetricTraceService(db)
        accepted = await service.ingest_cdc_events(user, workspace.id, source.id, [{"event_id": "event-1", "operation": "INSERT", "commit_lsn": "0/A"}])
        assert accepted["checkpoint_lsn"] == "0/A"
        checkpoint = (await db.execute(select(CdcCheckpoint).where(CdcCheckpoint.source_id == source.id))).scalars().one()
        assert checkpoint.accepted_event_count == 1
        status = await service.cdc_checkpoint_for_user(user, workspace.id, source.id)
        assert status["ingestion_enabled"] is True
        assert status["checkpoint_lsn"] == "0/A"
        assert status["accepted_event_count"] == 1
        with pytest.raises(ValueError, match="cannot move backwards"):
            await service.ingest_cdc_events(user, workspace.id, source.id, [{"event_id": "event-2", "operation": "DELETE", "commit_lsn": "0/9"}])
