from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import pytest

from app.models.database import get_sessionmaker
from app.models.metrictrace import DatasetVersion
from app.services.metrictrace_service import MetricTraceService
from app.workers.metrictrace import MetricTraceWorker
from app.workers.scheduler import MetricTraceScheduler


@pytest.mark.asyncio
async def test_daily_inbox_retains_real_breach_after_duplicate_and_hides_disabled_schedule(client):
    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    workspace = fixture["workspace_id"]
    definition = fixture["inputs"]["old_definition"]
    version_id = fixture["inputs"]["new_dataset_version"]
    source = (await client.get(f"/api/v1/metrictrace/sources?workspace_id={workspace}")).json()["sources"][0]
    url = f"/api/v1/metrictrace/daily-metric-inbox?workspace_id={workspace}"
    assert (await client.get(url)).json()["entries"] == []
    assert (await client.get(f"/api/v1/metrictrace/daily-metric-inbox?workspace_id={uuid4()}")).status_code == 404
    assert (await client.get(url+"&limit=0")).status_code == 422
    assert (await client.get(url,headers={"Authorization":"Bearer separate-synthetic-actor"})).status_code == 404

    now = datetime.now(timezone.utc)
    async with get_sessionmaker()() as db:
        version = await db.get(DatasetVersion, UUID(version_id))
        version.captured_at = now
        version.source_snapshot_at = now
        await db.commit()
    created = await client.post("/api/v1/metrictrace/observation-schedules", json={
        "workspace_id": workspace, "definition_id": definition, "source_id": source["id"],
        "interval_seconds": 300, "alert_policy": {
            "operator": "below", "threshold": "2300000",
            "max_age_seconds": 3600, "destination": "self_email_draft"}})
    assert created.status_code == 201, created.text
    schedule_id = created.json()["id"]
    pending = (await client.get(url)).json()["entries"][0]
    assert pending["latest_attempt"] is None
    assert pending["latest_ready_version_id"] == version_id
    assert pending["policy"]["operator"] == "below"
    assert "requested_by_user_id" not in pending["policy"]
    assert await MetricTraceScheduler().run_once() == 1
    assert await MetricTraceWorker("daily-inbox-worker").run_once()
    observed = (await client.get(url)).json()["entries"][0]
    assert observed["schedule_id"] == schedule_id
    breach = observed["latest_substantive"]
    assert breach["watch_status"] == "threshold_breached"
    assert breach["result"] == "2220000"
    assert breach["dataset_version_id"] == version_id
    assert "draft" not in breach
    assert (await client.get(url,headers={"Authorization":"Bearer separate-synthetic-actor"})).status_code == 404
    async with get_sessionmaker()() as db:
        assert await MetricTraceService(db).enqueue_scheduled_metric_observations(now + timedelta(seconds=301)) == 1
        await db.commit()
    assert await MetricTraceWorker("daily-inbox-worker").run_once()
    repeated = (await client.get(url)).json()["entries"][0]
    assert repeated["latest_attempt"]["watch_status"] == "duplicate_snapshot"
    assert repeated["latest_substantive"] == breach
    assert (await client.delete(f"/api/v1/metrictrace/observation-schedules/{schedule_id}?workspace_id={workspace}")).status_code == 200
    assert (await client.get(url)).json()["entries"] == []



@pytest.mark.asyncio
async def test_replay_metadata_and_incompatible_unit_hold(client):
    from app.models.metrictrace import MetricDefinition

    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    workspace = fixture["workspace_id"]
    data = fixture["inputs"]
    initial = await client.get(f"/api/v1/metrictrace/replays/{fixture['replay_id']}")
    assert initial.status_code == 200, initial.text
    denied = await client.get(f"/api/v1/metrictrace/replays/{fixture['replay_id']}",headers={"Authorization":"Bearer separate-synthetic-actor"})
    assert denied.status_code == 404, denied.text
    cells = initial.json()["cells"]
    assert len(cells) == 4
    assert all(len(row["content_hash"]) == 64 and len(row["sql_hash"]) == 64 for row in cells)
    assert {row["dataset_version_id"] for row in cells} == {data["old_dataset_version"], data["new_dataset_version"]}
    assert {row["definition_id"] for row in cells} == {data["old_definition"], data["new_definition"]}
    assert len({(row["unit"], row["currency"]) for row in cells}) == 1

    async with get_sessionmaker()() as db:
        changed = await db.get(MetricDefinition, UUID(data["new_definition"]))
        changed.unit = "count"
        changed.currency = None
        await db.commit()
    wrong = await client.post("/api/v1/metrictrace/replays", json={
        "workspace_id": workspace,
        "old_version_id": data["old_dataset_version"], "new_version_id": data["new_dataset_version"],
        "old_definition_id": data["old_definition"], "new_definition_id": data["new_definition"],
    })
    assert wrong.status_code == 400, wrong.text
    assert "same unit and currency" in wrong.json()["detail"]
