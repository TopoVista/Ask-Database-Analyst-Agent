from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from httpx import ASGITransport, AsyncClient

from app.middleware.request_logger import RequestLoggerMiddleware
from app.middleware.request_size import RequestSizeLimitMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware


def _test_app() -> FastAPI:
    app = FastAPI()
    # This order mirrors the production app: request-size failures retain the
    # outer CORS, security-header, and correlation middleware.
    app.add_middleware(RequestSizeLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(CORSMiddleware, allow_origins=["https://console.example"], allow_methods=["*"], allow_headers=["*"])
    app.add_middleware(RequestLoggerMiddleware)

    @app.post("/echo")
    async def echo(request: Request):
        return {"bytes": len(await request.body())}

    return app


@pytest.mark.asyncio
async def test_declared_oversized_body_has_stable_error_and_gateway_headers(monkeypatch):
    monkeypatch.setattr(
        "app.middleware.request_size.get_settings",
        lambda: SimpleNamespace(max_request_body_bytes=100),
    )
    headers = {"Origin": "https://console.example", "X-Request-ID": "support-body-limit"}
    async with AsyncClient(transport=ASGITransport(app=_test_app()), base_url="http://test") as client:
        response = await client.post("/echo", content=b"x" * 101, headers=headers)

    assert response.status_code == 413
    assert response.json() == {
        "detail": "Request body exceeds the configured limit.",
        "error": {"code": "payload_too_large", "request_id": "support-body-limit"},
    }
    assert response.headers["x-request-id"] == "support-body-limit"
    assert response.headers["access-control-allow-origin"] == "https://console.example"
    assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.asyncio
async def test_chunked_oversized_body_is_rejected_before_route_parsing(monkeypatch):
    monkeypatch.setattr(
        "app.middleware.request_size.get_settings",
        lambda: SimpleNamespace(max_request_body_bytes=100),
    )

    async def chunks():
        yield b"x" * 60
        yield b"y" * 60

    async with AsyncClient(transport=ASGITransport(app=_test_app()), base_url="http://test") as client:
        response = await client.post("/echo", content=chunks(), headers={"X-Request-ID": "chunked-limit"})

    assert response.status_code == 413
    assert response.json()["error"] == {"code": "payload_too_large", "request_id": "chunked-limit"}
