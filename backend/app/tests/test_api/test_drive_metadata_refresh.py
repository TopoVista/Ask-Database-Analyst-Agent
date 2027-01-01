"""Synthetic Drive metadata OAuth renewal; no real credentials or network."""
from __future__ import annotations

import json
import time
from urllib.parse import parse_qs

import httpx
import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models.database import get_sessionmaker
from app.models.plugin import PluginConnection
from app.models.user import User
from app.services.encryption_service import EncryptionService
from app.services.drive_text_source import DRIVE_READONLY_SCOPE


async def seed_drive(client, monkeypatch, *, expires_at, refresh_token="synthetic-refresh"):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "synthetic-client")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "synthetic-client-secret")
    get_settings.cache_clear()
    assert (await client.get("/api/v1/plugins")).status_code == 200
    credentials = {
        "access_token": "synthetic-old",
        "refresh_token": refresh_token,
        "expires_at": expires_at,
        "granted_scopes": [DRIVE_READONLY_SCOPE],
    }
    async with get_sessionmaker()() as db:
        user = (await db.execute(select(User))).scalars().one()
        db.add(PluginConnection(
            user_id=user.id, plugin_id="gdrive", status="connected",
            auth_type="oauth2", account_label="Synthetic user",
            credentials_encrypted=EncryptionService().encrypt(json.dumps(credentials)),
            scopes=DRIVE_READONLY_SCOPE,
        ))
        await db.commit()


async def search(client):
    return await client.post("/api/v1/plugins/gdrive/action", json={
        "action": "search_files", "params": {"query": "qa-", "max_results": 6},
    })


async def stored_drive():
    async with get_sessionmaker()() as db:
        record = (await db.execute(select(PluginConnection))).scalars().one()
        return record.status, json.loads(EncryptionService().decrypt(record.credentials_encrypted)), record.last_used_at


def provider(monkeypatch, *, metadata_statuses, refresh_status=200, refresh_payload=None):
    events = []
    original = httpx.AsyncClient
    statuses = iter(metadata_statuses)

    def handle(req):
        if req.url.host == "oauth2.googleapis.com":
            events.append(("refresh", req.method))
            assert req.url.path == "/token" and req.method == "POST"
            form = parse_qs(req.content.decode())
            assert form["grant_type"] == ["refresh_token"]
            assert form["refresh_token"] == ["synthetic-refresh"]
            assert "scope" not in form  # Never request broader scopes during refresh.
            return httpx.Response(refresh_status, json=refresh_payload if refresh_payload is not None else {
                "access_token": "synthetic-new", "expires_in": 3600, "refresh_token": "synthetic-rotated",
                "scope": "https://www.googleapis.com/auth/drive.metadata.readonly",
            })
        assert req.url.host == "www.googleapis.com"
        assert req.url.path == "/drive/v3/files" and req.method == "GET"
        assert req.url.params.get("q") == "trashed=false and name contains 'qa-'"
        assert req.url.params.get("pageSize") == "6"
        events.append(("metadata", req.headers["authorization"]))
        status = next(statuses)
        return httpx.Response(status, json={"files": [{"id": "qa-synthetic", "name": "qa-file.txt"}]}
                              if status == 200 else {"error": "synthetic-provider-secret", "url": "https://secret.example/"})

    monkeypatch.setattr("app.services.plugin_service.httpx.AsyncClient",
                        lambda **kwargs: original(transport=httpx.MockTransport(handle), **kwargs))
    return events


@pytest.mark.asyncio
async def test_expiry_refreshes_before_metadata_and_persists_provider_grant(client, monkeypatch):
    await seed_drive(client, monkeypatch, expires_at=int(time.time()) + 10)
    events = provider(monkeypatch, metadata_statuses=[200])
    response = await search(client)
    assert response.status_code == 200, response.text
    assert response.json()["items"] == [{"id": "qa-synthetic", "name": "qa-file.txt"}]
    assert events == [("refresh", "POST"), ("metadata", "Bearer synthetic-new")]
    status, creds, used = await stored_drive()
    assert status == "connected" and used is not None
    assert creds["refresh_token"] == "synthetic-rotated"
    assert creds["granted_scopes"] == ["https://www.googleapis.com/auth/drive.metadata.readonly"]
    assert "access_token" not in response.text


