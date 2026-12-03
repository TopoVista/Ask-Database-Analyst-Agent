"""Process-wide request body guard for constrained web-service deployments."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Awaitable, Callable
from tempfile import SpooledTemporaryFile
from typing import Any

from app.config import get_settings

ASGIApp = Callable[[dict[str, Any], Callable[[], Awaitable[dict[str, Any]]], Callable[[dict[str, Any]], Awaitable[None]]], Awaitable[None]]


class RequestSizeLimitMiddleware:
    """Reject declared and chunked oversized request bodies before parsing.

    Upload endpoints still apply their tighter file-specific limits. This
    process-wide ceiling protects JSON, form, and multipart routes from an
    unbounded client body exhausting a 512 MB service before Pydantic or the
    multipart parser has a chance to validate it.
    """

    def __init__(self, app: ASGIApp, limit_resolver: Callable[[], int] | None = None) -> None:
        self.app = app
        self.limit_resolver = limit_resolver or (lambda: get_settings().max_request_body_bytes)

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

        limit = self.limit_resolver()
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

        # FastAPI normalizes receive-side parser exceptions to a generic 400
        # before an outer ASGI wrapper can format them. Preflight the body and
        # replay it only after it fits the cap so both chunked and declared
        # requests retain the same 413 contract. A small in-memory spool rolls
        # over to a temporary file, avoiding a second multi-megabyte in-memory
        # allocation on the constrained hosted service.
        received = 0
        spool_limit = min(limit, 1_048_576)
        with SpooledTemporaryFile(max_size=spool_limit, mode="w+b") as body_spool:
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    break
                if message["type"] != "http.request":
                    continue

                chunk = message.get("body", b"")
                received += len(chunk)
                if received > limit:
                    await self._send_error(
                        send,
                        status=413,
                        detail="Request body exceeds the configured limit.",
                        code="payload_too_large",
                        request_id=request_id,
                    )
                    return
                if chunk:
                    body_spool.write(chunk)
                if not message.get("more_body", False):
                    break

            body_spool.seek(0)
            replayed = 0
            sent_empty_body = False
            request_lifecycle_complete = asyncio.Event()

            async def replay_receive():
                nonlocal replayed, sent_empty_body
                if replayed < received:
                    chunk = body_spool.read(min(65_536, received - replayed))
                    replayed += len(chunk)
                    return {
                        "type": "http.request",
                        "body": chunk,
                        "more_body": replayed < received,
                    }
                if not sent_empty_body:
                    # Send the conventional terminal request message once.
                    # StreamingResponse may subsequently wait on ``receive``
                    # for a real client disconnect, so do not manufacture one.
                    sent_empty_body = True
                    return {"type": "http.request", "body": b"", "more_body": False}
                await request_lifecycle_complete.wait()
                # The event is never set during a normal request; this return
                # is present only to satisfy the ASGI message contract when a
                # surrounding cancellation mechanism wakes the coroutine.
                return {"type": "http.disconnect"}

            await self.app(scope, replay_receive, send)
