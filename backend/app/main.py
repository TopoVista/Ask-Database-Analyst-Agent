from __future__ import annotations

import asyncio
import hmac
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import structlog
import sentry_sdk
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from sqlalchemy import func, select, text
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api import api_router
from app.config import get_settings
from app.db_migrations import ensure_schema_current
from app.middleware.rate_limiter import RateLimiterMiddleware
from app.middleware.request_logger import RequestLoggerMiddleware
from app.middleware.request_size import RequestSizeLimitMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.models.database import dispose_engine, get_engine
from app.models.metrictrace import DurableJob, RuntimeHeartbeat
from app.workers.metrictrace import MetricTraceWorker
from app.workers.scheduler import MetricTraceScheduler

settings = get_settings()
logger = structlog.get_logger(__name__)
_REVISION = re.compile(r"^[A-Za-z0-9._-]{1,80}$")


def _build_revision() -> str:
    """Expose only a safe deploy identifier for operational verification."""
    for variable in ("BUILD_REVISION", "RENDER_GIT_COMMIT", "VERCEL_GIT_COMMIT_SHA"):
        value = os.environ.get(variable, "").strip()
        if _REVISION.fullmatch(value):
            return value
    return "unknown"


async def _supervise_background_loop(name: str, run_forever) -> None:
    """Keep a bounded in-process queue loop alive after recoverable failures."""
    while True:
        try:
            await run_forever()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("metrictrace_background_loop_failed", loop=name)
            await asyncio.sleep(5)


@asynccontextmanager
async def lifespan(_: FastAPI):
    # Run database migrations before accepting any traffic.
    # Raises RuntimeError on failure so the process exits rather than
    # serving requests against an incompatible schema.
    await ensure_schema_current()
    background_tasks: list[asyncio.Task[None]] = []
    if settings.metrictrace_embedded_worker_enabled:
        # The deployment intentionally has one process on Render's 512 MB
        # plan.  These loops claim one durable job at a time and yield between
        # polls, so HTTP handlers remain on the same bounded event loop.
        background_tasks = [
            asyncio.create_task(
                _supervise_background_loop("worker", MetricTraceWorker().run_forever),
                name="metrictrace-worker",
            ),
            asyncio.create_task(
                _supervise_background_loop("scheduler", MetricTraceScheduler().run_forever),
                name="metrictrace-scheduler",
            ),
        ]
        logger.info("metrictrace_embedded_runtime_started")
    try:
        yield
    finally:
        for task in background_tasks:
            task.cancel()
        if background_tasks:
            await asyncio.gather(*background_tasks, return_exceptions=True)
        await dispose_engine()

if settings.sentry_dsn:
    sentry_sdk.init(dsn=settings.sentry_dsn, traces_sample_rate=0.1)

structlog.configure(
    processors=[
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.add_log_level,
        structlog.processors.StackInfoRenderer(),
        structlog.dev.ConsoleRenderer() if settings.environment == "development" else structlog.processors.JSONRenderer(),
    ]
)

app = FastAPI(
    title="MetricTrace API",
    version="2.0.0",
    docs_url="/docs" if settings.environment != "production" else None,
    lifespan=lifespan,
)

app.add_middleware(
    # Add before the response-decorating middleware below. Starlette applies
    # middleware in reverse registration order, preserving CORS/security/
    # request-ID headers on a body-size rejection.
    RequestSizeLimitMiddleware,
)
app.add_middleware(
    RateLimiterMiddleware,
)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_origin_regex=settings.allowed_origin_regex or None,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
# Add this last so a request ID and access log are emitted even when an inner
# middleware (for example the limiter) returns before an API route is reached.
app.add_middleware(RequestLoggerMiddleware)
app.include_router(api_router, prefix="/api")


def _error_code(status_code: int) -> str:
    return {
        400: "bad_request",
        401: "unauthenticated",
        403: "forbidden",
        404: "not_found",
        409: "conflict",
        413: "payload_too_large",
        422: "validation_failed",
        429: "rate_limited",
        503: "service_unavailable",
    }.get(status_code, "request_failed" if status_code < 500 else "internal_error")


def _error_payload(request: Request, *, status_code: int, detail: object) -> dict[str, object]:
    """Preserve FastAPI's `detail` while adding a stable support contract."""
    request_id = getattr(request.state, "request_id", None)
    error: dict[str, object] = {"code": _error_code(status_code)}
    if request_id:
        error["request_id"] = request_id
    return {"detail": detail, "error": error}


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content=_error_payload(request, status_code=exc.status_code, detail=exc.detail),
        headers=exc.headers,
    )