@pytest.mark.asyncio
async def test_unexpired_token_401_refreshes_and_retries_metadata_exactly_once(client, monkeypatch):
    await seed_drive(client, monkeypatch, expires_at=int(time.time()) + 3600)
    events = provider(monkeypatch, metadata_statuses=[401, 200])
    response = await search(client)
    assert response.status_code == 200, response.text
    assert events == [("metadata", "Bearer synthetic-old"), ("refresh", "POST"), ("metadata", "Bearer synthetic-new")]
    status, creds, _ = await stored_drive()
    assert status == "connected" and creds["access_token"] == "synthetic-new"


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["invalid_grant", "second_401", "missing_refresh"])
async def test_terminal_auth_failure_requires_reconnect_without_raw_provider_error(client, monkeypatch, failure):
    await seed_drive(client, monkeypatch, expires_at=int(time.time()) + 3600,
                     refresh_token="" if failure == "missing_refresh" else "synthetic-refresh")
    events = provider(monkeypatch, metadata_statuses=[401, 401] if failure == "second_401" else [401],
        refresh_status=400 if failure == "invalid_grant" else 200,
        refresh_payload={"error": "invalid_grant", "error_description": "synthetic-provider-secret"}
        if failure == "invalid_grant" else None)
    response = await search(client)
    assert response.status_code == 409, response.text
    assert "Reconnect Google Drive" in response.json()["detail"]
    assert "synthetic-provider-secret" not in response.text and "https://" not in response.text
    expected = [("metadata", "Bearer synthetic-old")]
    if failure != "missing_refresh":
        expected.append(("refresh", "POST"))
    if failure == "second_401":
        expected.append(("metadata", "Bearer synthetic-new"))
    assert events == expected
    status, _, used = await stored_drive()
    assert status == "reconnect_required" and used is None
    catalog = (await client.get("/api/v1/plugins")).json()
    drive = next(plugin for plugin in catalog if plugin["id"] == "gdrive")
    assert drive["connected"] is False and drive["status"] == "reconnect_required"
    assert "read_text_file" not in drive["capabilities"]
    assert (await search(client)).status_code == 409
    assert events == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [403, 429, 503])
async def test_non_401_metadata_failure_never_refreshes_or_replays(client, monkeypatch, status):
    await seed_drive(client, monkeypatch, expires_at=int(time.time()) + 3600)
    events = provider(monkeypatch, metadata_statuses=[status])
    response = await search(client)
    assert response.status_code == 502
    assert "synthetic-provider-secret" not in response.text and "https://" not in response.text
    assert events == [("metadata", "Bearer synthetic-old")]
    assert (await stored_drive())[0] == "connected"  # not evidence of revoked grant


@pytest.mark.asyncio
async def test_transient_refresh_failure_stops_before_metadata_and_does_not_revoke(client, monkeypatch):
    await seed_drive(client, monkeypatch, expires_at=0)
    events = provider(monkeypatch, metadata_statuses=[], refresh_status=503)
    response = await search(client)
    assert response.status_code == 502
    assert "https://" not in response.text
    assert events == [("refresh", "POST")]
    status, creds, used = await stored_drive()
    assert status == "connected" and creds["access_token"] == "synthetic-old" and used is None


@pytest.mark.asyncio
async def test_catalog_marks_expired_nonrefreshable_credentials_unknown_without_network(client, monkeypatch):
    await seed_drive(client, monkeypatch, expires_at=0, refresh_token="")
    events = provider(monkeypatch, metadata_statuses=[])
    catalog = (await client.get("/api/v1/plugins")).json()
    drive = next(plugin for plugin in catalog if plugin["id"] == "gdrive")
    assert drive["connected"] is False and drive["status"] == "reconnect_required"
    assert events == []
    assert (await search(client)).status_code == 409
    assert events == []
    assert (await stored_drive())[0] == "reconnect_required"


