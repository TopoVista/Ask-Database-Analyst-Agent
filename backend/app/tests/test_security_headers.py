from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from httpx import ASGITransport, AsyncClient
from starlette.requests import Request

from app.main import unhandled_exception_handler
from app.main import _build_revision
from app.middleware.rate_limiter import RateLimiterMiddleware, _COUNTS
from app.middleware.request_logger import RequestLoggerMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware


async def test_health_response_has_browser_security_headers(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]
    assert len(response.headers["x-request-id"]) == 32
    assert response.json()["revision"] == "unknown"


def test_build_revision_uses_only_safe_deployment_values(monkeypatch):
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc123-verified")
    assert _build_revision() == "abc123-verified"

    monkeypatch.setenv("BUILD_REVISION", "unsafe revision with spaces")
    assert _build_revision() == "abc123-verified"


async def test_request_id_is_propagated_when_client_supplies_valid_value(client):
    response = await client.get("/health", headers={"X-Request-ID": "support-case-2026.12"})

    assert response.headers["x-request-id"] == "support-case-2026.12"


async def test_http_errors_have_stable_code_and_request_id(client):
    response = await client.get("/api/v1/not-a-real-route", headers={"X-Request-ID": "support-not-found"})

    assert response.status_code == 404
    assert response.json()["detail"] == "Not Found"
    assert response.json()["error"] == {"code": "not_found", "request_id": "support-not-found"}
    assert response.headers["x-request-id"] == "support-not-found"


async def test_validation_errors_have_stable_code_and_request_id(client):
    response = await client.get(
        "/api/v1/investigations/not-a-uuid",
        headers={"X-Request-ID": "support-validation"},
    )

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)
    assert response.json()["error"] == {"code": "validation_failed", "request_id": "support-validation"}


async def test_unhandled_error_contract_does_not_expose_exception_text():
    request = Request({"type": "http", "method": "GET", "path": "/test", "headers": []})
    request.state.request_id = "support-internal"

    response = await unhandled_exception_handler(request, RuntimeError("database password=secret"))

    assert response.status_code == 500
    assert b"password=secret" not in response.body
    assert b"support-internal" in response.body


def test_rate_limiter_uses_a_non_reversible_bearer_identity():
    app = FastAPI()
    middleware = RateLimiterMiddleware(app)
    token = "sensitive-session-token"
    request = type("Request", (), {"headers": {"authorization": f"Bearer {token}"}, "client": None})()

    identity = middleware._client_identity(request)

    assert identity.startswith("bearer:")
    assert token not in identity
    assert identity == middleware._client_identity(request)


@pytest.mark.asyncio
async def test_rate_limiter_keeps_distinct_client_tracking_bounded(monkeypatch):
    app = FastAPI()
    app.add_middleware(RateLimiterMiddleware)

    @app.get("/limited")
    async def limited():
        return {"ok": True}

    monkeypatch.setattr(
        "app.middleware.rate_limiter.get_settings",
        lambda: SimpleNamespace(
            environment="development",
            rate_limit_requests=10,
            rate_limit_tracked_clients=2,
        ),
    )
    _COUNTS.clear()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            for token in ("one", "two", "three", "four"):
                response = await client.get("/limited", headers={"Authorization": f"Bearer {token}"})
                assert response.status_code == 200
        # Two identified callers plus one shared overflow bucket is the
        # maximum retained state for this configured cap.
        assert len(_COUNTS) <= 3
        assert any(key.startswith("overflow:") for key in _COUNTS)
    finally:
        _COUNTS.clear()


@pytest.mark.asyncio
async def test_readiness_probe_bypasses_application_rate_limiting(monkeypatch):
    app = FastAPI()
    app.add_middleware(RateLimiterMiddleware)

    @app.get("/ready")
    async def ready():
        return {"status": "ready"}

    monkeypatch.setattr(
        "app.middleware.rate_limiter.get_settings",
        lambda: SimpleNamespace(
            environment="production",
            rate_limit_requests=1,
            rate_limit_tracked_clients=10,
        ),
    )
    _COUNTS.clear()
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            first = await client.get("/ready")
            second = await client.get("/ready")

        assert first.status_code == 200
        assert second.status_code == 200
        assert _COUNTS == {}
    finally:
        _COUNTS.clear()


@pytest.mark.asyncio
async def test_rate_limited_response_keeps_cors_security_and_request_id(monkeypatch):
    app = FastAPI()
    app.add_middleware(RateLimiterMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["https://console.example"],
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestLoggerMiddleware)

    @app.get("/limited")
    async def limited():
        return {"ok": True}

    monkeypatch.setattr(
        "app.middleware.rate_limiter.get_settings",
        lambda: SimpleNamespace(
            environment="development",
            rate_limit_requests=1,
            rate_limit_tracked_clients=10,
        ),
    )
    _COUNTS.clear()
    try:
        headers = {"Origin": "https://console.example", "X-Request-ID": "support-429"}
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            accepted = await client.get("/limited", headers=headers)
            assert accepted.status_code == 200
            response = await client.get("/limited", headers=headers)

        assert response.status_code == 429
        assert response.headers["x-request-id"] == "support-429"
        assert response.headers["access-control-allow-origin"] == "https://console.example"
        assert response.headers["x-content-type-options"] == "nosniff"
        assert accepted.headers["ratelimit-limit"] == "1"
        assert accepted.headers["ratelimit-remaining"] == "0"
        assert response.headers["ratelimit-remaining"] == "0"
        assert response.headers["x-ratelimit-limit"] == "1"
        retry_after_seconds = int(response.headers["retry-after"])
        assert 1 <= retry_after_seconds <= 60
        assert response.json()["error"] == {"code": "rate_limited", "retry_after_seconds": retry_after_seconds}
    finally:
        _COUNTS.clear()


async def test_ready_checks_metadata_database(client):
    response = await client.get("/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


async def test_metrics_is_opt_in_and_exposes_only_aggregate_operational_data(client, monkeypatch):
    from app.config import get_settings

    monkeypatch.setenv("METRICS_TOKEN", "test-metrics-token")
    get_settings.cache_clear()
    try:
        assert (await client.get("/metrics")).status_code == 404
        assert (await client.get("/metrics", headers={"Authorization": "Bearer wrong"})).status_code == 404
        response = await client.get(
            "/metrics", headers={"Authorization": "Bearer test-metrics-token"}
        )
        assert response.status_code == 200, response.text
        assert response.headers["content-type"].startswith("text/plain; version=0.0.4")
        assert "metrictrace_build_info" in response.text
        assert "metrictrace_metrics_database_available 1" in response.text
        assert "workspace" not in response.text.lower()
        assert "credential" not in response.text.lower()
    finally:
        get_settings.cache_clear()
