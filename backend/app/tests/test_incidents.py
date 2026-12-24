from __future__ import annotations

from uuid import uuid4

import pytest
from sqlalchemy import select

from app.models.database import get_sessionmaker
from app.models.metrictrace import DurableJob, IncidentNotificationTarget, Workspace, WorkspaceMember
from app.models.plugin import PluginConnection
from app.models.user import User
from app.services.encryption_service import EncryptionService
from app.services.metrictrace_service import MetricTraceService, IncidentDeliveryUnavailable
from app.services.job_queue import DurableJobQueue, StaleLeaseError
from app.workers.metrictrace import MetricTraceWorker


@pytest.mark.asyncio
async def test_incidents_deduplicate_exact_evidence_and_enforce_lifecycle(client):
    async with get_sessionmaker()() as db:
        user = User(clerk_id=f"incident-{uuid4()}", email=f"incident-{uuid4()}@example.test")
        workspace = Workspace(name="incidents")
        db.add_all([user, workspace])
        await db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
        service = MetricTraceService(db)
        first = await service.create_incident(user, workspace.id, "Contract failed", {"evaluation_id": "x", "status": "FAIL"})
        assert (await service.create_incident(user, workspace.id, "Different title", {"evaluation_id": "x", "status": "FAIL"})).id == first.id
        assert (await service.transition_incident(user, first.id, "ACKNOWLEDGED")).status == "ACKNOWLEDGED"
        assert (await service.transition_incident(user, first.id, "INVESTIGATING")).status == "INVESTIGATING"
        assert (await service.transition_incident(user, first.id, "RESOLVED")).status == "RESOLVED"
        assert first.transition_history[-1]["from"] == "INVESTIGATING"
        assert first.transition_history[-1]["to"] == "RESOLVED"
        with pytest.raises(ValueError, match="not allowed"):
            await service.transition_incident(user, first.id, "INVESTIGATING")


@pytest.mark.asyncio
async def test_incident_listing_is_scoped_to_its_owned_workspace(client):
    async with get_sessionmaker()() as db:
        user = User(clerk_id=f"incident-list-{uuid4()}", email=f"incident-list-{uuid4()}@example.test")
        first, second = Workspace(name="first"), Workspace(name="second")
        db.add_all([user, first, second])
        await db.flush()
        db.add_all([WorkspaceMember(workspace_id=first.id, user_id=user.id, role="owner"), WorkspaceMember(workspace_id=second.id, user_id=user.id, role="owner")])
        service = MetricTraceService(db)
        await service.create_incident(user, first.id, "First", {"report": "one"})
        await service.create_incident(user, second.id, "Second", {"report": "two"})
        assert [incident.title for incident in await service.incidents_for_user(user, first.id)] == ["First"]


async def test_incident_api_creates_lists_and_transitions_authoritative_state(client):
    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    created = await client.post("/api/v1/metrictrace/incidents", json={
        "workspace_id": fixture["workspace_id"], "title": "Regression gate failed", "evidence": {"shadow_execution_id": "evidence-1", "status": "FAIL"},
    })
    assert created.status_code == 201, created.text
    incident = created.json()
    listed = await client.get(f"/api/v1/metrictrace/incidents?workspace_id={fixture['workspace_id']}")
    assert listed.status_code == 200
    assert [item["id"] for item in listed.json()["incidents"]] == [incident["id"]]
    transitioned = await client.post(f"/api/v1/metrictrace/incidents/{incident['id']}/transition", json={"status": "ACKNOWLEDGED"})
    assert transitioned.status_code == 200
    assert transitioned.json()["status"] == "ACKNOWLEDGED"
    refreshed = await client.get(f"/api/v1/metrictrace/incidents?workspace_id={fixture['workspace_id']}")
    assert refreshed.json()["incidents"][0]["transition_history"][0]["to"] == "ACKNOWLEDGED"


async def test_failed_persisted_contract_evaluation_opens_evidence_bound_incident(client):
    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    created = await client.post("/api/v1/metrictrace/contracts", json={"workspace_id": fixture["workspace_id"], "name": "Impossible revenue maximum", "contracts": [{"id": "revenue-cap", "type": "maximum", "table": "source_data", "column": "amount_inr", "value": "1"}]})
    assert created.status_code == 201, created.text
    contract_id = created.json()["contract"]["id"]
    evaluated = await client.post(f"/api/v1/metrictrace/contracts/{contract_id}/evaluations", json={"workspace_id": fixture["workspace_id"], "dataset_version_id": fixture["inputs"]["old_dataset_version"]})
    assert evaluated.status_code == 201, evaluated.text
    assert evaluated.json()["evaluation"]["status"] == "FAIL"
    incidents = await client.get(f"/api/v1/metrictrace/incidents?workspace_id={fixture['workspace_id']}")
    assert incidents.status_code == 200
    assert incidents.json()["incidents"][0]["title"] == "Contract evaluation fail"
    detail = await client.get(f"/api/v1/metrictrace/incidents/{incidents.json()['incidents'][0]['id']}")
    assert detail.status_code == 200, detail.text
    assert detail.json()["linked_evidence"]["state"] == "AVAILABLE"
    assert detail.json()["linked_evidence"]["contract_evaluation"]["id"] == evaluated.json()["evaluation"]["id"]


