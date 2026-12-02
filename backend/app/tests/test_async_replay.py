from __future__ import annotations

import pytest

from app.workers.metrictrace import MetricTraceWorker
from app.workers.scheduler import MetricTraceScheduler


@pytest.mark.asyncio
async def test_replay_is_persisted_then_completed_by_independent_cell_jobs(client):
    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    payload = {
        "workspace_id": fixture["workspace_id"],
        "old_version_id": fixture["inputs"]["old_dataset_version"],
        "new_version_id": fixture["inputs"]["new_dataset_version"],
        "old_definition_id": fixture["inputs"]["old_definition"],
        "new_definition_id": fixture["inputs"]["new_definition"],
    }
    submitted = await client.post("/api/v1/metrictrace/replays", json=payload)
    assert submitted.status_code == 202, submitted.text
    replay_id = submitted.json()["replay_id"]
    queued = await client.get(f"/api/v1/metrictrace/replays/{replay_id}")
    assert queued.json()["status"] == "queued"
    assert {cell["status"] for cell in queued.json()["cells"]} == {"queued"}

    worker = MetricTraceWorker("test-worker")
    for _ in range(4):
        assert await worker.run_once()
    finished = await client.get(f"/api/v1/metrictrace/replays/{replay_id}")
    body = finished.json()
    assert body["status"] == "completed"
    assert all(cell["status"] == "completed" for cell in body["cells"])
    assert body["attribution"]["total_change"] == "-600000"


@pytest.mark.asyncio
async def test_system_health_exposes_only_aggregate_component_heartbeats(client):
    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    assert not await MetricTraceWorker("health-worker").run_once()
    assert await MetricTraceScheduler().run_once() == 0
    response = await client.get(f"/api/v1/metrictrace/system-health?workspace_id={fixture['workspace_id']}")
    assert response.status_code == 200, response.text
    components = {item["component"]: item for item in response.json()["components"]}
    assert components["worker"]["status"] == "healthy"
    assert components["scheduler"]["status"] == "healthy"
    assert all(set(item) == {"component", "status", "last_heartbeat_at"} for item in components.values())


@pytest.mark.asyncio
async def test_authorized_replay_cancellation_fences_all_unpublished_cells(client):
    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    submitted = await client.post(
        "/api/v1/metrictrace/replays",
        json={
            "workspace_id": fixture["workspace_id"],
            "old_version_id": fixture["inputs"]["old_dataset_version"],
            "new_version_id": fixture["inputs"]["new_dataset_version"],
            "old_definition_id": fixture["inputs"]["old_definition"],
            "new_definition_id": fixture["inputs"]["new_definition"],
        },
    )
    replay_id = submitted.json()["replay_id"]

    cancelled = await client.delete(f"/api/v1/metrictrace/replays/{replay_id}")
    assert cancelled.status_code == 202, cancelled.text
    assert cancelled.json()["status"] == "cancelled"

    replay = await client.get(f"/api/v1/metrictrace/replays/{replay_id}")
    assert replay.json()["status"] == "cancelled"
    assert {cell["status"] for cell in replay.json()["cells"]} == {"cancelled"}

    assert not await MetricTraceWorker("cancelled-worker").run_once()


