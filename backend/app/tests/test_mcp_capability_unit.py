"""MCP host-level permission tests; all remote client methods mocked."""
import pytest
from metrictrace_sdk import mcp_server


@pytest.mark.asyncio
async def test_host_opt_in_and_per_action_confirmation_are_independent(monkeypatch):
    calls=[]
    class Fake:
        def capture_snapshot(self,*args):
            calls.append(args)
            return {"status":"synthetic"}
    monkeypatch.setattr(mcp_server,"_remote_client",lambda: Fake())
    args={"workspace_id":"w","source_id":"s","confirm":True}
    monkeypatch.delenv("METRICTRACE_ALLOW_REMOTE_WRITES",raising=False)
    server=mcp_server.build_server()
    await server.call_tool("capture_snapshot", args)
    assert calls==[]
    monkeypatch.setenv("METRICTRACE_ALLOW_REMOTE_WRITES","true")
    await server.call_tool("capture_snapshot", {**args,"confirm":False})
    assert calls==[]
    await server.call_tool("capture_snapshot", args)
    assert calls==[("w","s")]


def test_capability_status_reports_configuration_not_secrets(monkeypatch):
    monkeypatch.setenv("METRICTRACE_REMOTE_API_URL","https://example.invalid")
    monkeypatch.setenv("METRICTRACE_REMOTE_TOKEN","secret-token-synthetic")
    monkeypatch.setenv("METRICTRACE_ALLOWED_DATA_DIRS","/private/synthetic/path")
    monkeypatch.delenv("METRICTRACE_ALLOW_REMOTE_WRITES",raising=False)
    status=mcp_server.capability_status_payload()
    assert status["remote_configuration_present"] is True
    assert status["remote_authentication"]=="not_tested"
    assert status["remote_writes_host_enabled"] is False
    assert "secret-token-synthetic" not in str(status)
    assert "/private/synthetic/path" not in str(status)