@pytest.mark.asyncio
async def test_malformed_refresh_cannot_replace_or_extend_expired_credentials(client, monkeypatch):
    await seed_drive(client, monkeypatch, expires_at=0)
    events = provider(monkeypatch, metadata_statuses=[], refresh_payload={
        "expires_in": 3600, "scope": DRIVE_READONLY_SCOPE,
    })
    response = await search(client)
    assert response.status_code == 502
    assert events == [("refresh", "POST")]
    _, creds, used = await stored_drive()
    assert creds["expires_at"] == 0 and creds["access_token"] == "synthetic-old" and used is None


@pytest.mark.asyncio
@pytest.mark.parametrize("stale_change", ["invalidate", "replace"])
async def test_stale_metadata_update_cannot_overwrite_reconnected_grant(client, monkeypatch, stale_change):
    from app.services.plugin_service import PluginService

    await seed_drive(client, monkeypatch, expires_at=0)
    async with get_sessionmaker()() as db:
        conn = (await db.execute(select(PluginConnection))).scalars().one()
        old_ciphertext = conn.credentials_encrypted
        # Simulate another OAuth callback winning before the old request
        # attempts to persist its failure. No provider call is involved.
        reconnected = {"access_token": "synthetic-reconnected", "refresh_token": "synthetic-new-refresh",
                       "expires_at": int(time.time()) + 3600, "granted_scopes": [DRIVE_READONLY_SCOPE]}
        conn.credentials_encrypted = EncryptionService().encrypt(json.dumps(reconnected))
        await db.commit()
        with pytest.raises(RuntimeError, match="authorization changed"):
            changes = (
                {"status": "reconnect_required"} if stale_change == "invalidate"
                else {"credentials_encrypted": EncryptionService().encrypt(json.dumps({"access_token": "stale-refresh"}))}
            )
            await PluginService(db)._drive_metadata_update(conn, old_ciphertext, **changes)
    status, creds, _ = await stored_drive()
    assert status == "connected" and creds["access_token"] == "synthetic-reconnected"


@pytest.mark.asyncio
async def test_proactively_refreshed_token_401_does_not_refresh_or_retry_again(client, monkeypatch):
    await seed_drive(client, monkeypatch, expires_at=0)
    events = provider(monkeypatch, metadata_statuses=[401])
    response = await search(client)
    assert response.status_code == 409, response.text
    assert "Reconnect Google Drive" in response.json()["detail"]
    assert events == [("refresh", "POST"), ("metadata", "Bearer synthetic-new")]
    status, creds, used = await stored_drive()
    assert status == "reconnect_required" and used is None
    assert creds["access_token"] == "synthetic-new"


@pytest.mark.asyncio
@pytest.mark.parametrize("expiry_field", [
    {}, {"expires_in": None}, {"expires_in": False}, {"expires_in": 0},
    {"expires_in": 60}, {"expires_in": 86401}, {"expires_in": 3600.0},
    {"expires_in": "3600"},
])
async def test_provider_must_return_valid_token_lifetime_before_metadata(client, monkeypatch, expiry_field):
    await seed_drive(client, monkeypatch, expires_at=0)
    events = provider(monkeypatch, metadata_statuses=[], refresh_payload={
        "access_token": "synthetic-new", **expiry_field,
    })
    response = await search(client)
    assert response.status_code == 502
    assert "synthetic-new" not in response.text and "https://" not in response.text
    assert events == [("refresh", "POST")]
    status, creds, used = await stored_drive()
    assert status == "connected" and creds["expires_at"] == 0
    assert creds["access_token"] == "synthetic-old" and used is None
