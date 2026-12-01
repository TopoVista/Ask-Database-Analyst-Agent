"""Lifecycle coverage for the single-service durable job runtime."""

from __future__ import annotations

import asyncio

import pytest

from app.main import lifespan


@pytest.mark.asyncio
async def test_lifespan_starts_and_stops_embedded_queue_loops(monkeypatch):
    started: list[str] = []
    stopped: list[str] = []

    async def migration() -> None:
        return None

    async def loop(name: str) -> None:
        started.append(name)
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            stopped.append(name)
            raise

    class Worker:
        async def run_forever(self) -> None:
            await loop("worker")

    class Scheduler:
        async def run_forever(self) -> None:
            await loop("scheduler")

    async def dispose() -> None:
        return None

    monkeypatch.setattr("app.main.ensure_schema_current", migration)
    monkeypatch.setattr("app.main.MetricTraceWorker", Worker)
    monkeypatch.setattr("app.main.MetricTraceScheduler", Scheduler)
    monkeypatch.setattr("app.main.dispose_engine", dispose)
    monkeypatch.setattr("app.main.settings.metrictrace_embedded_worker_enabled", True)

    async with lifespan(None):
        await asyncio.sleep(0)

    assert set(started) == {"worker", "scheduler"}
    assert set(stopped) == {"worker", "scheduler"}
