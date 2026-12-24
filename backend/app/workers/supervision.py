"""Bounded embedded worker/scheduler retry policy; no tenant or error text in logs."""
from __future__ import annotations

import asyncio
import random
from collections.abc import Awaitable, Callable

# Class/module names are used only for classification, never emitted directly.
_DB_TYPES={"OperationalError","InterfaceError","DBAPIError","DatabaseError","PostgresConnectionError","ConnectionDoesNotExistError","CannotConnectNowError","ConnectionFailureError","TooManyConnectionsError"}


def classify_failure(error: BaseException) -> str:
    if isinstance(error, (TimeoutError, ConnectionError)):
        return "connection_or_timeout"
    for cls in type(error).__mro__:
        if cls.__name__ in _DB_TYPES and cls.__module__.split(".")[0] in {"sqlalchemy","asyncpg","psycopg","psycopg2","sqlite3"}:
            return "database_operation"
    return "runtime_failure"


def retry_delay(attempt: int, category: str, jitter: float) -> float:
    """At most one half-open retry per cap interval, jittered 0–25%."""
    cap = 300 if category in {"connection_or_timeout","database_operation"} else 60
    base=min(cap, 5 * 2 ** min(max(attempt-1,0),8))
    return min(cap,base*(1+max(0,min(jitter,1))*0.25))


async def supervise_background_loop(
    name: str, run_once: Callable[[],Awaitable[object]], logger,
    *, success_delay: Callable[[object],float] = lambda _: 0, sleep=asyncio.sleep, jitter=random.random,
) -> None:
    """Retry after bounded exponential backoff. A DB outage never spins at 5s.
    Keep existing cancellation semantics and durable heartbeat truth; no ping
    or artificial heartbeat is written while the circuit is open.
    """
    attempt=0
    while True:
        try:
            # The embedded worker/scheduler commit their heartbeat and
            # queue transaction before run_once returns. A successful idle
            # poll is progress too; elapsed time alone never resets retries.
            result=await run_once()
        except asyncio.CancelledError:
            raise
        except Exception as error:
            category=classify_failure(error)
            attempt=min(attempt+1,1024)
            delay=retry_delay(attempt, category, jitter())
            logger.warning("metrictrace_background_loop_failed", loop=name, category=category,
                           attempt=attempt, retry_seconds=round(delay,3),
                           state="circuit_open" if attempt>=3 and category in {"database_operation","connection_or_timeout"} else "backoff")
            await sleep(delay)
        else:
            attempt=0
            # Always yield, even after a claimed job. No synthetic heartbeat.
            await sleep(max(0,success_delay(result)))
