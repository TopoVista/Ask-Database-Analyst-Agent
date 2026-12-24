"""Execute the actual worker source with injected durable-session boundaries.

No external database is touched. The fake sessions model claim commit,
second-session acquisition failure and worker cancellation.
"""
import asyncio
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4


def load_worker(get_sessionmaker,counters):
    db_module=types.ModuleType("app.models.database")
    db_module.get_sessionmaker=get_sessionmaker
    queue_module=types.ModuleType("app.services.job_queue")
    service_module=types.ModuleType("app.services.metrictrace_service")
    runner_module=types.ModuleType("app.workers.runner")
    job=types.SimpleNamespace(id=uuid4(),workspace_id=uuid4(),job_type="UNKNOWN",input_payload={},fencing_token=1)
    class Queue:
        def __init__(self,db,lease): pass
        async def claim(self,worker):
            counters["claim"]+=1
            return job
        async def fail(self,*args):
            counters["fail"]+=1
    class Service:
        def __init__(self,db): pass
        async def record_runtime_heartbeat(self,*args): counters["heartbeat"]+=1
    class Worker:
        def __init__(self,handlers,worker_id): self.worker_id=worker_id;self.lease_seconds=9
    queue_module.DurableJobQueue=Queue
    queue_module.StaleLeaseError=type("StaleLeaseError",(Exception,),{})
    service_module.MetricTraceService=Service
    service_module.IncidentDeliveryUnavailable=type("IncidentDeliveryUnavailable",(Exception,),{})
    runner_module.Worker=Worker
    modules={m.__name__:m for m in (db_module,queue_module,service_module,runner_module)}
    path=Path(__file__).resolve().parents[1]/"workers"/"metrictrace.py"
    spec=importlib.util.spec_from_file_location("metrictrace_worker_cleanup_test",path)
    module=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,modules):
        spec.loader.exec_module(module)
    return module.MetricTraceWorker


class HeartbeatCleanupTests(unittest.TestCase):
    def check_case(self,mode):
        async def run():
            counters={"claim":0,"heartbeat":0,"commit":0,"fail":0}
            created=[0]; started=asyncio.Event(); cleaned=asyncio.Event(); entered=asyncio.Event()
            class Session:
                def __init__(self,index): self.index=index
                async def __aenter__(self):
                    if self.index==2:
                        entered.set()
                        await started.wait()
                        if mode in ("enter_error","secondary_error"): raise ConnectionError("primary session failure")
                        if mode=="parent_cancel": await asyncio.Event().wait()
                    return self
                async def __aexit__(self,*args): return False
                async def commit(self): counters["commit"]+=1
            def sessionmaker():
                def make():
                    created[0]+=1
                    if mode=="factory_error" and created[0]==2: raise ConnectionError("primary factory failure")
                    return Session(created[0])
                return make
            cls=load_worker(sessionmaker,counters)
            worker=cls("test")
            async def heartbeat(job,token):
                started.set()
                try:
                    if mode=="secondary_error": raise RuntimeError("secondary heartbeat failure")
                    await asyncio.Event().wait()
                finally:
                    cleaned.set()
            worker._heartbeat=heartbeat
            before=set(asyncio.all_tasks())
            if mode=="parent_cancel":
                task=asyncio.create_task(worker.run_once())
                await entered.wait();await started.wait();task.cancel()
                with self.assertRaises(asyncio.CancelledError): await task
            elif mode=="success":
                self.assertTrue(await worker.run_once())
                self.assertEqual(counters["commit"],2)
                self.assertEqual(counters["fail"],1)
            else:
                with self.assertRaisesRegex(ConnectionError,"primary"):
                    await worker.run_once()
            await asyncio.sleep(0)
            self.assertEqual(set(asyncio.all_tasks()),before,"no orphan renewal task")
            self.assertEqual(counters["heartbeat"],1,"only actual committed claim heartbeat; no synthetic renewal")
            self.assertEqual(counters["claim"],1)
            if mode!="success": self.assertEqual(counters["commit"],1)
            if mode!="factory_error": self.assertTrue(cleaned.is_set())
        asyncio.run(run())

    def test_session_enter_failure_cancels_renewal(self): self.check_case("enter_error")
    def test_secondary_renewal_error_does_not_mask_primary(self): self.check_case("secondary_error")
    def test_session_factory_error_no_orphan(self): self.check_case("factory_error")
    def test_parent_cancel_cleans_renewal_and_propagates(self): self.check_case("parent_cancel")
    def test_successful_claim_releases_renewal(self): self.check_case("success")
