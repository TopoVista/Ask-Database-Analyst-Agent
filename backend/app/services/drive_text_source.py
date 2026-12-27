"""Bounded exact-file Google Drive reader; no model, URL input or automatic search.

Only a user-authorized selection of an exact metadata version may produce text.
The caller must treat the returned document as untrusted reference evidence.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import datetime, timezone
from typing import Annotated, Any

import httpx
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StringConstraints, ValidationError

DRIVE_READONLY_SCOPE = "https://www.googleapis.com/auth/drive.readonly"
DRIVE_FILES = "https://www.googleapis.com/drive/v3/files"
DRIVE_DOC_MIME = "application/vnd.google-apps.document"
METADATA_FIELDS = "id,name,mimeType,modifiedTime,version,size,trashed,capabilities(canDownload)"
MAX_METADATA_BYTES = 16 * 1024
MAX_TEXT_BYTES = 64 * 1024
MAX_TEXT_CHARS = 24_000
TOTAL_DEADLINE_SECONDS = 8.0


class DriveTextSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    file_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,200}$")]
    expected_name: str = Field(min_length=1, max_length=255)
    expected_version: Annotated[str, StringConstraints(pattern=r"^[0-9]{1,24}$")]
    content_read_confirmed: StrictBool


def validate_selection(params: dict[str, Any]) -> DriveTextSelection:
    try:
        selection = DriveTextSelection.model_validate(params)
    except ValidationError:
        raise ValueError("Select one exact Google Drive file ID, name and version before reading.") from None
    if any(ord(c)<32 for c in selection.expected_name):
        raise ValueError("Selected Drive file name contains unsupported control characters.")
    if selection.content_read_confirmed is not True:
        raise PermissionError("Explicit confirmation is required before reading selected Drive file contents.")
    return selection


def granted_scopes(value: Any) -> list[str]:
    """Only provider-returned scope strings count as a grant receipt."""
    if not isinstance(value, str) or len(value) > 8192:
        return []
    return sorted(set(value.split()))


def has_drive_content_grant(creds: dict[str, Any]) -> bool:
    scopes = creds.get("granted_scopes")
    return isinstance(scopes, list) and DRIVE_READONLY_SCOPE in scopes


async def _read_bounded(client: httpx.AsyncClient, url: str, *, headers: dict[str, str],
                        params: dict[str, str], limit: int, mime: str) -> bytes:
    async with client.stream("GET", url, headers=headers, params=params) as response:
        # Never follow redirects or consume a provider's error response body.
        if response.status_code != 200:
            raise ValueError("Google Drive could not return the selected file or its metadata.")
        if response.headers.get("content-encoding", "identity").lower() not in {"", "identity"}:
            raise ValueError("Google Drive returned an unsupported compressed response.")
        actual = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
        allowed = {mime, "application/octet-stream"} if mime == "text/plain" else {mime}
        if actual not in allowed:
            raise ValueError("Google Drive returned an unsupported content type.")
        declared = response.headers.get("content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > limit):
            raise ValueError("Selected Drive response exceeds the bounded read limit.")
        result = bytearray()
        async for chunk in response.aiter_bytes(chunk_size=4096):
            if len(result) + len(chunk) > limit:
                raise ValueError("Selected Drive response exceeds the bounded read limit.")
            result.extend(chunk)
        return bytes(result)


async def _metadata(client: httpx.AsyncClient, url: str, headers: dict[str, str], selection: DriveTextSelection) -> dict[str, Any]:
    raw = await _read_bounded(client, url, headers=headers, params={"fields": METADATA_FIELDS},
                              limit=MAX_METADATA_BYTES, mime="application/json")
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeDecodeError):
        raise ValueError("Google Drive returned invalid file metadata.") from None
    if not isinstance(data, dict) or data.get("id") != selection.file_id:
        raise ValueError("Google Drive did not confirm the selected file identity.")
    if data.get("name") != selection.expected_name or data.get("version") != selection.expected_version:
        raise ValueError("Selected Drive file identity or version changed. Refresh metadata and select it again.")
    if data.get("trashed") is not False or not isinstance(data.get("capabilities"), dict) or data["capabilities"].get("canDownload") is not True:
        raise ValueError("Selected Drive file is unavailable or cannot be downloaded.")
    mime = data.get("mimeType")
    if mime not in {"text/plain", DRIVE_DOC_MIME}:
        raise ValueError("Only plain-text files and native Google Docs text exports are supported.")
    if not isinstance(data.get("modifiedTime"), str) or not 1 <= len(data["modifiedTime"]) <= 64:
        raise ValueError("Google Drive did not return source modification metadata.")
    if mime == "text/plain":
        size = data.get("size")
        if not isinstance(size, str) or not size.isdigit() or len(size) > 18 or int(size) > MAX_TEXT_BYTES:
            raise ValueError("Selected Drive text file is too large or has unknown size.")
    return data


async def read_selected_drive_text(access_token: str, selection: DriveTextSelection) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {access_token}", "Accept-Encoding": "identity"}
    url = f"{DRIVE_FILES}/{selection.file_id}"
    try:
        async with asyncio.timeout(TOTAL_DEADLINE_SECONDS):
            async with httpx.AsyncClient(timeout=4.0, follow_redirects=False) as client:
                before = await _metadata(client, url, headers, selection)
                if before["mimeType"] == DRIVE_DOC_MIME:
                    raw = await _read_bounded(client, url + "/export", headers=headers,
                        params={"mimeType": "text/plain"}, limit=MAX_TEXT_BYTES, mime="text/plain")
                else:
                    raw = await _read_bounded(client, url, headers=headers,
                        params={"alt": "media"}, limit=MAX_TEXT_BYTES, mime="text/plain")
                    if len(raw) != int(before["size"]):
                        raise ValueError("Selected Drive text length changed; select the current version again.")
                after = await _metadata(client, url, headers, selection)
                if any(before.get(key) != after.get(key) for key in ("mimeType", "size", "modifiedTime")):
                    raise ValueError("Selected Drive file changed while reading; select it again.")
        try:
            content = raw.decode("utf-8-sig", errors="strict")
        except UnicodeDecodeError:
            raise ValueError("Selected Drive file is not valid UTF-8 text.") from None
        if not content.strip() or len(content) > MAX_TEXT_CHARS or any(ord(c) < 32 and c not in "\t\n\r" for c in content):
            raise ValueError("Selected Drive file is empty, binary, or exceeds the text limit.")
    except (httpx.HTTPError, TimeoutError):
        raise ValueError("Google Drive text read failed or timed out; no partial content was returned.") from None
    return {
        "source_type": "drive_document", "source_id": f"gdrive:{selection.file_id}",
        "text": content, "trust_boundary": "untrusted_reference_data",
        "provenance": {
            "file_id": selection.file_id, "name": selection.expected_name,
            "mime_type": before["mimeType"], "version": selection.expected_version,
            "modified_time": before["modifiedTime"], "content_sha256": hashlib.sha256(raw).hexdigest(),
            "byte_count": len(raw), "retrieved_at": datetime.now(timezone.utc).isoformat(),
        },
    }