@pytest.mark.asyncio
async def test_observation_schedule_runs_once_against_the_latest_immutable_snapshot(client):
    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    source = (await client.get(f"/api/v1/metrictrace/sources?workspace_id={fixture['workspace_id']}")).json()["sources"][0]
    created = await client.post(
        "/api/v1/metrictrace/observation-schedules",
        json={
            "workspace_id": fixture["workspace_id"],
            "definition_id": fixture["inputs"]["old_definition"],
            "source_id": source["id"],
            "interval_seconds": 300,
        },
    )
    assert created.status_code == 201, created.text
    schedule = created.json()
    assert schedule["is_active"] is True

    assert await MetricTraceScheduler().run_once() == 1
    assert await MetricTraceScheduler().run_once() == 0
    assert await MetricTraceWorker("observation-worker").run_once()

    observations = await client.get(
        "/api/v1/metrictrace/observations?"
        f"workspace_id={fixture['workspace_id']}&definition_id={fixture['inputs']['old_definition']}&limit=10"
    )
    assert observations.status_code == 200, observations.text
    items = observations.json()["observations"]
    replay_items = [item for item in items if item["schedule_id"] is None]
    scheduled = [item for item in items if item["schedule_id"] == schedule["id"]]
    assert replay_items
    assert len(scheduled) == 1
    assert scheduled[0]["result"] == "2220000"
    assert scheduled[0]["status"] == "completed"

    listed = await client.get(f"/api/v1/metrictrace/observation-schedules?workspace_id={fixture['workspace_id']}")
    assert listed.status_code == 200, listed.text
    assert [row["id"] for row in listed.json()["schedules"]] == [schedule["id"]]

    # Tenant isolation on schedule listing, creation, and deactivation
    foreign_workspace = "00000000-0000-0000-0000-000000000000"
    assert (await client.get(f"/api/v1/metrictrace/observation-schedules?workspace_id={foreign_workspace}")).status_code == 404
    assert (
        await client.post(
            "/api/v1/metrictrace/observation-schedules",
            json={
                "workspace_id": foreign_workspace,
                "definition_id": fixture["inputs"]["old_definition"],
                "source_id": source["id"],
                "interval_seconds": 300,
            },
        )
    ).status_code == 404
    assert (
        await client.delete(
            f"/api/v1/metrictrace/observation-schedules/{schedule['id']}?workspace_id={foreign_workspace}"
        )
    ).status_code == 404

    deactivated = await client.delete(
        f"/api/v1/metrictrace/observation-schedules/{schedule['id']}?workspace_id={fixture['workspace_id']}"
    )
    assert deactivated.status_code == 200, deactivated.text
    assert deactivated.json()["is_active"] is False

    # Deactivated schedule does not enqueue new jobs
    assert await MetricTraceScheduler().run_once() == 0

    # Invalid interval is rejected
    invalid = await client.post(
        "/api/v1/metrictrace/observation-schedules",
        json={
            "workspace_id": fixture["workspace_id"],
            "definition_id": fixture["inputs"]["old_definition"],
            "source_id": source["id"],
            "interval_seconds": 60,
        },
    )
    assert invalid.status_code in (400, 422)


@pytest.mark.asyncio
async def test_deactivated_schedule_skips_queued_job_without_recording_observation(client):
    from datetime import datetime, timedelta, timezone

    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    source = (await client.get(f"/api/v1/metrictrace/sources?workspace_id={fixture['workspace_id']}")).json()["sources"][0]
    created = await client.post(
        "/api/v1/metrictrace/observation-schedules",
        json={
            "workspace_id": fixture["workspace_id"],
            "definition_id": fixture["inputs"]["old_definition"],
            "source_id": source["id"],
            "interval_seconds": 300,
        },
    )
    assert created.status_code == 201
    schedule_id = created.json()["id"]

    # Enqueue in a future window so it won't collide, then deactivate before worker runs
    future = datetime.now(timezone.utc) + timedelta(hours=1)
    from app.models.database import get_sessionmaker
    from app.services.metrictrace_service import MetricTraceService

    async with get_sessionmaker()() as db:
        assert await MetricTraceService(db).enqueue_scheduled_metric_observations(now=future) == 1
        await db.commit()

    deactivated = await client.delete(
        f"/api/v1/metrictrace/observation-schedules/{schedule_id}?workspace_id={fixture['workspace_id']}"
    )
    assert deactivated.status_code == 200
    assert deactivated.json()["is_active"] is False

    # Worker claims and cleanly skips deactivated job without writing a scheduled observation
    assert await MetricTraceWorker("deactivated-worker").run_once()
    observations = await client.get(
        "/api/v1/metrictrace/observations?"
        f"workspace_id={fixture['workspace_id']}&definition_id={fixture['inputs']['old_definition']}&limit=10"
    )
    assert observations.status_code == 200
    assert [item for item in observations.json()["observations"] if item["schedule_id"] == schedule_id] == []

