"""Contract tests for the optional isolated Render worker entry points."""

from __future__ import annotations

import pytest
from httpx import ASGITransport, AsyncClient

from app.config import get_settings
from app.workers.rag_service import app as document_worker
from app.workers.specialist_service import app as specialist_worker
from app.workers.contract import WORKER_CONTRACT_VERSION
from app.services.worker_client import DocumentWorkerClient, SpecialistWorkerClient, reset_worker_cooldowns


@pytest.fixture(autouse=True)
def worker_settings(monkeypatch):
    monkeypatch.setenv("WORKER_SHARED_TOKEN", "worker-test-token")
    get_settings.cache_clear()
    reset_worker_cooldowns()
    yield
    get_settings.cache_clear()
    reset_worker_cooldowns()


@pytest.mark.asyncio
async def test_document_worker_requires_token_and_returns_deterministic_analysis():
    async with AsyncClient(transport=ASGITransport(app=document_worker), base_url="http://worker") as client:
        body = {
            "document_id": "doc-test",
            "filename": "metrics.csv",
            "content_base64": "cmVnaW9uLHJldmVudWUKTm9ydGgsMTIwClNvdXRoLDgwCg==",
        }
        health = await client.get("/health")
        assert health.json()["worker_contract"] == WORKER_CONTRACT_VERSION
        assert health.json()["worker_kind"] == "document_evidence"
        denied = await client.post("/v1/documents/analyze", json=body)
        assert denied.status_code == 401

        response = await client.post(
            "/v1/documents/analyze",
            json=body,
            headers={"X-Worker-Token": "worker-test-token", "X-Request-ID": "investigation-doc-123"},
        )
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "investigation-doc-123"
    result = response.json()
    assert result["worker_contract"] == WORKER_CONTRACT_VERSION
    assert result["file_type"] == "csv"
    assert result["tables"][0]["columns"] == ["region", "revenue"]
    assert result["business_context"]["relevant_datasets"] == ["metrics.csv"]


@pytest.mark.asyncio
async def test_specialist_worker_runs_only_its_assigned_skill(monkeypatch):
    monkeypatch.setenv("WORKER_SPECIALISTS", "nlp_text_analyst")
    async with AsyncClient(transport=ASGITransport(app=specialist_worker), base_url="http://worker") as client:
        health = await client.get("/health")
        assert health.status_code == 200
        assert health.json()["specialists"] == ["nlp_text_analyst"]
        assert health.json()["worker_contract"] == WORKER_CONTRACT_VERSION
        assert health.json()["worker_kind"] == "specialist"

        response = await client.post(
            "/v1/specialists/nlp_text_analyst/invoke",
            json={"skill": "sentiment", "params": {"text": "This is excellent"}},
            headers={"X-Worker-Token": "worker-test-token", "X-Request-ID": "investigation-skill-123"},
        )
        denied = await client.post(
            "/v1/specialists/anomaly_advanced/invoke",
            json={"skill": "detect_zscore", "params": {}},
            headers={"X-Worker-Token": "worker-test-token"},
        )
    assert response.status_code == 200
    assert response.headers["X-Request-ID"] == "investigation-skill-123"
    assert response.json()["worker_contract"] == WORKER_CONTRACT_VERSION
    assert response.json()["result"]["label"] == "positive"
    assert denied.status_code == 404


@pytest.mark.asyncio
async def test_worker_body_limits_reject_declared_and_chunked_payloads(monkeypatch):
    worker_limit = 65_536
    monkeypatch.setenv("WORKER_MAX_REQUEST_BYTES", str(worker_limit))
    get_settings.cache_clear()

    async def oversized_chunks():
        yield b'{"skill":"sentiment","params":{"text":"'
        yield b"x" * 32_769
        yield b"x" * 32_769
        yield b'"}}'

    async with AsyncClient(transport=ASGITransport(app=specialist_worker), base_url="http://worker") as client:
        declared = await client.post(
            "/v1/specialists/nlp_text_analyst/invoke",
            content=b"x" * (worker_limit + 1),
            headers={"X-Worker-Token": "worker-test-token", "Content-Type": "application/json"},
        )
        chunked = await client.post(
            "/v1/specialists/nlp_text_analyst/invoke",
            content=oversized_chunks(),
            headers={"X-Worker-Token": "worker-test-token", "Content-Type": "application/json"},
        )

    assert declared.status_code == 413
    assert chunked.status_code == 413
    assert declared.json()["error"]["code"] == "payload_too_large"


@pytest.mark.asyncio
async def test_real_worker_client_roundtrips_against_synthetic_asgi_workers(monkeypatch):
    monkeypatch.setenv("WORKER_SPECIALISTS", "nlp_text_analyst")
    # Real HTTPX/ASGI protocol, no sockets or configured provider URLs.
    def specialist_client(**kwargs):
        return AsyncClient(transport=ASGITransport(app=specialist_worker), **kwargs)
    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", specialist_client)
    result = await SpecialistWorkerClient("http://worker.test").invoke(
        "nlp_text_analyst", "sentiment", {"text":"This is excellent"}
    )
    assert result["label"] == "positive"
    def document_client(**kwargs):
        return AsyncClient(transport=ASGITransport(app=document_worker), **kwargs)
    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", document_client)
    result = await DocumentWorkerClient("http://worker.test").analyze(
        document_id="synthetic-doc", filename="metrics.csv",
        raw_bytes=b"region,revenue\nNorth,120\nSouth,80\n",
        user_question="Summarize the supplied data", has_connection=False, has_datasets=False,
    )
    assert result.tables[0].columns == ["region", "revenue"]


@pytest.mark.asyncio
async def test_legacy_document_worker_contract_falls_back_to_local_parser_before_payload(monkeypatch):
    from fastapi import FastAPI
    from app.services.document_intelligence import DocumentIntelligenceService
    legacy_worker = FastAPI()
    observations = []

    @legacy_worker.get("/health")
    async def health():
        observations.append("health")
        return {"status":"ok","capability":"document_evidence"}

    @legacy_worker.post("/v1/documents/analyze")
    async def analyze():
        observations.append("post")
        raise AssertionError("Incompatible worker received payload")

    def document_client(**kwargs):
        return AsyncClient(transport=ASGITransport(app=legacy_worker), **kwargs)

    monkeypatch.setenv("RAG_WORKER_URL", "http://legacy.test")
    get_settings.cache_clear()
    monkeypatch.setattr("app.services.worker_client.httpx.AsyncClient", document_client)
    result = await DocumentIntelligenceService(None)._analyze_document(
        document_id="synthetic-doc", filename="metrics.csv",
        raw_bytes=b"region,revenue\nNorth,120\nSouth,80\n",
        user_question=None, has_connection=False, has_datasets=False,
    )
    assert result.tables[0].columns == ["region", "revenue"]
    assert observations == ["health"]
