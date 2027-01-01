from __future__ import annotations

import asyncio
import hashlib
import pytest

from app.workers.contract import WORKER_CONTRACT_VERSION

from app.config import get_settings
from app.middleware.request_logger import request_id_context
from app.services.worker_client import DocumentWorkerClient, SpecialistWorkerClient, WorkerUnavailableError, reset_worker_cooldowns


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
            return {"worker_contract": WORKER_CONTRACT_VERSION, "specialist_id": "nlp_text_analyst", "skill": "sentiment", "result": {"label": "positive"}}

    class Client:
        def __init__(self, **kwargs):
            observed.update(kwargs["headers"])

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, *_args, **_kwargs):
            return _HealthResponse("specialist")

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
async def test_specialist_worker_timeout_cannot_exceed_the_remaining_request_budget(monkeypatch):
    monkeypatch.setenv("WORKER_SHARED_TOKEN", "worker-test-token")
    monkeypatch.setenv("WORKER_TIMEOUT_SECONDS", "20")
    get_settings.cache_clear()
    observed: dict[str, object] = {}

    class Response:
        status_code = 200

        @staticmethod
        def json():
            return {"worker_contract": WORKER_CONTRACT_VERSION, "specialist_id": "nlp_text_analyst", "skill": "sentiment", "result": {"ok": True}}

    class Client:
        def __init__(self, **kwargs):
            observed.update(kwargs)

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def get(self, *_args, **_kwargs):
            return _HealthResponse("specialist")

        async def post(self, *_args, **_kwargs):
            return Response()

    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", Client)
    try:
        result = await SpecialistWorkerClient("https://worker.example.test").invoke(
            "nlp_text_analyst", "sentiment", {"text": "excellent"}, timeout_seconds=3.5
        )
    finally:
        get_settings.cache_clear()

    assert result == {"ok": True}
    assert observed["timeout"].read == 3.5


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

        async def get(self, *_args, **_kwargs):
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


class _HealthResponse:
    status_code = 200

    def __init__(self, kind, **overrides):
        self.payload = {"status": "ok", "worker_contract": WORKER_CONTRACT_VERSION,
                        "worker_kind": kind, "specialists": ["nlp_text_analyst"], **overrides}

    def json(self):
        return self.payload


