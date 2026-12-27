from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest

from app.domain.proactive_alerts import build_policy, evaluate_watch
from app.models.database import get_sessionmaker
from app.models.metrictrace import DatasetVersion
from app.services.metrictrace_service import MetricTraceService
from app.workers.metrictrace import MetricTraceWorker
from app.workers.scheduler import MetricTraceScheduler


@pytest.mark.parametrize("value,age,enabled,duplicate,expected", [
    ("101", 0, True, False, "threshold_breached"),
    ("100", 0, True, False, "within_threshold"),
    ("99", 0, True, False, "within_threshold"),
    ("101", 301, True, False, "stale_evidence"),
    ("101", -1, True, False, "stale_evidence"),
    ("NaN", 0, True, False, "missing_evidence"),
    ("None", 0, True, False, "missing_evidence"),
    ("101", 0, False, False, "disabled"),
    ("101", 0, True, True, "duplicate_snapshot"),
])
def test_watch_outcomes(value, age, enabled, duplicate, expected):
    now = datetime.now(timezone.utc)
    rule = build_policy("above", "100", 300, "self_email_draft")
    outcome = evaluate_watch(rule, value, now - timedelta(seconds=age), now,
                             enabled=enabled, already_evaluated=duplicate, evidence={"snapshot": "abc"})
    assert outcome["status"] == expected
    assert outcome["rounds"] == 1
    assert outcome["external_delivery"] == "not_attempted"
    assert ("draft" in outcome) is (expected == "threshold_breached")
    if expected == "threshold_breached":
        assert outcome["draft"]["status"] == "awaiting_verified_self_delivery"


@pytest.mark.parametrize("threshold", ["NaN", "Infinity", "1e999", "", "not a number"])
def test_invalid_policy_rejected(threshold):
    with pytest.raises(ValueError):
        build_policy("below", threshold, 300, "in_app")


def test_missing_snapshot_and_calendar_provider_not_called():
    now = datetime.now(timezone.utc)
    rule = build_policy("below", "100", 300, "self_calendar_draft")
    missing = evaluate_watch(rule, "5", None, now, enabled=True, already_evaluated=False, evidence={})
    assert missing["status"] == "missing_evidence"
    alert = evaluate_watch(rule, "5", now, now, enabled=True, already_evaluated=False, evidence={})
    assert alert["draft"]["status"] == "awaiting_verified_self_delivery"
    assert alert["external_delivery"] == "not_attempted"


@pytest.mark.asyncio
async def test_real_scheduler_watch_alert_and_dedupe(client):
    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    workspace = fixture["workspace_id"]
    definition = fixture["inputs"]["old_definition"]
    version_id = fixture["inputs"]["new_dataset_version"]
    source = (await client.get(f"/api/v1/metrictrace/sources?workspace_id={workspace}")).json()["sources"][0]
    now = datetime.now(timezone.utc)
    async with get_sessionmaker()() as db:
        version = await db.get(DatasetVersion, UUID(version_id))
        version.captured_at = now
        version.source_snapshot_at = now
        await db.commit()
    payload = {"workspace_id": workspace, "definition_id": definition, "source_id": source["id"],
               "interval_seconds": 300, "alert_policy": {
                   "operator": "below", "threshold": "2300000",
                   "max_age_seconds": 3600, "destination": "self_email_draft"}}
    response = await client.post("/api/v1/metrictrace/observation-schedules", json=payload)
    assert response.status_code == 201, response.text
    schedule_id = response.json()["id"]
    assert await MetricTraceScheduler().run_once() == 1
    assert await MetricTraceWorker("watch-worker").run_once()
    path = f"/api/v1/metrictrace/observations?workspace_id={workspace}&definition_id={definition}&limit=10"
    rows = (await client.get(path)).json()["observations"]
    scheduled = [r for r in rows if r["schedule_id"] == schedule_id]
    result = scheduled[0]["warnings"][0]
    assert result["status"] == "threshold_breached", result
    assert result["evidence"]["dataset_version_id"] == version_id
    assert result["value"] == "2220000"
    assert result["draft"]["status"] == "awaiting_verified_self_delivery"
    async with get_sessionmaker()() as db:
        assert await MetricTraceService(db).enqueue_scheduled_metric_observations(now + timedelta(seconds=301)) == 1
        await db.commit()
    assert await MetricTraceWorker("watch-worker").run_once()
    rows = (await client.get(path)).json()["observations"]
    outcomes = [r["warnings"][0] for r in rows if r["schedule_id"] == schedule_id]
    assert sorted(r["status"] for r in outcomes) == ["duplicate_snapshot", "threshold_breached"]
    assert sum("draft" in r for r in outcomes) == 1
    await client.delete(f"/api/v1/metrictrace/observation-schedules/{schedule_id}?workspace_id={workspace}")
    assert await MetricTraceScheduler().run_once() == 0