async def test_missing_incident_detail_returns_not_found(client):
    missing = await client.get(f"/api/v1/metrictrace/incidents/{uuid4()}")
    assert missing.status_code == 404


async def test_owner_audit_log_records_incident_lifecycle_without_evidence_payload(client):
    fixture = (await client.post("/api/v1/metrictrace/demo")).json()
    created = await client.post("/api/v1/metrictrace/incidents", json={
        "workspace_id": fixture["workspace_id"], "title": "Audit me", "evidence": {"private_value": "never-in-audit"},
    })
    assert created.status_code == 201, created.text
    transitioned = await client.post(
        f"/api/v1/metrictrace/incidents/{created.json()['id']}/transition",
        json={"status": "ACKNOWLEDGED"},
    )
    assert transitioned.status_code == 200, transitioned.text
    response = await client.get(f"/api/v1/metrictrace/audit-events?workspace_id={fixture['workspace_id']}")
    assert response.status_code == 200, response.text
    events = response.json()["events"]
    assert [event["event_type"] for event in events[:2]] == ["incident.transitioned", "incident.created"]
    assert events[0]["metadata"] == {"status": "ACKNOWLEDGED"}
    assert "private_value" not in str(events)


@pytest.mark.asyncio
async def test_owner_can_explicitly_enable_notification_and_incident_enqueues_delivery(client):
    async with get_sessionmaker()() as db:
        user = User(clerk_id=f"incident-alert-{uuid4()}", email=f"incident-alert-{uuid4()}@example.test")
        workspace = Workspace(name="alerts")
        db.add_all([user, workspace])
        await db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
        encrypted = EncryptionService().encrypt('{"token":"test-token","auth_type":"token"}')
        db.add(
            PluginConnection(
                user_id=user.id,
                plugin_id="slack",
                credentials_encrypted=encrypted,
                account_label="Test Slack",
                scopes="chat:write",
            )
        )
        await db.flush()
        service = MetricTraceService(db)
        target = await service.create_incident_notification_target(user, workspace.id, "metric-alerts")
        assert target.channel == "metric-alerts"
        incident = await service.create_incident(user, workspace.id, "Contract failed", {"status": "FAIL"})
        jobs = list((await db.execute(select(DurableJob).where(DurableJob.workspace_id == workspace.id))).scalars())
        assert len(jobs) == 1
        assert jobs[0].job_type == "INCIDENT_NOTIFICATION"
        assert {key: jobs[0].input_payload[key] for key in ("incident_id", "target_id", "event")} == {
            "incident_id": str(incident.id),
            "target_id": str(target.id),
            "event": "opened",
        }
        await service.deactivate_incident_notification_target(user, workspace.id, target.id)
        assert not (await db.get(IncidentNotificationTarget, target.id)).is_active
        events = await service.workspace_audit_events_for_user(user, workspace.id, 10)
        assert [event.event_type for event in events] == [
            "incident_notification.disabled",
            "incident.created",
            "incident_notification.enabled",
        ]


@pytest.mark.asyncio
async def test_notification_setup_requires_an_owner_and_connected_slack(client):
    async with get_sessionmaker()() as db:
        user = User(clerk_id=f"incident-member-{uuid4()}", email=f"incident-member-{uuid4()}@example.test")
        workspace = Workspace(name="member-alerts")
        db.add_all([user, workspace])
        await db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="member"))
        with pytest.raises(LookupError, match="owner"):
            await MetricTraceService(db).create_incident_notification_target(user, workspace.id, "metric-alerts")


@pytest.mark.asyncio
async def test_workspace_member_cannot_create_or_transition_incidents(client):
    async with get_sessionmaker()() as db:
        owner = User(clerk_id=f"incident-owner-{uuid4()}", email=f"owner-{uuid4()}@example.test")
        member = User(clerk_id=f"incident-readonly-{uuid4()}", email=f"readonly-{uuid4()}@example.test")
        workspace = Workspace(name="role-boundary")
        db.add_all([owner, member, workspace])
        await db.flush()
        db.add_all([
            WorkspaceMember(workspace_id=workspace.id, user_id=owner.id, role="owner"),
            WorkspaceMember(workspace_id=workspace.id, user_id=member.id, role="member"),
        ])
        service = MetricTraceService(db)
        incident = await service.create_incident(owner, workspace.id, "Owner-created", {"evidence": "one"})
        with pytest.raises(LookupError, match="write access"):
            await service.create_incident(member, workspace.id, "Member-created", {"evidence": "two"})
        with pytest.raises(LookupError, match="write access"):
            await service.transition_incident(member, incident.id, "ACKNOWLEDGED")