@pytest.mark.asyncio
@pytest.mark.parametrize("health_payload", [
    {"worker_contract": None},
    {"worker_contract": "old-worker"},
    {"worker_kind": "document_evidence"},
    {"specialists": ["time_series_forecaster"]},
])
async def test_incompatible_worker_never_receives_analytical_payload(monkeypatch, health_payload):
    monkeypatch.setenv("WORKER_SHARED_TOKEN", "worker-test-token")
    get_settings.cache_clear()
    sent = []

    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, *args, **kwargs):
            sent.append("health")
            return _HealthResponse("specialist", **health_payload)
        async def post(self, *args, **kwargs):
            sent.append("post")
            raise AssertionError("Payload must not be sent to incompatible worker")

    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", Client)
    try:
        with pytest.raises(WorkerUnavailableError):
            await SpecialistWorkerClient("https://worker.example.test").invoke("nlp_text_analyst", "sentiment", {"text":"synthetic"})
        assert sent == ["health"]
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
@pytest.mark.parametrize("overrides", [
    {"worker_contract": "old-worker"}, {"specialist_id": "wrong"}, {"skill": "wrong"},
    {"result": None}, {"result": "not-structured"},
])
async def test_worker_result_requires_matching_contract_identity_and_structure(monkeypatch, overrides):
    monkeypatch.setenv("WORKER_SHARED_TOKEN", "worker-test-token")
    get_settings.cache_clear()

    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, *args, **kwargs): return _HealthResponse("specialist")
        async def post(self, *args, **kwargs):
            payload={"worker_contract":WORKER_CONTRACT_VERSION,"specialist_id":"nlp_text_analyst","skill":"sentiment","result":{"ok":True},**overrides}
            return type("Response",(),{"status_code":200,"json":lambda self:payload})()

    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", Client)
    try:
        with pytest.raises(WorkerUnavailableError):
            await SpecialistWorkerClient("https://worker.example.test").invoke("nlp_text_analyst", "sentiment", {"text":"synthetic"})
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_total_budget_covers_compatibility_check_and_execution(monkeypatch):
    monkeypatch.setenv("WORKER_SHARED_TOKEN", "worker-test-token")
    get_settings.cache_clear()

    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, *args, **kwargs):
            await asyncio.sleep(.075)
            return _HealthResponse("specialist")
        async def post(self, *args, **kwargs):
            await asyncio.sleep(.075)
            return _HealthResponse("specialist")

    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", Client)
    try:
        with pytest.raises(WorkerUnavailableError, match="unavailable"):
            await SpecialistWorkerClient("https://worker.example.test").invoke("nlp_text_analyst", "sentiment", {}, timeout_seconds=.1)
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
@pytest.mark.parametrize("mismatch", [None, "hash", "filename", "file_type", "citation_id", "citation_hash"])
async def test_document_worker_receipt_is_bound_to_submitted_bytes(monkeypatch, mismatch):
    monkeypatch.setenv("WORKER_SHARED_TOKEN", "worker-test-token")
    get_settings.cache_clear()
    raw = b"region,revenue\nNorth,120\n"
    digest = hashlib.sha256(raw).hexdigest()
    citation = {"document_id":"synthetic-doc","content_hash":digest,"page_number":1,"excerpt":"North","extraction_method":"structured"}
    payload = {"worker_contract":WORKER_CONTRACT_VERSION,"filename":"metrics.csv","file_type":"csv","content_hash":digest,
               "document_kind":"data","extraction_status":"complete","readiness_status":"ready",
               "business_context":{"source_citations":[citation]}}
    if mismatch == "hash": payload["content_hash"]="a"*64
    if mismatch == "filename": payload["filename"]="other.csv"
    if mismatch == "file_type": payload["file_type"]="txt"
    if mismatch == "citation_id": citation["document_id"]="other-doc"
    if mismatch == "citation_hash": citation["content_hash"]="b"*64

    class Client:
        def __init__(self, **kwargs): pass
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, *args, **kwargs): return _HealthResponse("document_evidence")
        async def post(self, *args, **kwargs):
            return type("Response",(),{"status_code":200,"json":lambda self:payload})()

    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", Client)
    try:
        client=DocumentWorkerClient("https://worker.example.test")
        args=dict(document_id="synthetic-doc", filename="metrics.csv", raw_bytes=raw,
                  user_question=None, has_connection=False, has_datasets=False)
        if mismatch:
            with pytest.raises(WorkerUnavailableError, match="submitted document"):
                await client.analyze(**args)
        else:
            result=await client.analyze(**args)
            assert result.content_hash==digest
    finally:
        get_settings.cache_clear()


@pytest.mark.asyncio
async def test_direct_short_timeout_does_not_poison_healthy_shared_worker(monkeypatch):
    """A worker just slower than the direct budget is healthy for chat."""
    monkeypatch.setenv("WORKER_SHARED_TOKEN", "worker-test-token")
    monkeypatch.setenv("WORKER_TIMEOUT_SECONDS", "20")
    get_settings.cache_clear()
    requests = []

    class Client:
        def __init__(self, **kwargs):
            self.timeout = kwargs["timeout"].read
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def get(self, *args, **kwargs):
            requests.append(("health", self.timeout))
            return _HealthResponse("specialist")
        async def post(self, *args, **kwargs):
            requests.append(("execute", self.timeout))
            await asyncio.sleep(3.2)
            payload = {
                "worker_contract": WORKER_CONTRACT_VERSION,
                "specialist_id": "nlp_text_analyst",
                "skill": "sentiment",
                "result": {"ok": True},
            }
            return type("Response", (), {"status_code": 200, "json": lambda self: payload})()

    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", Client)
    args = ("nlp_text_analyst", "sentiment", {"text": "synthetic"})
    try:
        worker = SpecialistWorkerClient("https://worker.example.test")
        with pytest.raises(WorkerUnavailableError):
            await worker.invoke(*args, timeout_seconds=3.0, cooldown_scope="direct-short")
        # Short-budget cooldown skips only another direct-short probe.
        with pytest.raises(WorkerUnavailableError, match="temporarily unavailable"):
            await worker.invoke(*args, timeout_seconds=3.0, cooldown_scope="direct-short")
        result = await worker.invoke(*args, timeout_seconds=20.0)
        assert result == {"ok": True}
        assert requests == [("health", 3.0), ("execute", 3.0), ("health", 20.0), ("execute", 20.0)]
    finally:
        get_settings.cache_clear()
