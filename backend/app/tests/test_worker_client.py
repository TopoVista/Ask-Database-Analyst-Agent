from __future__ import annotations

import pytest

from app.config import get_settings
from app.middleware.request_logger import request_id_context
from app.services.worker_client import SpecialistWorkerClient, WorkerUnavailableError, reset_worker_cooldowns


@pytest.fixture(autouse=True)
def reset_cooldowns():
    reset_worker_cooldowns()
    yield
    reset_worker_cooldowns()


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


@pytest.mark.asyncio
async def test_worker_client_uses_local_fallback_cooldown_after_an_unavailable_response(monkeypatch):
    monkeypatch.setenv("WORKER_SHARED_TOKEN", "worker-test-token")
    get_settings.cache_clear()
    requests = 0

    class Response:
        status_code = 503

    class Client:
        def __init__(self, **_kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, *_args, **_kwargs):
            nonlocal requests
            requests += 1
            return Response()

    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", Client)
    client = SpecialistWorkerClient("https://worker.example.test")
    try:
        with pytest.raises(WorkerUnavailableError):
            await client.invoke("nlp_text_analyst", "sentiment", {"text": "excellent"})
        with pytest.raises(WorkerUnavailableError, match="temporarily unavailable"):
            await client.invoke("nlp_text_analyst", "sentiment", {"text": "excellent"})
    finally:
        get_settings.cache_clear()

    assert requests == 1
