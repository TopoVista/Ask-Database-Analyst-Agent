"""Dependency-light deterministic tests for the embedded supervisor."""
import asyncio
import unittest
from app.workers.supervision import classify_failure, retry_delay, supervise_background_loop


class SupervisorTests(unittest.TestCase):
    def test_retry_caps_and_classification(self):
        self.assertEqual(classify_failure(ConnectionError("postgres://secret:pwd@host")), "connection_or_timeout")
        self.assertEqual(classify_failure(ValueError("secret")), "runtime_failure")
        self.assertEqual([retry_delay(i,"connection_or_timeout",0) for i in range(1,9)], [5,10,20,40,80,160,300,300])
        self.assertEqual(retry_delay(1000,"runtime_failure",1),60)
        self.assertEqual(retry_delay(2,"database_operation",1),12.5)

    def test_long_failed_probes_still_open_backoff_and_cancel(self):
        delays=[]; logs=[]; clock=[0]
        class Log:
            def warning(self,event,**kwargs): logs.append((event,kwargs))
        async def fail():
            clock[0]+=61  # probe failed after a full 61 synthetic seconds
            raise ConnectionError("postgres://SUPERSECRET:pwd@host")
        async def sleep(delay):
            delays.append(delay)
            clock[0]+=delay
            if len(delays)==5: raise asyncio.CancelledError
        async def test():
            with self.assertRaises(asyncio.CancelledError):
                await supervise_background_loop("worker",fail,Log(),sleep=sleep,jitter=lambda:0)
        asyncio.run(test())
        self.assertEqual(delays,[5,10,20,40,80])
        self.assertGreater(clock[0],305)
        self.assertEqual([entry[1]["state"] for entry in logs],["backoff","backoff","circuit_open","circuit_open","circuit_open"])
        self.assertNotIn("SUPERSECRET",str(logs))

    def test_verified_success_resets_streak_and_uses_idle_delay(self):
        delays=[]; logs=[]; attempts=[0]
        class Log:
            def warning(self,event,**kwargs): logs.append(kwargs)
        async def run():
            attempts[0]+=1
            if attempts[0]==3: return False  # a healthy, committed idle poll
            if attempts[0]==5: raise asyncio.CancelledError
            raise RuntimeError("secret")
        async def sleep(delay): delays.append(delay)
        async def test():
            with self.assertRaises(asyncio.CancelledError):
                await supervise_background_loop("worker",run,Log(),success_delay=lambda claimed:0 if claimed else 0.5,sleep=sleep,jitter=lambda:0)
        asyncio.run(test())
        self.assertEqual(delays,[5,10,0.5,5])
        self.assertEqual([entry["attempt"] for entry in logs],[1,2,1])
        self.assertNotIn("secret",str(logs))

    def test_successful_scheduler_poll_respects_configured_delay(self):
        delays=[]; logs=[]
        class Log:
            def warning(self,event,**kwargs): logs.append(kwargs)
        async def run(): return 0
        async def sleep(delay):
            delays.append(delay)
            raise asyncio.CancelledError
        async def test():
            with self.assertRaises(asyncio.CancelledError):
                await supervise_background_loop("scheduler",run,Log(),success_delay=lambda _:15,sleep=sleep,jitter=lambda:0)
        asyncio.run(test())
        self.assertEqual(delays,[15])
        self.assertEqual(logs,[])
