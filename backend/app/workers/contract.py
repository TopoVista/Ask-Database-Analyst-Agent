"""Shared semantic contract of the API and isolated worker service.

Bump when deterministic extraction or specialist semantics, response identity,
or health capability compatibility changes. Deploy compatible workers first;
older API versions ignore this additive metadata, newer API falls back locally
rather than send payloads to workers without the expected contract.
"""

WORKER_CONTRACT_VERSION = "metrictrace-worker-2026-12-v1"
