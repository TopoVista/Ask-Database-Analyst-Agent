"""Process-wide request body guard for constrained web-service deployments."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from typing import Any

from app.config import get_settings

ASGIApp = Callable[[dict[str, Any], Callable[[], Awaitable[dict[str, Any]]], Callable[[dict[str, Any]], Awaitable[None]]], Awaitable[None]]


class RequestBodyTooLarge(RuntimeError):
    """Raised before an oversized streamed body reaches a route parser."""


class RequestSizeLimitMiddleware:
    """Reject declared and chunked oversized request bodies before parsing.

    Upload endpoints still apply their tighter file-specific limits. This
    process-wide ceiling protects JSON, form, and multipart routes from an
    unbounded client body exhausting a 512 MB service before Pydantic or the
    multipart parser has a chance to validate it.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    @staticmethod
    async def _send_error(send, *, status: int, detail: str, code: str, request_id: str | None) -> None:
        error: dict[str, str] = {"code": code}
        if request_id:
            error["request_id"] = request_id
        body = json.dumps({"detail": detail, "error": error}).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": status,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http" or scope.get("method") in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return

        settings = get_settings()
        limit = settings.max_request_body_bytes
        headers = dict(scope.get("headers", []))
        declared_length = headers.get(b"content-length")
        state = scope.get("state") or {}
        request_id = state.get("request_id") if isinstance(state, dict) else None
        if declared_length:
            try:
                if int(declared_length) > limit:
                    await self._send_error(
                        send,
                        status=413,
                        detail="Request body exceeds the configured limit.",
                        code="payload_too_large",
                        request_id=request_id,
                    )
                    return
            except ValueError:
                await self._send_error(
                    send,
                    status=400,
                    detail="Invalid Content-Length header.",
                    code="bad_request",
                    request_id=request_id,
                )
                return

        received = 0
        response_started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise RequestBodyTooLarge
            return message

        async def tracking_send(message):
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except RequestBodyTooLarge:
            # Request parsers consume their body before sending a response;
            # retain the guard defensively in case a future route streams.
            if not response_started:
                await self._send_error(
                    send,
                    status=413,
                    detail="Request body exceeds the configured limit.",
                    code="payload_too_large",
                    request_id=request_id,
                )
