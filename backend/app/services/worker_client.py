"""Authenticated clients for optional isolated MetricTrace workers."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import time
from typing import Any

import httpx

from app.config import get_settings
from app.middleware.request_logger import request_id_context
from app.schemas.documents import DocumentAnalysisResult
from app.workers.contract import WORKER_CONTRACT_VERSION


class WorkerUnavailableError(RuntimeError):
    """A configured worker could not safely complete a request."""


_unavailable_until: dict[tuple[str, str], float] = {}


def reset_worker_cooldowns() -> None:
    """Clear process-local worker cooldowns (used by isolated regression tests)."""
    _unavailable_until.clear()


def specialist_worker_url(specialist_id: str) -> str:
    """Resolve a fixed specialist-to-worker mapping, never a client-provided URL."""
    for mapping in get_settings().specialist_worker_urls.split(","):
        key, separator, value = mapping.partition("=")
        if separator and key.strip() == specialist_id:
            return value.strip().rstrip("/")
    return ""


class _WorkerClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.settings = get_settings()

    async def _post(
        self,
        path: str,
        payload: dict[str, Any],
        *,
        timeout_seconds: float | None = None,
        expected_kind: str,
        expected_specialist: str | None = None,
        cooldown_scope: str = "shared",
    ) -> dict[str, Any]:
        if not self.settings.worker_shared_token:
            raise WorkerUnavailableError("Worker routing is enabled but WORKER_SHARED_TOKEN is not configured.")
        cooldown_key = (self.base_url, cooldown_scope)
        retry_after = _unavailable_until.get(cooldown_key, 0.0)
        if retry_after > time.monotonic():
            raise WorkerUnavailableError("The worker is temporarily unavailable; using the bounded local fallback.")
        headers = {"X-Worker-Token": self.settings.worker_shared_token}
        if request_id := request_id_context.get():
            headers["X-Request-ID"] = request_id
        timeout = self.settings.worker_timeout_seconds
        if timeout_seconds is not None:
            timeout = min(timeout, max(0.1, timeout_seconds))
        try:
            # One total budget covers the compatibility check and execution.
            # Before sending analytical data, check the fixed configured
            # worker's declared contract and assigned capability.
            async with asyncio.timeout(timeout):
                async with httpx.AsyncClient(
                    timeout=httpx.Timeout(timeout),
                    headers=headers,
                ) as client:
                    health = await client.get(f"{self.base_url}/health", follow_redirects=False)
                    capability = self._validated_json(health)
                    if (capability.get("status") != "ok"
                            or capability.get("worker_contract") != WORKER_CONTRACT_VERSION
                            or capability.get("worker_kind") != expected_kind):
                        raise WorkerUnavailableError("Worker contract is incompatible; using the bounded local fallback.")
                    if expected_specialist is not None:
                        assigned = capability.get("specialists")
                        if not isinstance(assigned, list) or expected_specialist not in assigned:
                            raise WorkerUnavailableError("The configured worker does not advertise this specialist.")
                    response = await client.post(f"{self.base_url}{path}", json=payload, follow_redirects=False)
                    result = self._validated_json(response)
                    if result.get("worker_contract") != WORKER_CONTRACT_VERSION:
                        raise WorkerUnavailableError("Worker response contract changed or is incompatible.")
        except WorkerUnavailableError:
            self._mark_unavailable(cooldown_scope)
            raise
        except (httpx.HTTPError, TimeoutError) as exc:
            self._mark_unavailable(cooldown_scope)
            raise WorkerUnavailableError("The worker service is unavailable. Please retry shortly.") from exc
        _unavailable_until.pop(cooldown_key, None)
        return result

    @staticmethod
    def _validated_json(response: httpx.Response) -> dict[str, Any]:
        if response.status_code != 200:
            raise WorkerUnavailableError("The worker could not process this request safely.")
        try:
            result = response.json()
        except ValueError as exc:
            raise WorkerUnavailableError("The worker returned an invalid response.") from exc
        if not isinstance(result, dict):
            raise WorkerUnavailableError("The worker returned an invalid response.")
        return result

    def _mark_unavailable(self, cooldown_scope: str = "shared") -> None:
        _unavailable_until[(self.base_url, cooldown_scope)] = time.monotonic() + self.settings.worker_unavailable_cooldown_seconds


class SpecialistWorkerClient(_WorkerClient):
    async def invoke(
        self,
        specialist_id: str,
        skill: str,
        params: dict[str, Any],
        *,
        timeout_seconds: float | None = None,
        cooldown_scope: str = "shared",
    ) -> Any:
        result = await self._post(
            f"/v1/specialists/{specialist_id}/invoke",
            {"skill": skill, "params": params},
            timeout_seconds=timeout_seconds,
            expected_kind="specialist",
            expected_specialist=specialist_id,
            cooldown_scope=cooldown_scope,
        )
        if (result.get("specialist_id") != specialist_id or result.get("skill") != skill
                or not isinstance(result.get("result"), (dict, list))):
            self._mark_unavailable(cooldown_scope)
            raise WorkerUnavailableError("Worker response did not match the requested specialist and skill.")
        return result["result"]


class DocumentWorkerClient(_WorkerClient):
    async def analyze(
        self,
        *,
        document_id: str,
        filename: str,
        raw_bytes: bytes,
        user_question: str | None,
        has_connection: bool,
        has_datasets: bool,
    ) -> DocumentAnalysisResult:
        if len(raw_bytes) > self.settings.worker_max_request_bytes:
            raise WorkerUnavailableError(
                f"Document exceeds the {self.settings.worker_max_request_bytes} byte worker limit."
            )
        result = await self._post(
            "/v1/documents/analyze",
            {
                "document_id": document_id,
                "filename": filename,
                "content_base64": base64.b64encode(raw_bytes).decode("ascii"),
                "user_question": user_question,
                "has_connection": has_connection,
                "has_datasets": has_datasets,
            },
            expected_kind="document_evidence",
        )
        try:
            analysis = DocumentAnalysisResult.model_validate(result)
        except ValueError as exc:
            self._mark_unavailable()
            raise WorkerUnavailableError("The worker returned an invalid document analysis.") from exc
        from app.services.document_intelligence import detect_file_type, sanitize_filename

        expected_name = sanitize_filename(filename)
        expected_hash = hashlib.sha256(raw_bytes).hexdigest()
        citations = [
            *analysis.business_context.source_citations,
            *(claim.citation for claim in analysis.business_context.reported_claims),
        ]
        if (analysis.filename != expected_name or analysis.file_type != detect_file_type(expected_name)
                or analysis.content_hash != expected_hash
                or any(c.document_id != document_id or c.content_hash != expected_hash for c in citations)):
            self._mark_unavailable()
            raise WorkerUnavailableError("Worker document evidence did not match the submitted document.")
        return analysis
