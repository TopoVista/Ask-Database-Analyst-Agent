"""Authenticated clients for optional isolated MetricTrace workers."""

from __future__ import annotations

import base64
from typing import Any

import httpx

from app.config import get_settings
from app.middleware.request_logger import request_id_context
from app.schemas.documents import DocumentAnalysisResult


class WorkerUnavailableError(RuntimeError):
    """A configured worker could not safely complete a request."""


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

    async def _post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.settings.worker_shared_token:
            raise WorkerUnavailableError("Worker routing is enabled but WORKER_SHARED_TOKEN is not configured.")
        headers = {"X-Worker-Token": self.settings.worker_shared_token}
        if request_id := request_id_context.get():
            headers["X-Request-ID"] = request_id
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.worker_timeout_seconds),
                headers=headers,
            ) as client:
                response = await client.post(f"{self.base_url}{path}", json=payload)
        except httpx.HTTPError as exc:
            raise WorkerUnavailableError("The worker service is unavailable. Please retry shortly.") from exc
        if response.status_code >= 400:
            raise WorkerUnavailableError("The worker could not process this request safely.")
        try:
            result = response.json()
        except ValueError as exc:
            raise WorkerUnavailableError("The worker returned an invalid response.") from exc
        if not isinstance(result, dict):
            raise WorkerUnavailableError("The worker returned an invalid response.")
        return result


class SpecialistWorkerClient(_WorkerClient):
    async def invoke(self, specialist_id: str, skill: str, params: dict[str, Any]) -> Any:
        result = await self._post(
            f"/v1/specialists/{specialist_id}/invoke",
            {"skill": skill, "params": params},
        )
        return result.get("result")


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
        )
        try:
            return DocumentAnalysisResult.model_validate(result)
        except ValueError as exc:
            raise WorkerUnavailableError("The worker returned an invalid document analysis.") from exc
