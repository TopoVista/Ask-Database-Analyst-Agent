"""MetricTrace replay-cell worker using durable queue ownership."""
from __future__ import annotations

import asyncio
from uuid import UUID

from app.models.database import get_sessionmaker
from app.models.metrictrace import MetricSource
from app.infrastructure.storage.durable_small import DurableSnapshotError
from app.services.job_queue import DurableJobQueue, StaleLeaseError
from app.services.metrictrace_service import MetricTraceService, IncidentDeliveryUnavailable
from app.workers.runner import Worker


class MetricTraceWorker(Worker):
    def __init__(self, worker_id: str = ""):
        super().__init__({}, worker_id)

    async def _heartbeat(self, job_id: UUID, fencing_token: int) -> None:
        """Renew independently, so source execution never retains queue locks."""
        while True:
            await asyncio.sleep(max(1, self.lease_seconds // 3))
            try:
                async with get_sessionmaker()() as db:
                    await DurableJobQueue(db, self.lease_seconds).renew(job_id, self.worker_id, fencing_token)
                    await db.commit()
            except StaleLeaseError:
                return

    async def run_once(self) -> bool:
        # Claim and commit in a short transaction. Long source queries and
        # DuckDB execution must never retain the PostgreSQL queue lock.
        async with get_sessionmaker()() as db:
            await MetricTraceService(db).record_runtime_heartbeat("worker", self.worker_id)
            queue = DurableJobQueue(db, self.lease_seconds)
            job = await queue.claim(self.worker_id)
            if not job:
                await db.commit()
                return False
            job_id, workspace_id, job_type, payload, fencing_token = job.id, job.workspace_id, job.job_type, dict(job.input_payload), job.fencing_token
            await db.commit()

        heartbeat = asyncio.create_task(self._heartbeat(job_id, fencing_token))
        primary_error = False
        try:
            async with get_sessionmaker()() as db:
                queue = DurableJobQueue(db, self.lease_seconds)
                try:
                    if job_type == "REPLAY_CELL_EXECUTION":
                        result = await MetricTraceService(db).execute_queued_cell(UUID(payload["cell_id"]), queue, self.worker_id, fencing_token)
                    elif job_type == "METRIC_OBSERVATION_EXECUTION":
                        result = await MetricTraceService(db).execute_scheduled_observation(
                            job_id,
                            UUID(payload["schedule_id"]),
                            UUID(payload["definition_id"]),
                            UUID(payload["dataset_version_id"]),
                            queue,
                            self.worker_id,
                            fencing_token,
                        )
                    elif job_type == "SNAPSHOT_CAPTURE":
                        version = await MetricTraceService(db).execute_postgres_capture(workspace_id, UUID(payload["source_id"]),
                            job_id=job_id,queue=queue,worker_id=self.worker_id,fencing_token=fencing_token,
                            expected_durable=payload.get("durable_small_store") is True)
                        result = {"dataset_version_id": str(version.id), "row_count": version.row_count, "byte_size": version.byte_size}
                        if version.storage_backend is not None:
                            result["storage_backend"] = version.storage_backend
                            result["manifest_sha256"] = version.content_hash
                    elif job_type == "INCIDENT_NOTIFICATION":
                        result = await MetricTraceService(db).execute_incident_notification(job_id, queue, self.worker_id, fencing_token)
                    else:
                        await queue.fail(job_id, self.worker_id, fencing_token, "permanent", f"Unsupported job type {job_type}")
                        await db.commit()
                        return True
                    await queue.succeed(job_id, self.worker_id, fencing_token, result)
                    await db.commit()
                except StaleLeaseError:
                    await db.rollback()
                except IncidentDeliveryUnavailable as exc:
                    try:
                        await queue.fail(job_id, self.worker_id, fencing_token, "permanent", str(exc))
                        await db.commit()
                    except StaleLeaseError:
                        # An ambiguous provider result can arrive after a new
                        # worker has reclaimed the lease. Preserve its outcome.
                        await db.rollback()
                except Exception as exc:
                    if job_type == "SNAPSHOT_CAPTURE" and (payload.get("durable_small_store") is True or isinstance(exc,DurableSnapshotError)):
                        # Roll back any partially reserved quota, inserted version
                        # or bytes before writing the authoritative failure.
                        await db.rollback()
                        await queue.fail(job_id,self.worker_id,fencing_token,"permanent","Small durable capture was not published.")
                        source=await db.get(MetricSource,UUID(payload["source_id"]))
                        if source and source.workspace_id==workspace_id and source.capture_config.get("durable_small_store") is True:
                            source.capture_status="failed"
                        await db.commit()
                    else:
                        await queue.fail(job_id,self.worker_id,fencing_token,"transient",str(exc))
                        await db.commit()
            return True
        except BaseException:
            primary_error = True
            raise
        finally:
            # Covers session creation, __aenter__, body and __aexit__. Gather
            # consumes task cancellation without swallowing cancellation of
            # the worker itself. Never replace the primary failure.
            heartbeat.cancel()
            outcome, = await asyncio.gather(heartbeat, return_exceptions=True)
            if isinstance(outcome, Exception) and not primary_error:
                raise outcome
