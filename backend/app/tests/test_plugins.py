"""API integration tests for /api/v1/plugins endpoints."""
from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_plugins_catalog_and_webhook_lifecycle(client):
    # 1. List all 6 standard chat plugins
    resp = await client.get("/api/v1/plugins")
    assert resp.status_code == 200
    plugins = resp.json()
    ids = {p["id"] for p in plugins}
    assert {"gmail", "gcalendar", "gsheets", "gdrive", "slack", "notion"} <= ids

    # 2. Connect Slack via incoming webhook URL
    connect_resp = await client.post(
        "/api/v1/plugins/slack/connect",
        json={
            "token": "https://hooks.slack.com/services/T00000/B00000/XXXXXXXX",
            "auth_type": "webhook",
            "account_label": "#incidents",
        },
    )
    assert connect_resp.status_code == 200
    connected = connect_resp.json()
    assert connected["connected"] is True
    assert connected["account_label"] == "#incidents"

    # 3. Verify list reflects connected state
    list_after = await client.get("/api/v1/plugins")
    assert list_after.status_code == 200
    slack_entry = next(p for p in list_after.json() if p["id"] == "slack")
    assert slack_entry["connected"] is True

    # 4. Disconnect Slack
    del_resp = await client.delete("/api/v1/plugins/slack")
    assert del_resp.status_code == 200
    assert del_resp.json()["disconnected"] is True

    # 5. Google OAuth start without configured client_id returns clear 503
    oauth_resp = await client.get("/api/v1/plugins/oauth/google/start?plugin_id=gmail")
    assert oauth_resp.status_code in {200, 503}
    if oauth_resp.status_code == 503:
        assert "workspace administrator" in oauth_resp.json()["detail"]

    # 6. OAuth-only integrations cannot be incorrectly stored as token
    # connections through the generic endpoint.
    invalid_token_connect = await client.post(
        "/api/v1/plugins/gmail/connect",
        json={"token": "not-an-oauth-access-token", "auth_type": "token"},
    )
    assert invalid_token_connect.status_code == 400
    assert "OAuth" in invalid_token_connect.json()["detail"]


@pytest.mark.asyncio
async def test_plugin_write_action_requires_explicit_confirmation(client):
    connect = await client.post(
        "/api/v1/plugins/slack/connect",
        json={
            "token": "https://hooks.slack.com/services/T00000/B00000/XXXXXXXX",
            "auth_type": "webhook",
        },
    )
    assert connect.status_code == 200

    action = await client.post(
        "/api/v1/plugins/slack/action",
        json={"action": "post_message", "params": {"text": "Do not send"}},
    )
    assert action.status_code == 409
    assert "Explicit confirmation" in action.json()["detail"]


@pytest.mark.asyncio
async def test_plugin_catalog_advertises_only_implemented_actions(client):
    response = await client.get("/api/v1/plugins")
    assert response.status_code == 200, response.text
    plugins = {plugin["id"]: plugin for plugin in response.json()}
    assert plugins["gmail"]["capabilities"] == ["search_emails"]
    assert plugins["gcalendar"]["capabilities"] == ["list_events"]
    assert plugins["notion"]["capabilities"] == ["search_pages"]
    assert "workspace administrator" in plugins["gmail"]["setup_hint"]
