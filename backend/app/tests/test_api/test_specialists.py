"""Tests for specialists API."""

from __future__ import annotations

import pytest


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.asyncio
async def test_list_specialists(client):
    response = await client.get("/api/v1/specialists/")
    assert response.status_code == 200
    data = response.json()
    assert "specialists" in data
    assert isinstance(data["specialists"], list)
    assert data["count"] > 0

    # The Next.js catch-all proxy normalizes a trailing slash away.  Supporting
    # both forms prevents its redirect loop from turning this into an empty UI.
    no_slash_response = await client.get("/api/v1/specialists")
    assert no_slash_response.status_code == 200
    direct = next(item for item in data["specialists"] if item["id"] == "nlp_text_analyst")
    assert direct["direct_invocation"] is True
    assert direct["execution_preference"] == "local"
    assert "sentiment" in direct["skills"]
    text_input = next(field for field in direct["skill_inputs"]["sentiment"] if field["name"] == "text")
    assert text_input == {"name": "text", "kind": "text", "required": True, "default": None}


@pytest.mark.asyncio
async def test_get_specialist(client):
    response = await client.get("/api/v1/specialists/sql_database_analyst")
    assert response.status_code == 200
    data = response.json()
    assert data["id"] == "sql_database_analyst"
    assert "capabilities" in data
    assert data["execution_preference"] == "pipeline"


@pytest.mark.asyncio
async def test_specialist_list_discloses_configured_isolated_worker_without_url(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("SPECIALIST_WORKER_URLS", "nlp_text_analyst=https://worker.example.test")
    get_settings.cache_clear()
    try:
        response = await client.get("/api/v1/specialists")
        direct = next(item for item in response.json()["specialists"] if item["id"] == "nlp_text_analyst")
        assert direct["execution_preference"] == "isolated_worker"
        assert "example.test" not in str(direct)
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_get_nonexistent_specialist(client):
    response = await client.get("/api/v1/specialists/nonexistent")
    assert response.status_code == 404


@pytest.mark.asyncio
async def test_invoke_only_registered_specialist_skill(client):
    response = await client.post(
        "/api/v1/specialists/nlp_text_analyst/invoke",
        json={"skill": "sentiment", "params": {"text": "This product is great"}},
    )
    assert response.status_code == 200

    blocked = await client.post(
        "/api/v1/specialists/nlp_text_analyst/invoke",
        json={"skill": "register", "params": {}},
    )
    assert blocked.status_code == 404


@pytest.mark.asyncio
async def test_direct_specialist_input_is_bounded(client):
    response = await client.post(
        "/api/v1/specialists/anomaly_advanced/invoke",
        json={"skill": "detect_anomalies", "params": {"data": [{"value": 1}] * 501, "columns": ["value"]}},
    )
    assert response.status_code == 422


@pytest.mark.asyncio
async def test_dashboard_invocation_returns_chart_panel(client):
    response = await client.post(
        "/api/v1/specialists/dashboard_expert/invoke",
        json={
            "skill": "assemble_dashboard",
            "params": {
                "query_results": [{
                    "success": True,
                    "task_id": "manual",
                    "task_description": "Revenue by region",
                    "columns": ["region", "revenue"],
                    "rows": [{"region": "North", "revenue": 40}, {"region": "South", "revenue": 20}],
                }],
            },
        },
    )
    assert response.status_code == 200
    panel = response.json()["result"]["panels"][0]
    assert panel["chart_spec"]["chart_type"] == "bar"


@pytest.mark.asyncio
async def test_direct_specialist_falls_back_when_configured_worker_is_unavailable(client, monkeypatch):
    from app.services.worker_client import WorkerUnavailableError

    monkeypatch.setattr(
        "app.services.worker_client.specialist_worker_url",
        lambda _specialist_id: "https://worker.example.test",
    )

    async def unavailable(*_args, **_kwargs):
        raise WorkerUnavailableError("worker unavailable")

    monkeypatch.setattr("app.services.worker_client.SpecialistWorkerClient.invoke", unavailable)

    response = await client.post(
        "/api/v1/specialists/nlp_text_analyst/invoke",
        json={"skill": "sentiment", "params": {"text": "This product is great"}},
    )

    assert response.status_code == 200
    assert response.json()["execution_mode"] == "local_fallback"
