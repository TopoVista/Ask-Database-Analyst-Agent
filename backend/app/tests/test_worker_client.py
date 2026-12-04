from __future__ import annotations

import pytest

from app.config import get_settings
from app.middleware.request_logger import request_id_context
from app.services.worker_client import SpecialistWorkerClient


@pytest.mark.asyncio
async def test_worker_client_forwards_request_correlation_id(monkeypatch):
    monkeypatch.setenv("WORKER_SHARED_TOKEN", "worker-test-token")
    get_settings.cache_clear()
    observed: dict[str, str] = {}

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"result": {"label": "positive"}}

    class Client:
        def __init__(self, **kwargs):
            observed.update(kwargs["headers"])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            return Response()

    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", Client)
    token = request_id_context.set("investigation-chain-123")
    try:
        result = await SpecialistWorkerClient("https://worker.example.test").invoke(
            "nlp_text_analyst", "sentiment", {"text": "excellent"}
        )
    finally:
        request_id_context.reset(token)
        get_settings.cache_clear()

    assert result == {"label": "positive"}
    assert observed["X-Worker-Token"] == "worker-test-token"
    assert observed["X-Request-ID"] == "investigation-chain-123"
