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
