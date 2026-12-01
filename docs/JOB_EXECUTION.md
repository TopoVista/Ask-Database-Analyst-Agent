# Durable job execution

`durable_jobs` stores independently claimable work with a workspace scope,
idempotency key, priority, retry state, lease owner, expiry, heartbeat and
monotonic fencing token.

```text
API enqueue → QUEUED
worker claim (FOR UPDATE SKIP LOCKED on PostgreSQL) → RUNNING + token N
worker publishes only when owner/token/lease still match → SUCCEEDED
lease expires → another worker claim → RUNNING + token N+1
old worker publish → rejected as stale
```

Claims are short metadata transactions; no long execution runs while a claim
transaction is open. The worker loop is in `app/workers/runner.py`.

The supported Render free-tier blueprint enables
`METRICTRACE_EMBEDDED_WORKER_ENABLED=true`, starting the worker and scheduler
as bounded background tasks in the single API process. This is the deployment
mode for MetricTrace's one-service architecture. Larger installations can
disable that setting and run `python -m app.workers` plus
`python -m app.workers.scheduler` as independent processes.

## Guarantees and limits

- At-least-once delivery with idempotent enqueue keys.
- A stale worker cannot use its old lease token to publish through the queue.
- Retryable categories use bounded exponential backoff with jitter.
- Replay Lab cells, PostgreSQL snapshot captures, and scheduled metric
  observations are dispatched through this queue. Their status remains durable
  across HTTP requests and worker restarts.
