"""Authenticated clients for optional isolated MetricTrace workers."""

from __future__ import annotations

import base64
import time
from typing import Any

import httpx

from app.config import get_settings
from app.middleware.request_logger import request_id_context
from app.schemas.documents import DocumentAnalysisResult


class WorkerUnavailableError(RuntimeError):
    """A configured worker could not safely complete a request."""


_unavailable_until: dict[str, float] = {}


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
    ) -> dict[str, Any]:
        if not self.settings.worker_shared_token:
            raise WorkerUnavailableError("Worker routing is enabled but WORKER_SHARED_TOKEN is not configured.")
        retry_after = _unavailable_until.get(self.base_url, 0.0)
        if retry_after > time.monotonic():
            raise WorkerUnavailableError("The worker is temporarily unavailable; using the bounded local fallback.")
        headers = {"X-Worker-Token": self.settings.worker_shared_token}
        if request_id := request_id_context.get():
            headers["X-Request-ID"] = request_id
        timeout = self.settings.worker_timeout_seconds
        if timeout_seconds is not None:
            timeout = min(timeout, max(0.1, timeout_seconds))
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(timeout),
                headers=headers,
            ) as client:
                response = await client.post(f"{self.base_url}{path}", json=payload)
        except httpx.HTTPError as exc:
            self._mark_unavailable()
            raise WorkerUnavailableError("The worker service is unavailable. Please retry shortly.") from exc
        if response.status_code >= 400:
            self._mark_unavailable()
            raise WorkerUnavailableError("The worker could not process this request safely.")
        try:
            result = response.json()
        except ValueError as exc:
            self._mark_unavailable()
            raise WorkerUnavailableError("The worker returned an invalid response.") from exc
        if not isinstance(result, dict):
            self._mark_unavailable()
            raise WorkerUnavailableError("The worker returned an invalid response.")
        _unavailable_until.pop(self.base_url, None)
        return result

    def _mark_unavailable(self) -> None:
        _unavailable_until[self.base_url] = time.monotonic() + self.settings.worker_unavailable_cooldown_seconds


class SpecialistWorkerClient(_WorkerClient):
    async def invoke(
        self,
        specialist_id: str,
        skill: str,
        params: dict[str, Any],
        *,
        timeout_seconds: float | None = None,
    ) -> Any:
        result = await self._post(
            f"/v1/specialists/{specialist_id}/invoke",
            {"skill": skill, "params": params},
            timeout_seconds=timeout_seconds,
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
