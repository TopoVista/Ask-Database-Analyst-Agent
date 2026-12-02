from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

import structlog
import sentry_sdk
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api import api_router
from app.config import get_settings
from app.db_migrations import ensure_schema_current
from app.middleware.rate_limiter import RateLimiterMiddleware
from app.middleware.request_logger import RequestLoggerMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.models.database import dispose_engine, get_engine
from app.workers.metrictrace import MetricTraceWorker
from app.workers.scheduler import MetricTraceScheduler

settings = get_settings()
logger = structlog.get_logger(__name__)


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


@app.get("/health")
async def health():
    return {"status": "ok", "product": "MetricTrace", "version": "2.0.0"}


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

