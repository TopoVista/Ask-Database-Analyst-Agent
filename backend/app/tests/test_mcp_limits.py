from __future__ import annotations

import pytest

from metrictrace_sdk.mcp_server import _limits


def test_mcp_local_limits_normalize_safe_values_and_cap_input_size():
    limits = _limits(20, "256 MiB", 2)
    assert limits.timeout_seconds == 20
    assert limits.memory_limit == "256MB"
    assert limits.threads == 2
    assert limits.max_input_bytes == 256 * 1024 * 1024


@pytest.mark.parametrize(
    ("timeout_seconds", "memory_limit", "threads"),
    [
        (0, "256MB", 1),
        (61, "256MB", 1),
        (20, "1GB", 1),
        (20, "256MB'; INSTALL evil; --", 1),
        (20, "256MB", 5),
    ],
)
def test_mcp_local_limits_reject_unbounded_or_unsafe_values(timeout_seconds, memory_limit, threads):
    with pytest.raises(ValueError):
        _limits(timeout_seconds, memory_limit, threads)