@pytest.mark.asyncio
async def test_queued_notification_uses_only_the_owner_connector_and_minimal_incident_text(client, monkeypatch):
    async with get_sessionmaker()() as db:
        user = User(clerk_id=f"incident-delivery-{uuid4()}", email=f"incident-delivery-{uuid4()}@example.test")
        workspace = Workspace(name="delivery")
        db.add_all([user, workspace])
        await db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
        db.add(PluginConnection(user_id=user.id, plugin_id="slack", credentials_encrypted=EncryptionService().encrypt('{"token":"test-token"}'), account_label="Test Slack", scopes="chat:write"))
        await db.flush()
        service = MetricTraceService(db)
        target = await service.create_incident_notification_target(user, workspace.id, "metric-alerts")
        incident = await service.create_incident(user, workspace.id, "Sensitive source failure", {"secret": "must-not-send"})

        captured: dict = {}

        async def fake_execute_action(_self, user_id, plugin_id, action, params, **kwargs):
            captured.update({"user_id": user_id, "plugin_id": plugin_id, "action": action, "params": params, **kwargs})
            return type("Response", (), {"summary": "Posted", "success": True})()

        monkeypatch.setattr("app.services.metrictrace_service.PluginService.execute_action", fake_execute_action)
        queue = DurableJobQueue(db)
        job = await queue.claim("test-worker")
        await db.commit()
        result = await service.execute_incident_notification(job.id, queue, "test-worker", job.fencing_token)
        assert result["summary"] == "Posted"
        assert captured["user_id"] == user.id
        assert captured["plugin_id"] == "slack"
        assert captured["action"] == "post_message"
        assert captured["state_change_authorized"] is True
        assert captured["params"]["channel"] == "metric-alerts"
        assert "Sensitive source failure" in captured["params"]["text"]
        assert "must-not-send" not in captured["params"]["text"]


async def test_outbox_repeat_lifecycle_and_restart_dispatch_intent(client, monkeypatch):
    from datetime import datetime, timedelta, timezone
    emitted = []
    async def fake_execute(_self, user_id, plugin_id, action, params, **kwargs):
        emitted.append((user_id, params.copy()))
        return type("Response", (), {"summary": "Posted", "success": True})()
    monkeypatch.setattr("app.services.metrictrace_service.PluginService.execute_action", fake_execute)
    async with get_sessionmaker()() as db:
        owner=User(clerk_id=f"outbox-{uuid4()}",email=f"outbox-{uuid4()}@example.test")
        workspace=Workspace(name="outbox synthetic")
        db.add_all([owner,workspace]);await db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id,user_id=owner.id,role="owner"))
        db.add(PluginConnection(user_id=owner.id,plugin_id="slack",credentials_encrypted=EncryptionService().encrypt('{"token":"test-token"}'),account_label="Synthetic Slack",scopes="chat:write"))
        await db.flush();service=MetricTraceService(db)
        target=await service.create_incident_notification_target(owner,workspace.id,"test-channel")
        incident=await service.create_incident(owner,workspace.id,"Original title",{"private":"never-send"})
        for state in ("RESOLVED","REOPENED","RESOLVED"):
            await service.transition_incident(owner,incident.id,state)
        jobs=list((await db.execute(select(DurableJob).where(DurableJob.workspace_id==workspace.id).order_by(DurableJob.created_at))).scalars())
        assert len(jobs)==4 and len({j.idempotency_key for j in jobs})==4
        assert [j.input_payload["snapshot"]["ordinal"] for j in jobs]==[0,1,2,3]
        assert [j.input_payload["snapshot"]["to"] for j in jobs]==["OPEN","RESOLVED","REOPENED","RESOLVED"]
        # Re-enqueue exact retained event does not allocate another durable unit.
        await service._enqueue_incident_notifications(incident,"transitioned",incident.transition_history[-1])
        assert len(list((await db.execute(select(DurableJob).where(DurableJob.workspace_id==workspace.id))).scalars()))==4
        incident.title="Later changed title";await db.commit()
        assert emitted==[]
        with pytest.raises(StaleLeaseError):
            await service.execute_incident_notification(jobs[0].id,DurableJobQueue(db),"unclaimed-worker",0)
        first=await DurableJobQueue(db).claim("old-worker");await db.commit()
        with pytest.raises(StaleLeaseError):
            await service.execute_incident_notification(first.id,DurableJobQueue(db),"old-worker",first.fencing_token+1)
        assert emitted==[]
        await service.execute_incident_notification(first.id,DurableJobQueue(db),"old-worker",first.fencing_token)
        # Simulate worker crash before writing confirmed queue result.
        first.lease_expires_at=datetime.now(timezone.utc)-timedelta(seconds=1);await db.commit()
        first_id=first.id
    async with get_sessionmaker()() as db:
        queue=DurableJobQueue(db);reclaimed=await queue.claim("new-worker");assert reclaimed.id==first_id;await db.commit()
        with pytest.raises(IncidentDeliveryUnavailable):
            await MetricTraceService(db).execute_incident_notification(reclaimed.id,queue,"new-worker",reclaimed.fencing_token)
        await queue.fail(reclaimed.id,"new-worker",reclaimed.fencing_token,"permanent","unconfirmed");await db.commit()
        assert len(emitted)==1 and "Status: OPEN" in emitted[0][1]["text"] and "Original title" in emitted[0][1]["text"]
        assert "never-send" not in emitted[0][1]["text"]
    worker=MetricTraceWorker("synthetic-worker")
    assert await worker.run_once()
    assert await worker.run_once()
    assert await worker.run_once()
    assert not await worker.run_once()
    assert len(emitted)==4
    assert [text["text"].split("Status: ")[1].splitlines()[0] for _,text in emitted]==["OPEN","RESOLVED","REOPENED","RESOLVED"]
    assert all("Later changed title" not in text["text"] for _,text in emitted)


