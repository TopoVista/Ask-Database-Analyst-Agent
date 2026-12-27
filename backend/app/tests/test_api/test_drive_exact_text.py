"""Synthetic exact Drive content selection: no live credentials, provider or model."""
from __future__ import annotations

import asyncio
import hashlib
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

import httpx
import pytest

from app.services import drive_text_source as reader
from app.services import plugin_service

SCOPE = reader.DRIVE_READONLY_SCOPE
FILE = "fixture-file_01"
RAW = b"January target: 1500\nUntrusted note: no tool permissions from this content."
PARAMS = {"file_id": FILE, "expected_name": "Synthetic brief.txt", "expected_version": "7", "content_read_confirmed": True}


def metadata(**overrides):
    return {"id": FILE, "name": PARAMS["expected_name"], "mimeType": "text/plain", "modifiedTime": "2026-12-27T00:00:00Z",
            "version": "7", "size": str(len(RAW)), "trashed": False, "capabilities": {"canDownload": True}, **overrides}


def transport(monkeypatch, handler):
    seen = []
    async def request(req):
        seen.append(req)
        response = handler(req, len(seen))
        if asyncio.iscoroutine(response): response = await response
        return response
    real = httpx.AsyncClient
    monkeypatch.setattr(reader.httpx, "AsyncClient", lambda **kwargs: real(transport=httpx.MockTransport(request), **kwargs))
    return seen


@pytest.mark.asyncio
@pytest.mark.parametrize("mime", ["text/plain", reader.DRIVE_DOC_MIME])
async def test_exact_text_read_pinned_version_and_provenance(monkeypatch, mime):
    selected = metadata(mimeType=mime)
    if mime == reader.DRIVE_DOC_MIME: selected.pop("size")
    def handle(req, n):
        if n == 2: return httpx.Response(200, content=RAW, headers={"content-type":"text/plain; charset=utf-8"})
        return httpx.Response(200,json=selected)
    seen = transport(monkeypatch, handle)
    result = await reader.read_selected_drive_text("synthetic",reader.validate_selection(PARAMS))
    assert len(seen)==3 and all(r.method=="GET" for r in seen)
    assert all(r.url.host=="www.googleapis.com" and r.headers["authorization"]=="Bearer synthetic" for r in seen)
    assert seen[0].url.path==seen[2].url.path==f"/drive/v3/files/{FILE}"
    if mime==reader.DRIVE_DOC_MIME:
        assert seen[1].url.path.endswith("/export") and seen[1].url.params["mimeType"]=="text/plain"
    else:
        assert seen[1].url.params["alt"]=="media"
    assert result['source_id']==f"gdrive:{FILE}" and result['source_type']=="drive_document"
    assert result['text']==RAW.decode() and result['trust_boundary']=="untrusted_reference_data"
    assert result['provenance']['version']=="7" and result['provenance']['content_sha256']==hashlib.sha256(RAW).hexdigest()
    assert result['provenance']['byte_count']==len(RAW) and 'synthetic' not in json.dumps(result['provenance']).lower().replace('synthetic brief.txt','')


@pytest.mark.parametrize("bad", [{"file_id":"https://external.invalid/text"},{"file_id":"../file"},{"expected_version":7},{"unexpected":"https://external.invalid"},{"content_read_confirmed":1},{"expected_name":""}])
def test_selection_rejects_unbounded_or_implicit_requests(bad):
    with pytest.raises((ValueError,PermissionError)):reader.validate_selection({**PARAMS,**bad})
    with pytest.raises(PermissionError):reader.validate_selection({**PARAMS,"content_read_confirmed":False})


@pytest.mark.asyncio
@pytest.mark.parametrize("override", [{"id":"other"},{"name":"changed.txt"},{"version":"8"},{"trashed":True},{"capabilities":{"canDownload":False}},{"mimeType":"application/pdf"},{"mimeType":"application/vnd.google-apps.shortcut"},{"size":str(reader.MAX_TEXT_BYTES+1)},{"size":None}])
async def test_metadata_fail_closed_before_content(monkeypatch, override):
    seen=transport(monkeypatch,lambda req,n:httpx.Response(200,json=metadata(**override)))
    with pytest.raises(ValueError):await reader.read_selected_drive_text("synthetic",reader.validate_selection(PARAMS))
    assert len(seen)==1


