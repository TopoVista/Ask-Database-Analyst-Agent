"""API integration tests for /api/v1/investigations endpoints."""
from __future__ import annotations

import json
import pytest


@pytest.mark.asyncio
async def test_investigation_capabilities_and_lifecycle(client):
    # 1. List capabilities
    caps_resp = await client.get("/api/v1/investigations/capabilities")
    assert caps_resp.status_code == 200
    caps = caps_resp.json()
    cap_ids = {c["capability_id"] for c in caps}
    assert "document_intelligence" in cap_ids
    assert "sql_execution" in cap_ids

    # 2. Create a planned investigation
    create_resp = await client.post(
        "/api/v1/investigations",
        json={
            "question": "Why did Q3 revenue decline by 15%?",
            "operating_mode": "document_only",
            "interaction_mode": "auto",
        },
    )
    assert create_resp.status_code == 201
    created = create_resp.json()
    inv_id = created["id"]
    assert created["status"] == "planned"
    assert created["task_count"] >= 1
    assert created["plan"]["tasks"][0]["capability_id"] == "document_intelligence"

    # 3. List investigations
    list_resp = await client.get("/api/v1/investigations")
    assert list_resp.status_code == 200
    assert any(item["id"] == inv_id for item in list_resp.json())

    # 4. Execute investigation DAG (SSE)
    exec_resp = await client.post(f"/api/v1/investigations/{inv_id}/execute")
    assert exec_resp.status_code == 200
    events = [
        json.loads(line[6:])
        for line in exec_resp.text.splitlines()
        if line.startswith("data: ")
    ]
    event_types = [e["type"] for e in events]
    assert "investigation.started" in event_types
    assert "investigation.done" in event_types

    # 5. Fetch updated detail & report
    detail_resp = await client.get(f"/api/v1/investigations/{inv_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["status"] == "completed"
    assert len(detail["tasks"]) >= 1
    assert detail["tasks"][0]["status"] == "completed"
    assert detail["report"] is not None

    report_resp = await client.get(f"/api/v1/investigations/{inv_id}/report")
    assert report_resp.status_code == 200
    assert report_resp.json()["tasks_completed"] >= 1
