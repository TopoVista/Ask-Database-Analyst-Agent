from __future__ import annotations

import time
import re
from uuid import uuid4
import structlog
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

logger = structlog.get_logger()
_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class RequestLoggerMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        supplied_request_id = request.headers.get("x-request-id", "")
        request_id = supplied_request_id if _REQUEST_ID.fullmatch(supplied_request_id) else uuid4().hex
        request.state.request_id = request_id

        start = time.monotonic()
        response = await call_next(request)
        duration = round((time.monotonic() - start) * 1000, 2)
        response.headers.setdefault("X-Request-ID", request_id)

        logger.info(
            "http_request",
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status_code=response.status_code,
            duration_ms=duration,
            user_agent=request.headers.get("user-agent", ""),
        )

        return response