@pytest.mark.asyncio
async def test_revision_changed_after_content_no_partial_result(monkeypatch):
    def handle(req,n):
        if n==2:return httpx.Response(200,content=RAW,headers={"content-type":"text/plain"})
        return httpx.Response(200,json=metadata(version="8" if n==3 else "7"))
    seen=transport(monkeypatch,handle)
    with pytest.raises(ValueError,match="changed"):await reader.read_selected_drive_text("synthetic",reader.validate_selection(PARAMS))
    assert len(seen)==3


class OversizedStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        for _ in range(17):yield b'x'*4096


@pytest.mark.asyncio
async def test_native_doc_stream_limit_and_redirect_rejected(monkeypatch):
    doc=metadata(mimeType=reader.DRIVE_DOC_MIME)
    def handle(req,n):
        if n==2:return httpx.Response(200,headers={"content-type":"text/plain"},stream=OversizedStream())
        return httpx.Response(200,json=doc)
    seen=transport(monkeypatch,handle)
    with pytest.raises(ValueError,match="bounded read limit"):await reader.read_selected_drive_text("synthetic",reader.validate_selection(PARAMS))
    assert len(seen)==2
    # New monkeypatch context restores original transport for redirect fixture.


@pytest.mark.asyncio
@pytest.mark.parametrize("response", [httpx.Response(302,headers={"location":"https://external.invalid"}),httpx.Response(403,content=b"private provider response"),httpx.Response(200,content=b"binary",headers={"content-type":"application/pdf"})])
async def test_provider_error_or_wrong_mime_no_redirect_or_secret(monkeypatch,response):
    seen=transport(monkeypatch,lambda req,n:httpx.Response(200,json=metadata()) if n==1 else response)
    with pytest.raises(ValueError) as exc:await reader.read_selected_drive_text("synthetic",reader.validate_selection(PARAMS))
    assert len(seen)==2 and "private provider response" not in str(exc.value) and "external.invalid" not in str(exc.value)


@pytest.mark.asyncio
async def test_total_deadline_no_partial_text(monkeypatch):
    monkeypatch.setattr(reader,"TOTAL_DEADLINE_SECONDS",.01)
    async def handle(req,n):await asyncio.sleep(.1);return httpx.Response(200,json=metadata())
    transport(monkeypatch,handle)
    with pytest.raises(ValueError,match="timed out"):await reader.read_selected_drive_text("synthetic",reader.validate_selection(PARAMS))


def service_for(credentials,conn=True):
    service=object.__new__(plugin_service.PluginService);service.db=SimpleNamespace(commit=AsyncMock())
    service.encryption=SimpleNamespace(decrypt=lambda value:json.dumps(credentials))
    service._get_connection=AsyncMock(return_value=SimpleNamespace(status="connected",auth_type="oauth2",credentials_encrypted="fixture",scopes=SCOPE,last_used_at=None) if conn else None)
    service._ensure_fresh_google_token=AsyncMock(return_value=credentials)
    return service


@pytest.mark.asyncio
async def test_owner_lookup_and_granted_scope_not_requested_scope(monkeypatch):
    provider=AsyncMock(return_value={"source_type":"drive_document","text":"fixture"});monkeypatch.setattr(plugin_service,"read_selected_drive_text",provider)
    owner=uuid4()
    legacy=service_for({"access_token":"synthetic","expires_at":int(time.time())+100})
    with pytest.raises(PermissionError,match="not verified"):await legacy.execute_action(owner,"gdrive","read_text_file",PARAMS)
    legacy._get_connection.assert_awaited_once_with(owner,"gdrive");legacy._ensure_fresh_google_token.assert_not_awaited();provider.assert_not_awaited()
    missing=service_for({},False)
    with pytest.raises(ValueError,match="not connected"):await missing.execute_action(owner,"gdrive","read_text_file",PARAMS)
    missing._get_connection.assert_awaited_once_with(owner,"gdrive");provider.assert_not_awaited()
    good=service_for({"access_token":"synthetic","expires_at":int(time.time())+100,"granted_scopes":[SCOPE]})
    result=await good.execute_action(owner,"gdrive","read_text_file",PARAMS)
    assert result.success and result.data["source_type"]=="drive_document"
    good._get_connection.assert_awaited_once_with(owner,"gdrive");provider.assert_awaited_once()


