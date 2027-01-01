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


@pytest.mark.asyncio
@pytest.mark.parametrize(("specialist", "skill", "params"), [
    ("time_series_forecaster", "forecast", {"values": [2, 4, 6, 8], "horizon": 2}),
    ("nlp_text_analyst", "sentiment", {"text": "This product is excellent."}),
    ("anomaly_advanced", "iqr_detect", {"data": [{"value": n} for n in [1, 2, 3, 4, 100]], "column": "value"}),
])
async def test_direct_worker_budget_and_local_fallback_parity(client, monkeypatch, specialist, skill, params):
    from app.services.worker_client import WorkerUnavailableError

    route = f"/api/v1/specialists/{specialist}/invoke"
    body = {"skill": skill, "params": params}
    monkeypatch.setattr("app.services.worker_client.specialist_worker_url", lambda _: "")
    baseline = await client.post(route, json=body)
    assert baseline.status_code == 200
    assert baseline.json()["execution_mode"] == "local"

    monkeypatch.setattr("app.services.worker_client.specialist_worker_url", lambda _: "https://worker.example.test")

    async def unavailable(self, specialist_id, invocation_skill, invocation_params, *, timeout_seconds=None, cooldown_scope="shared"):
        assert (specialist_id, invocation_skill, invocation_params) == (specialist, skill, params)
        assert timeout_seconds == 3.0 and cooldown_scope == "direct-short"
        raise WorkerUnavailableError("synthetic timeout")

    monkeypatch.setattr("app.services.worker_client.SpecialistWorkerClient.invoke", unavailable)
    fallback = await client.post(route, json=body)
    assert fallback.status_code == 200
    assert fallback.json()["execution_mode"] == "local_fallback"
    assert fallback.json()["result"] == baseline.json()["result"]


@pytest.mark.asyncio
async def test_direct_worker_preserves_fast_remote_result(client, monkeypatch):
    monkeypatch.setattr("app.services.worker_client.specialist_worker_url", lambda _: "https://worker.example.test")

    async def available(self, specialist_id, skill, params, *, timeout_seconds=None, cooldown_scope="shared"):
        assert (specialist_id, skill, params, timeout_seconds, cooldown_scope) == (
            "nlp_text_analyst", "sentiment", {"text": "Synthetic input."}, 3.0, "direct-short"
        )
        return {"label": "remote fixture"}

    monkeypatch.setattr("app.services.worker_client.SpecialistWorkerClient.invoke", available)
    response = await client.post(
        "/api/v1/specialists/nlp_text_analyst/invoke",
        json={"skill": "sentiment", "params": {"text": "Synthetic input."}},
    )
    assert response.status_code == 200
    assert response.json()["execution_mode"] == "isolated_worker"
    assert response.json()["result"] == {"label": "remote fixture"}


@pytest.mark.asyncio
@pytest.mark.parametrize("stall_phase", ["health", "execute"])
async def test_direct_worker_budget_actually_bounds_slow_worker(client, monkeypatch, stall_phase):
    import asyncio
    from app.config import get_settings
    from app.services.worker_client import reset_worker_cooldowns
    from app.workers.contract import WORKER_CONTRACT_VERSION

    monkeypatch.setenv("WORKER_SHARED_TOKEN", "synthetic-token")
    monkeypatch.setenv("WORKER_TIMEOUT_SECONDS", "20")
    get_settings.cache_clear()
    reset_worker_cooldowns()
    observed = []

    class HealthResponse:
        status_code = 200

        def json(self):
            return {
                "status": "ok",
                "worker_contract": WORKER_CONTRACT_VERSION,
                "worker_kind": "specialist",
                "specialists": ["nlp_text_analyst"],
            }

    class StubWorkerHTTP:
        def __init__(self, **kwargs):
            assert kwargs["timeout"].read == 3.0
            assert kwargs["timeout"].connect == 3.0

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            return None

        async def get(self, *_, **__):
            observed.append("health")
            if stall_phase == "health":
                await asyncio.Event().wait()
            return HealthResponse()

        async def post(self, *_, **__):
            observed.append("execute")
            await asyncio.Event().wait()

    monkeypatch.setattr("app.services.worker_client.specialist_worker_url", lambda _: "https://worker.example.test")
    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", StubWorkerHTTP)
    try:
        # The stalled worker has no response; without the new cap the route
        # would exceed this watchdog while waiting for the 20s global timeout.
        response = await asyncio.wait_for(
            client.post(
                "/api/v1/specialists/nlp_text_analyst/invoke",
                json={"skill": "sentiment", "params": {"text": "Excellent service."}},
            ),
            timeout=8.0,
        )
        assert response.status_code == 200
        assert response.json()["execution_mode"] == "local_fallback"
        assert observed == (["health"] if stall_phase == "health" else ["health", "execute"])
    finally:
        reset_worker_cooldowns()
        get_settings.cache_clear()


@pytest.mark.asyncio
@pytest.mark.parametrize("horizon", [0, -1, 251, 1_000_000, 1.5, "2", True, None])
async def test_direct_forecast_rejects_unbounded_horizon_before_dispatch(client, monkeypatch, horizon):
    monkeypatch.setattr("app.services.worker_client.specialist_worker_url", lambda _: "https://worker.example.test")
    async def unexpected(*args, **kwargs):
        pytest.fail("Unsafe horizon must not reach a worker")
    monkeypatch.setattr("app.services.worker_client.SpecialistWorkerClient.invoke", unexpected)
    response = await client.post(
        "/api/v1/specialists/time_series_forecaster/invoke",
        json={"skill": "forecast", "params": {"values": [2, 4, 6], "horizon": horizon}},
    )
    assert response.status_code == 422
    assert "Forecast horizon" in response.json()["detail"]


@pytest.mark.asyncio
async def test_larger_valid_direct_forecast_retains_normal_worker_budget(client, monkeypatch):
    monkeypatch.setattr("app.services.worker_client.specialist_worker_url", lambda _: "https://worker.example.test")
    async def available(self, specialist_id, skill, params, **kwargs):
        assert kwargs == {}
        return {"fixture": "normal worker budget"}
    monkeypatch.setattr("app.services.worker_client.SpecialistWorkerClient.invoke", available)
    response = await client.post(
        "/api/v1/specialists/time_series_forecaster/invoke",
        json={"skill": "forecast", "params": {"values": [2, 4, 6], "horizon": 250}},
    )
    assert response.status_code == 200
    assert response.json()["execution_mode"] == "isolated_worker"


def test_fast_direct_budget_excludes_expensive_or_non_numeric_inputs():
    from app.api.v1.specialists import _fast_direct_worker_options
    for identity, params in [
        (("time_series_forecaster", "forecast"), {"values": [1] * 251, "horizon": 5}),
        (("time_series_forecaster", "forecast"), {"values": [True, 2], "horizon": 5}),
        (("time_series_forecaster", "forecast"), {"values": [1, 2], "horizon": 101}),
        (("time_series_forecaster", "forecast"), {"values": [10**500, 2], "horizon": 1}),
        (("nlp_text_analyst", "sentiment"), {"text": "a" * 16_385}),
        (("nlp_text_analyst", "summarize"), {"text": "short"}),
        (("anomaly_advanced", "iqr_detect"), {"data": [{"field": "3"}], "column": "field"}),
        (("anomaly_advanced", "iqr_detect"), {"data": [{"field": 3, "nested": [1]}], "column": "field"}),
    ]:
        assert _fast_direct_worker_options(*identity, params) == {}