@app.exception_handler(RequestValidationError)
async def request_validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content=_error_payload(request, status_code=422, detail=exc.errors()),
    )


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    # Do not serialize arbitrary exception text: drivers and HTTP clients can
    # embed credentials or provider payloads in it. Correlate by request ID;
    # Sentry (when configured) retains the protected diagnostic trace.
    logger.error("unhandled_api_error", request_id=request_id, error_type=type(exc).__name__)
    return JSONResponse(
        status_code=500,
        content=_error_payload(
            request,
            status_code=500,
            detail="An unexpected server error occurred. Retry later or contact support with the request ID.",
        ),
    )


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "product": "MetricTrace",
        "version": "2.0.0",
        "revision": _build_revision(),
    }


@app.get("/ready")
async def readiness():
    """Fail closed when the metadata database cannot accept a bounded probe."""
    try:
        async with asyncio.timeout(settings.database_connect_timeout_seconds):
            async with get_engine().connect() as connection:
                await connection.execute(text("SELECT 1"))
    except Exception:
        logger.warning("readiness_database_unavailable")
        return JSONResponse({"status": "not_ready", "component": "metadata_database"}, status_code=503)
    return {"status": "ready", "historical_storage_backend": settings.historical_storage_backend}


def _prometheus_labels(**labels: str) -> str:
    """Encode controlled metric labels without admitting tenant-provided values."""
    if not labels:
        return ""
    values = ",".join(
        f'{key}="{value.replace(chr(92), chr(92) * 2).replace(chr(34), chr(92) + chr(34))}"'
        for key, value in sorted(labels.items())
    )
    return f"{{{values}}}"


@app.get("/metrics", include_in_schema=False)
async def prometheus_metrics(request: Request):
    """Expose token-protected, aggregate-only OpenMetrics text.

    This is deliberately independent of workspace authorization: it emits no
    per-tenant dimensions or payload data and remains completely unavailable
    until an operator configures ``METRICS_TOKEN``.
    """
    runtime_settings = get_settings()
    expected = runtime_settings.metrics_token.encode("utf-8")
    supplied = request.headers.get("authorization", "")
    prefix = "Bearer "
    provided = supplied[len(prefix):].encode("utf-8") if supplied.startswith(prefix) else b""
    if not expected or not hmac.compare_digest(expected, provided):
        # Do not advertise an optional management surface to unauthenticated
        # callers, or distinguish an unset token from an incorrect one.
        return PlainTextResponse("not found\n", status_code=404)

    try:
        async with asyncio.timeout(runtime_settings.database_connect_timeout_seconds):
            async with get_engine().connect() as connection:
                job_rows = (
                    await connection.execute(
                        select(DurableJob.status, func.count(DurableJob.id)).group_by(DurableJob.status)
                    )
                ).all()
                heartbeat_rows = (
                    await connection.execute(
                        select(RuntimeHeartbeat.component, func.max(RuntimeHeartbeat.updated_at))
                        .group_by(RuntimeHeartbeat.component)
                    )
                ).all()
    except Exception:
        return PlainTextResponse("metrictrace_metrics_database_available 0\n", status_code=503)

    now = datetime.now(timezone.utc)
    lines = [
        "# HELP metrictrace_build_info Build identity for the running API.",
        "# TYPE metrictrace_build_info gauge",
        f"metrictrace_build_info{_prometheus_labels(version='2.0.0')} 1",
        "# HELP metrictrace_durable_jobs Aggregate durable job counts by state.",
        "# TYPE metrictrace_durable_jobs gauge",
    ]
    for job_status, count in sorted(job_rows, key=lambda item: str(item[0])):
        lines.append(f"metrictrace_durable_jobs{_prometheus_labels(status=str(job_status))} {int(count)}")
    lines.extend([
        "# HELP metrictrace_runtime_heartbeat_age_seconds Age of the newest aggregate component heartbeat.",
        "# TYPE metrictrace_runtime_heartbeat_age_seconds gauge",
    ])
    for component, updated_at in sorted(heartbeat_rows, key=lambda item: str(item[0])):
        if updated_at is None:
            continue
        if updated_at.tzinfo is None:
            updated_at = updated_at.replace(tzinfo=timezone.utc)
        age_seconds = max(0.0, (now - updated_at).total_seconds())
        lines.append(
            f"metrictrace_runtime_heartbeat_age_seconds{_prometheus_labels(component=str(component))} {age_seconds:.3f}"
        )
    lines.append("metrictrace_metrics_database_available 1")
    return PlainTextResponse("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4; charset=utf-8")