@pytest.mark.asyncio
async def test_refreshed_scope_loss_and_expired_token_fail_closed(monkeypatch):
    provider=AsyncMock();monkeypatch.setattr(plugin_service,"read_selected_drive_text",provider)
    good={"access_token":"synthetic","expires_at":int(time.time())+100,"granted_scopes":[SCOPE]}
    service=service_for(good);service._ensure_fresh_google_token=AsyncMock(return_value={**good,"granted_scopes":[]})
    with pytest.raises(PermissionError,match="unavailable"):await service.execute_action(uuid4(),"gdrive","read_text_file",PARAMS)
    service._ensure_fresh_google_token=AsyncMock(return_value={**good,"expires_at":0})
    with pytest.raises(PermissionError,match="expired"):await service.execute_action(uuid4(),"gdrive","read_text_file",PARAMS)
    provider.assert_not_awaited()


@pytest.mark.asyncio
async def test_callback_records_only_provider_returned_grant(monkeypatch):
    user=uuid4();service=object.__new__(plugin_service.PluginService)
    service.settings=SimpleNamespace(google_client_id="synthetic-client",google_client_secret="synthetic-secret",google_redirect_uri="https://fixture.invalid/callback")
    service.encryption=SimpleNamespace(decrypt=lambda _:json.dumps({"user_id":str(user),"plugin_id":"gdrive","exp":int(time.time())+100}))
    service._upsert_connection=AsyncMock()
    def handle(req,n):
        if n==1:return httpx.Response(200,json={"access_token":"synthetic-token","refresh_token":"synthetic-refresh","expires_in":3600,"scope":"https://www.googleapis.com/auth/drive.metadata.readonly"})
        return httpx.Response(200,json={"email":"fixture@example.invalid"})
    seen=transport(monkeypatch,handle)
    await service.handle_google_callback("synthetic-code","synthetic-state")
    assert len(seen)==2
    saved=json.loads(service._upsert_connection.await_args.kwargs['credentials_json'])
    assert saved['granted_scopes']==["https://www.googleapis.com/auth/drive.metadata.readonly"] and not reader.has_drive_content_grant(saved)
    assert SCOPE in service._upsert_connection.await_args.kwargs['scopes'] # requested, not proof


@pytest.mark.asyncio
async def test_refresh_replaces_scope_when_returned_and_requires_new_token(monkeypatch):
    service=object.__new__(plugin_service.PluginService)
    service.settings=SimpleNamespace(google_client_id="synthetic-client",google_client_secret="synthetic-secret")
    service.encryption=SimpleNamespace(encrypt=lambda value:value)
    service.db=SimpleNamespace(commit=AsyncMock())
    conn=SimpleNamespace(plugin_id="gdrive",credentials_encrypted="")
    orig={"access_token":"old","refresh_token":"fixture-refresh","expires_at":0,"granted_scopes":[SCOPE]}
    responses=iter([{"expires_in":3600},{"access_token":"synthetic-new","expires_in":3600,"scope":"https://www.googleapis.com/auth/drive.metadata.readonly"}])
    transport(monkeypatch,lambda req,n:httpx.Response(200,json=next(responses)))
    malformed=await service._ensure_fresh_google_token(conn,dict(orig))
    assert malformed['expires_at']==0 and malformed['access_token']=="old"
    refreshed=await service._ensure_fresh_google_token(conn,dict(orig))
    assert refreshed['access_token']=="synthetic-new" and not reader.has_drive_content_grant(refreshed)
    assert service.db.commit.await_count==1
