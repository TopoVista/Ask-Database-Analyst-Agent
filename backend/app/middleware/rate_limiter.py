from __future__ import annotations

import hashlib
import time
from collections import defaultdict

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.config import get_settings

_COUNTS: dict[str, int] = defaultdict(int)


class RateLimiterMiddleware(BaseHTTPMiddleware):
    @staticmethod
    def _client_identity(request: Request) -> str:
        """Return a privacy-preserving rate-limit key for one caller.

        On a hosted service, every browser request can have the same reverse
        proxy IP.  Authenticated calls are therefore separated using a
        one-way digest of the already-present bearer token.  The raw token is
        never put in logs or the in-memory key map.
        """
        authorization = request.headers.get("authorization", "")
        scheme, _, credential = authorization.partition(" ")
        if scheme.lower() == "bearer" and credential.strip():
            digest = hashlib.sha256(credential.strip().encode("utf-8")).hexdigest()
            return f"bearer:{digest}"
        return f"ip:{request.client.host if request.client else 'unknown'}"

    async def dispatch(self, request: Request, call_next):
        settings = get_settings()
        if settings.environment == "test":
            return await call_next(request)

        # 🔥 CRITICAL FIX: allow preflight requests
        if request.method == "OPTIONS":
            return await call_next(request)

        # optional skip paths
        if request.url.path in {"/health", "/docs", "/openapi.json"}:
            return await call_next(request)

        minute = int(time.time() // 60)
        client_identity = self._client_identity(request)
        for old_key in list(_COUNTS):
            try:
                if int(old_key.rsplit(":", 1)[1]) < minute - 1:
                    _COUNTS.pop(old_key, None)
            except ValueError:
                _COUNTS.pop(old_key, None)

        key = f"{client_identity}:{minute}"
        # A forged stream of distinct credentials must not turn a lightweight
        # in-memory limit into an unbounded memory allocation. New identities
        # share a bounded overflow bucket until the current minute expires.
        if key not in _COUNTS and len(_COUNTS) >= settings.rate_limit_tracked_clients:
            key = f"overflow:{minute}"
        _COUNTS[key] += 1

        if _COUNTS[key] > settings.rate_limit_requests:
            return JSONResponse(
                status_code=429,
                content={
                    "detail": f"Rate limit exceeded. Max {settings.rate_limit_requests} requests per minute.",
                    "error": {"code": "rate_limited", "retry_after_seconds": 60},
                },
                headers={"Retry-After": "60"},
            )

        return await call_next(request)