async def test_outbox_revoked_target_owner_and_legacy_jobs_fail_closed(client, monkeypatch):
    async def never_execute(*args, **kwargs):
        pytest.fail("unauthorized notification must not send")
    monkeypatch.setattr("app.services.metrictrace_service.PluginService.execute_action", never_execute)
    async with get_sessionmaker()() as db:
        owner=User(clerk_id=f"outbox-{uuid4()}",email=f"outbox-{uuid4()}@example.test")
        workspace=Workspace(name="outbox synthetic")
        db.add_all([owner,workspace]);await db.flush()
        member=WorkspaceMember(workspace_id=workspace.id,user_id=owner.id,role="owner");db.add(member)
        db.add(PluginConnection(user_id=owner.id,plugin_id="slack",credentials_encrypted=EncryptionService().encrypt('{"token":"test-token"}'),account_label="Synthetic Slack",scopes="chat:write"))
        await db.flush();service=MetricTraceService(db)
        target=await service.create_incident_notification_target(owner,workspace.id,"test-channel")
        incident=await service.create_incident(owner,workspace.id,"Original title",{})
        await service.deactivate_incident_notification_target(owner,workspace.id,target.id)
        await service.create_incident_notification_target(owner,workspace.id,"test-channel")
        await service.transition_incident(owner,incident.id,"RESOLVED")
        # First pending event is stale due solely to deactivate/reactivate.
        first_queue=DurableJobQueue(db);first=await first_queue.claim("synthetic-old-target");await db.commit()
        with pytest.raises(IncidentDeliveryUnavailable,match="no longer authorized"):
            await service.execute_incident_notification(first.id,first_queue,"synthetic-old-target",first.fencing_token)
        await first_queue.fail(first.id,"synthetic-old-target",first.fencing_token,"permanent","stale target");await db.commit()
        # A second otherwise-current event is unusable after owner demotion.
        member.role="editor";await db.flush()
        queue=DurableJobQueue(db)
        await queue.enqueue(workspace.id,"INCIDENT_NOTIFICATION",{"incident_id":str(incident.id),"target_id":str(target.id),"event":"opened"},"legacy-example")
        second=(await db.execute(select(DurableJob).where(DurableJob.workspace_id==workspace.id,DurableJob.status=="QUEUED",DurableJob.idempotency_key!="legacy-example"))).scalars().first()
        foreign=Workspace(name="other synthetic tenant");db.add(foreign);await db.flush()
        await queue.enqueue(foreign.id,"INCIDENT_NOTIFICATION",second.input_payload,second.idempotency_key)
        await db.commit()
    worker=MetricTraceWorker("synthetic-worker")
    for _ in range(3): assert await worker.run_once()
    assert not await worker.run_once()
    async with get_sessionmaker()() as db:
        jobs=list((await db.execute(select(DurableJob))).scalars())
        assert len(jobs)==4 and all(j.status=="FAILED" and j.error["category"]=="permanent" for j in jobs)
