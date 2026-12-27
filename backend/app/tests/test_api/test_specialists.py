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


@pytest.mark.asyncio
async def test_conversion_experiment_is_discoverable_and_explicit(client):
    route = "/api/v1/specialists/conversion_experiment_analyst"
    response = await client.get(route)
    assert response.status_code == 200
    metadata = response.json()
    assert metadata["direct_invocation"] is True
    assert metadata["execution_preference"] == "local"
    fields = metadata["skill_inputs"]["conversion_experiment_review"]
    assert {f["name"] for f in fields if f["kind"] == "number" and f["required"]} == {
        "control_visitors", "control_successes", "variant_visitors", "variant_successes", "practical_threshold_pp"
    }
    confirmations = {f["name"]: f["default"] for f in fields if f["kind"] == "boolean"}
    assert confirmations == {"randomized_assignment": False, "independent_unique_units": False,
                             "fixed_horizon_single_outcome": False, "complete_comparable_measurement": False}
    params = {"control_visitors": 1000, "control_successes": 100,
              "variant_visitors": 1000, "variant_successes": 180, "practical_threshold_pp": 2}
    body = {"skill": "conversion_experiment_review", "params": params}
    response = await client.post(route+"/invoke", json=body)
    assert response.status_code == 200
    assert response.json()["result"]["decision"] == "descriptive_only"
    assert response.json()["result"]["significance_test"] is None
    params.update({key: True for key in confirmations})
    response = await client.post(route+"/invoke", json=body)
    assert response.status_code == 200
    assert response.json()["result"]["decision"] == "practical_improvement_supported"
    params["variant_successes"] = 1001
    response = await client.post(route+"/invoke", json=body)
    assert response.status_code == 422
