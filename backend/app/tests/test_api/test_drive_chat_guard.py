from types import SimpleNamespace
from unittest.mock import AsyncMock
import json
import pytest

from app.services.chat_capability_router import classify_drive_chat_intent


@pytest.mark.parametrize("prompt,expected", [
    ("What files are in my Google Drive?", "list"),
    ("What are the files in my Google Drive?", "list"),
    ("Please show me Google Drive files, please.", "list"),
    ("Which files do I have in Drive?", "list"),
    ("List all files on our Drive", "list"),
    ("What's in my Drive?", "list"),
    ("Find the Q4 budget document in Google Drive", "unsupported"),
    ('Find Google Drive files named "Q4 Budget"', {"kind": "search", "term": "Q4 Budget"}),
    ("Please search my Drive for \"John's 2026\", please.", {"kind": "search", "term": "John's 2026"}),
    ('Find "Sales" in my Google Drive', {"kind":"search","term":"Sales"}),
    ('Find Google Drive files starting with "Budget"', {"kind":"search","term":"Budget"}),
    ('Find Google Drive files named "Q4" and email them', "unsupported"),
    ('Find Google Drive files named ""', "unsupported"),
    ('Find Google Drive files named "' + 'x' * 61 + '"', "unsupported"),
    ('Search my Drive for "\\secret"', "unsupported"),
    ('Find Google Drive files named "..."', "unsupported"),
    ("List my Google Drive files and email them", "unsupported"),
    ("Summarize Google Drive PDF contents", "unsupported"),
    ("What is the revenue in my Drive?", "unsupported"),
    ("Delete files from my Drive", "unsupported"),
    ("Which revenue drivers explain margin?", None),
    ("Analyze the sales table by region", None),
    ("How did Google Drive revenue grow?", None),
    ("Summarize yesterday’s SQL report", None),
])
def test_explicit_drive_intents(prompt, expected):
    assert classify_drive_chat_intent(prompt) == expected


def events(response):
    return [json.loads(line.removeprefix("data: ")) for line in response.text.splitlines() if line.startswith("data: ")]


@pytest.mark.asyncio
@pytest.mark.parametrize("enabled,connected,successful,prompt,expected,expected_list,expected_action", [
    ([], True, True, "List my Google Drive files", "off for this chat", 0, 0),
    (["gmail"], True, True, "List my Drive files", "off for this chat", 0, 0),
    (["gdrive"], True, True, "Read the budget PDF in Google Drive", "not file contents", 0, 0),
    (["gdrive"], False, True, "List my Google Drive files", "not connected", 1, 0),
    (["gdrive", "slack"], True, True, "What files are in my Google Drive?", "Budget.csv", 1, 1),
    (["gdrive"], True, False, "List my Google Drive files", "could not return", 1, 1),
    (["gdrive"], True, True, 'Find Google Drive files named "Budget"', 'name prefix "Budget"', 1, 1),
    (["gdrive"], True, True, 'Find Google Drive files named "Budget" and email them', "not file contents", 0, 0),
    ([], True, True, 'Find Google Drive files named "Budget"', "off for this chat", 0, 0),
])
async def test_drive_branch_never_uses_sql_or_unrelated_plugins(client, monkeypatch, enabled, connected, successful, prompt, expected, expected_list, expected_action):
    from app.api.v1 import queries
    # No real database connection, provider or SQL engine used. Auth fixture uses local SQLite.
    list_mock = AsyncMock(return_value=[SimpleNamespace(id="gdrive", connected=connected, capabilities=["search_files"])])
    execute_mock = AsyncMock(return_value=SimpleNamespace(success=True, plugin_id="gdrive", action="search_files", items=[{"name":"Budget.csv","webViewLink":"https://private.invalid"}]))
    if not successful:
        execute_mock.side_effect = RuntimeError("provider secret must not leak")
    monkeypatch.setattr(queries.PluginService, "list_plugins", list_mock)
    monkeypatch.setattr(queries.PluginService, "execute_action", execute_mock)
    connection_mock = AsyncMock(side_effect=AssertionError("No SQL connection lookup permitted"))
    fetch_mock = AsyncMock(side_effect=AssertionError("No generic connector context permitted"))
    monkeypatch.setattr(queries.ConnectionService, "get_decrypted_connection_string", connection_mock)
    monkeypatch.setattr(queries.PluginService, "fetch_chat_context", fetch_mock)
    monkeypatch.setattr(queries, "AgentPipeline", lambda: pytest.fail("No SQL pipeline permitted"))
    response = await client.post("/api/v1/queries/run", json={"question":prompt,"connection_id":"not-a-db-id","enabled_plugins":enabled})
    assert response.status_code == 200
    ev = events(response)
    assert [e["type"] for e in ev] == ["insight_token", "done"]
    assert expected in ev[0]["data"]["token"]
    assert "SQL were queried" in ev[0]["data"]["token"] or "SQL was queried" in ev[0]["data"]["token"]
    assert "provider secret" not in response.text and "private.invalid" not in response.text
    assert list_mock.await_count == expected_list
    assert execute_mock.await_count == expected_action
    connection_mock.assert_not_awaited()
    fetch_mock.assert_not_awaited()
    if expected_action:
        _user, plugin_id, action, params = execute_mock.await_args.args
        assert (plugin_id, action, params) == ("gdrive","search_files", {"query":"Budget" if 'named "Budget"' in prompt else "","max_results":5})


@pytest.mark.asyncio
async def test_drive_provider_search_escapes_filename_literal(monkeypatch):
    import httpx
    from app.services import plugin_service

    seen = []
    def handle(request):
        seen.append(request)
        return httpx.Response(200, json={"files": [{"name": "John's Budget.csv"}]})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(plugin_service.httpx, "AsyncClient", lambda **kwargs: real_client(transport=httpx.MockTransport(handle), **kwargs))
    # No database, OAuth credentials or network used by this isolated HTTP fixture.
    service = object.__new__(plugin_service.PluginService)
    result = await service._run_drive_action("synthetic", "search_files", {"query":"John's Budget", "max_results": 5})
    assert len(seen) == 1
    assert seen[0].url.params["q"] == r"trashed=false and name contains 'John\'s Budget'"
    assert seen[0].url.params["pageSize"] == "5"
    assert result.items == [{"name": "John's Budget.csv"}]
