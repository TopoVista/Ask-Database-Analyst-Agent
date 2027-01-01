from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlencode
from uuid import UUID

import httpx
from cryptography.fernet import InvalidToken
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.core.log_safety import safe_error
from app.models.plugin import PluginConnection
from app.schemas.plugins import PluginActionResponse, PluginCatalogRead
from app.services.encryption_service import EncryptionService
from app.services.calendar_mcp import list_calendar_mcp, verified_calendar_read
from app.services.drive_text_source import (
    granted_scopes, has_drive_content_grant, read_selected_drive_text, validate_selection,
)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
_DRIVE_RECONNECT_MESSAGE = "Google Drive authorization expired or was rejected. Reconnect Google Drive and try again."
_DRIVE_TEMPORARY_MESSAGE = "Google Drive metadata is temporarily unavailable. Try again shortly."

PLUGIN_CATALOG: dict[str, dict[str, Any]] = {
    "gmail": {
        "name": "Gmail",
        "description": "Search incident emails for relevant investigation context.",
        "category": "Google Workspace",
        "auth_type": "oauth2",
        "scopes": [
            "https://www.googleapis.com/auth/gmail.readonly",
            "https://www.googleapis.com/auth/userinfo.email",
        ],
        "capabilities": ["search_emails"],
        "setup_hint": "Requires a workspace administrator to enable Google OAuth for this MetricTrace instance.",
    },
    "gcalendar": {
        "name": "Google Calendar",
        "description": "Correlate metric shifts with launches, deploys, and scheduled reviews.",
        "category": "Google Workspace",
        "auth_type": "oauth2",
        "scopes": [
            "https://www.googleapis.com/auth/calendar.readonly",
            "https://www.googleapis.com/auth/userinfo.email",
        ],
        "capabilities": ["list_events"],
        "setup_hint": "Requires a workspace administrator to enable Google OAuth for this MetricTrace instance.",
    },
    "gsheets": {
        "name": "Google Sheets",
        "description": "Read metric tables, targets, and forecasts from Google Sheets.",
        "category": "Google Workspace",
        "auth_type": "oauth2",
        "scopes": [
            "https://www.googleapis.com/auth/spreadsheets.readonly",
            "https://www.googleapis.com/auth/drive.readonly",
            "https://www.googleapis.com/auth/userinfo.email",
        ],
        "capabilities": ["list_sheets", "read_sheet"],
        "setup_hint": "Requires a workspace administrator to enable Google OAuth for this MetricTrace instance.",
    },
    "gdrive": {
        "name": "Google Drive",
        "description": "List file metadata and read explicitly selected plain-text files or native Google Docs.",
        "category": "Google Workspace",
        "auth_type": "oauth2",
        "scopes": [
            "https://www.googleapis.com/auth/drive.readonly",
            "https://www.googleapis.com/auth/userinfo.email",
        ],
        "capabilities": ["search_files", "read_text_file"],
        "setup_hint": "Requires a workspace administrator to enable Google OAuth for this MetricTrace instance.",
    },
    "slack": {
        "name": "Slack",
        "description": "Post investigation alerts to channels or search recent incident threads.",
        "category": "Messaging",
        "auth_type": "token",
        "scopes": ["channels:history", "chat:write"],
        "capabilities": ["post_message", "list_channels"],
        "token_label": "Bot Token (xoxb-...) or Incoming Webhook URL",
        "supports_webhook": True,
        "setup_hint": "Paste a Slack Bot Token (xoxb-...) or an Incoming Webhook URL.",
    },
    "notion": {
        "name": "Notion",
        "description": "Search postmortems and metric documentation.",
        "category": "Knowledge",
        "auth_type": "token",
        "scopes": ["read_content", "insert_content"],
        "capabilities": ["search_pages"],
        "token_label": "Notion Internal Integration Secret (ntn_... / secret_...)",
        "supports_webhook": False,
        "setup_hint": "Create an internal integration in Notion and paste its secret token.",
    },
}


class PluginService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.encryption = EncryptionService()
        self.settings = get_settings()

    def _is_google_oauth_configured(self) -> bool:
        return bool(self.settings.google_client_id and self.settings.google_client_secret)

    async def list_plugins(self, user_id: UUID) -> list[PluginCatalogRead]:
        result = await self.db.execute(
            select(PluginConnection).where(PluginConnection.user_id == user_id)
        )
        by_id = {row.plugin_id: row for row in result.scalars().all()}
        google_ready = self._is_google_oauth_configured()

        items: list[PluginCatalogRead] = []
        for plugin_id, meta in PLUGIN_CATALOG.items():
            conn = by_id.get(plugin_id)
            oauth_configured = google_ready if meta["auth_type"] == "oauth2" else True
            capabilities = list(meta["capabilities"])
            connection_status = conn.status if conn else "disconnected"
            if plugin_id == "gdrive":
                # Legacy rows recorded requested scopes, not provider grants.
                # Do not advertise content reading until a proven grant exists.
                try:
                    content_granted = False
                    if conn and connection_status == "connected":
                        if conn.auth_type != "oauth2":
                            raise ValueError
                        drive_creds = json.loads(self.encryption.decrypt(conn.credentials_encrypted))
                        access = drive_creds.get("access_token")
                        refresh = drive_creds.get("refresh_token")
                        usable = self._drive_token_expires_at(drive_creds) > int(time.time()) and isinstance(access, str) and bool(access)
                        can_refresh = isinstance(refresh, str) and bool(refresh) and google_ready
                        if not usable and not can_refresh:
                            connection_status = "reconnect_required"
                        content_granted = connection_status == "connected" and has_drive_content_grant(drive_creds)
                except (ValueError, TypeError, AttributeError, InvalidToken):
                    connection_status = "reconnect_required"
                    content_granted = False
                if not content_granted:
                    capabilities.remove("read_text_file")
            items.append(
                PluginCatalogRead(
                    id=plugin_id,
                    name=meta["name"],
                    description=meta["description"],
                    category=meta["category"],
                    auth_type=meta["auth_type"],
                    oauth_configured=oauth_configured,
                    connected=connection_status == "connected",
                    status=connection_status,
                    account_label=conn.account_label if conn else None,
                    capabilities=capabilities,
                    setup_hint=(
                        "Limited Google MCP mode. List upcoming events only; reauthorize if permission is unverified."
                        if plugin_id == "gcalendar" and getattr(self.settings, "google_calendar_mcp_enabled", False)
                        else (_DRIVE_RECONNECT_MESSAGE if plugin_id == "gdrive" and connection_status == "reconnect_required" else meta["setup_hint"])
                    ),
                    token_label=meta.get("token_label", "API Token"),
                    supports_webhook=bool(meta.get("supports_webhook", False)),
                    last_used_at=conn.last_used_at if conn else None,
                )
            )
        return items

    async def connect_token_plugin(
        self,
        user_id: UUID,
        plugin_id: str,
        token: str,
        auth_type: str = "token",
        account_label: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> PluginConnection:
        meta = PLUGIN_CATALOG.get(plugin_id)
        if not meta:
            raise ValueError(f"Unknown plugin: {plugin_id}")
        if meta["auth_type"] != "token":
            raise ValueError(f"Plugin '{plugin_id}' requires its configured OAuth connection flow.")

        clean_token = token.strip()
        resolved_label = account_label.strip() if account_label else None
        effective_auth_type = "token"

        if plugin_id == "slack":
            if clean_token.startswith("https://hooks.slack.com/"):
                effective_auth_type = "webhook"
                resolved_label = resolved_label or "Slack Webhook"
            else:
                resolved_label = await self._verify_slack_token(clean_token) or resolved_label or "Slack Workspace"
        elif plugin_id == "notion":
            resolved_label = await self._verify_notion_token(clean_token) or resolved_label or "Notion Workspace"
        else:
            resolved_label = resolved_label or f"{meta['name']} Connected"

        creds_payload = json.dumps({"token": clean_token, "auth_type": effective_auth_type})
        return await self._upsert_connection(
            user_id=user_id,
            plugin_id=plugin_id,
            auth_type=effective_auth_type,
            account_label=resolved_label,
            credentials_json=creds_payload,
            scopes=",".join(meta.get("scopes", [])),
            metadata_json=metadata,
        )

    async def disconnect_plugin(self, user_id: UUID, plugin_id: str) -> bool:
        result = await self.db.execute(
            select(PluginConnection).where(
                PluginConnection.user_id == user_id,
                PluginConnection.plugin_id == plugin_id,
            )
        )
        conn = result.scalar_one_or_none()
        if not conn:
            return False
        await self.db.delete(conn)
        await self.db.commit()
        return True

    def build_google_oauth_url(self, user_id: UUID, plugin_id: str) -> str:
        meta = PLUGIN_CATALOG.get(plugin_id)
        if not meta or meta["auth_type"] != "oauth2":
            raise ValueError(f"Plugin '{plugin_id}' does not use Google OAuth 2.0")
        if not self._is_google_oauth_configured():
            raise RuntimeError(
                "Google OAuth is not enabled for this MetricTrace instance. Ask a workspace administrator to configure it."
            )

        state_payload = json.dumps(
            {"user_id": str(user_id), "plugin_id": plugin_id, "exp": int(time.time()) + 600}
        )
        signed_state = self.encryption.encrypt(state_payload)
        params = {
            "client_id": self.settings.google_client_id,
            "redirect_uri": self.settings.google_redirect_uri,
            "response_type": "code",
            "scope": " ".join(meta["scopes"]),
            "access_type": "offline",
            "prompt": "consent",
            "include_granted_scopes": "true",
            "state": signed_state,
        }
        return f"{GOOGLE_AUTH_URL}?{urlencode(params)}"

    async def handle_google_callback(self, code: str, state: str) -> tuple[str, str]:
        try:
            raw_state = self.encryption.decrypt(state)
            parsed = json.loads(raw_state)
            user_id = UUID(parsed["user_id"])
            plugin_id = str(parsed["plugin_id"])
            exp = int(parsed["exp"])
        except Exception as exc:
            raise ValueError("Invalid OAuth state parameter") from exc

        if exp < int(time.time()):
            raise ValueError("OAuth state expired; please try connecting again")
        if plugin_id not in PLUGIN_CATALOG:
            raise ValueError(f"Unknown plugin: {plugin_id}")

        async with httpx.AsyncClient(timeout=15.0) as client:
            token_resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "code": code,
                    "client_id": self.settings.google_client_id,
                    "client_secret": self.settings.google_client_secret,
                    "redirect_uri": self.settings.google_redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            if token_resp.status_code >= 400:
                raise ValueError(
                    f"Google token exchange failed: {safe_error(token_resp.text, limit=200)}"
                )
            token_data = token_resp.json()

            access_token = token_data.get("access_token", "")
            refresh_token = token_data.get("refresh_token", "")
            expires_in = int(token_data.get("expires_in", 3600))

            email_label = "Google Account"
            if access_token:
                info_resp = await client.get(
                    GOOGLE_USERINFO_URL,
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                if info_resp.status_code == 200:
                    email_label = info_resp.json().get("email") or email_label

        creds_payload = json.dumps(
            {
                "access_token": access_token,
                "refresh_token": refresh_token,
                "expires_at": int(time.time()) + expires_in - 60,
                **({"granted_scopes": granted_scopes(token_data.get("scope"))} if plugin_id in {"gdrive", "gcalendar"} else {}),
            }
        )
        meta = PLUGIN_CATALOG[plugin_id]
        await self._upsert_connection(
            user_id=user_id,
            plugin_id=plugin_id,
            auth_type="oauth2",
            account_label=email_label,
            credentials_json=creds_payload,
            scopes=" ".join(meta["scopes"]),
            metadata_json={"email": email_label},
        )
        return plugin_id, email_label

    async def execute_action(
        self,
        user_id: UUID,
        plugin_id: str,
        action: str,
        params: dict[str, Any] | None = None,
        *,
        state_change_authorized: bool = False,
    ) -> PluginActionResponse:
        params = params or {}
        selection = validate_selection(params) if (plugin_id, action) == ("gdrive", "read_text_file") else None
        if self._action_requires_confirmation(plugin_id, action) and not state_change_authorized:
            raise PermissionError(
                f"Explicit confirmation is required before '{plugin_id}.{action}' can change external state."
            )
        conn = await self._get_connection(user_id, plugin_id)
        if conn and plugin_id == "gdrive" and conn.status == "reconnect_required":
            raise PermissionError(_DRIVE_RECONNECT_MESSAGE)
        if not conn or conn.status != "connected":
            raise ValueError(f"Plugin '{plugin_id}' is not connected.")

        if (plugin_id, action) == ("gdrive", "search_files"):
            # Metadata search is the sole safe retry target. Never retry a
            # content read, a write, or an arbitrary plugin action here.
            return await self._search_drive_metadata(conn, params)

        creds = json.loads(self.encryption.decrypt(conn.credentials_encrypted))
        if selection is not None and (conn.auth_type != "oauth2" or not has_drive_content_grant(creds)):
            raise PermissionError("Drive content-read permission is not verified. Reconnect Google Drive and grant read-only access.")
        if conn.auth_type == "oauth2":
            creds = await self._ensure_fresh_google_token(conn, creds)

        if selection is not None and (not has_drive_content_grant(creds) or int(creds.get("expires_at", 0)) <= int(time.time())):
            raise PermissionError("Drive content-read permission is unavailable or expired. Reconnect Google Drive.")

        conn.last_used_at = datetime.now(timezone.utc)
        await self.db.commit()

        if plugin_id == "gmail":
            return await self._run_gmail_action(creds["access_token"], action, params)
        if plugin_id == "gcalendar":
            if getattr(self.settings, "google_calendar_mcp_enabled", False):
                if action != "list_events":
                    raise ValueError("Unsupported Calendar MCP action.")
                if (conn.auth_type != "oauth2" or not verified_calendar_read(creds)
                        or int(creds.get("expires_at", 0)) <= int(time.time())):
                    raise PermissionError("Calendar MCP permission is unverified or expired. Reconnect Calendar.")
                async with httpx.AsyncClient(timeout=10.0) as client:
                    items = await list_calendar_mcp(client, creds.get("access_token"), params)
                return PluginActionResponse(
                    plugin_id="gcalendar", action=action, success=True,
                    summary=f"Retrieved {len(items)} permitted upcoming calendar event(s) via Google MCP. "
                            "Default next 7 days; bounded subset, not complete calendar coverage.",
                    items=items,
                )
            return await self._run_calendar_action(creds["access_token"], action, params)
        if plugin_id == "gsheets":
            return await self._run_sheets_action(creds["access_token"], action, params)
        if plugin_id == "gdrive":
            if selection is not None:
                source = await read_selected_drive_text(creds["access_token"], selection)
                return PluginActionResponse(plugin_id="gdrive", action=action, success=True,
                    summary="Read one explicitly selected Drive document.", data=source)
            return await self._run_drive_action(creds["access_token"], action, params)
        if plugin_id == "slack":
            return await self._run_slack_action(creds, action, params)
        if plugin_id == "notion":
            return await self._run_notion_action(creds["token"], action, params)

        raise ValueError(f"Unsupported plugin: {plugin_id}")

    @staticmethod
    def _action_requires_confirmation(plugin_id: str, action: str) -> bool:
        """Declare connector writes centrally so new callers fail closed."""
        return (plugin_id, action) in {("slack", "post_message")}

    async def fetch_chat_context(
        self,
        user_id: UUID,
        plugin_ids: list[str],
        question: str,
    ) -> list[dict[str, Any]]:
        """Fetch bounded context from enabled, connected plugins for an investigation question."""
        contexts: list[dict[str, Any]] = []
        default_actions = {
            "gmail": ("search_emails", {"query": question[:120], "max_results": 4}),
            "gcalendar": ("list_events", {"query": question[:120], "max_results": 5}),
            "gsheets": ("list_sheets", {"query": question[:80], "max_results": 4}),
            "gdrive": ("search_files", {"query": question[:80], "max_results": 5}),
            "slack": ("list_channels", {"max_results": 5}),
            "notion": ("search_pages", {"query": question[:100], "max_results": 4}),
        }
        for plugin_id in plugin_ids[:6]:
            if plugin_id not in default_actions:
                continue
            action, params = default_actions[plugin_id]
            try:
                res = await self.execute_action(user_id, plugin_id, action, params)
                contexts.append(
                    {
                        "plugin_id": plugin_id,
                        "name": PLUGIN_CATALOG[plugin_id]["name"],
                        "summary": res.summary,
                        "items": res.items[:5],
                    }
                )
            except Exception as exc:
                contexts.append(
                    {
                        "plugin_id": plugin_id,
                        "name": PLUGIN_CATALOG.get(plugin_id, {}).get("name", plugin_id),
                        "summary": f"Skipped ({safe_error(exc, limit=120)})",
                        "items": [],
                    }
                )
        return contexts

    # ─── Internal helpers ────────────────────────────────────────────────────

    async def _get_connection(self, user_id: UUID, plugin_id: str) -> PluginConnection | None:
        result = await self.db.execute(
            select(PluginConnection).where(
                PluginConnection.user_id == user_id,
                PluginConnection.plugin_id == plugin_id,
            )
        )
        return result.scalar_one_or_none()

    async def _upsert_connection(
        self,
        *,
        user_id: UUID,
        plugin_id: str,
        auth_type: str,
        account_label: str,
        credentials_json: str,
        scopes: str,
        metadata_json: dict[str, Any] | None,
    ) -> PluginConnection:
        encrypted = self.encryption.encrypt(credentials_json)
        existing = await self._get_connection(user_id, plugin_id)
        if existing:
            existing.status = "connected"
            existing.auth_type = auth_type
            existing.account_label = account_label
            existing.credentials_encrypted = encrypted
            existing.scopes = scopes
            existing.metadata_json = metadata_json
            existing.updated_at = datetime.now(timezone.utc)
            conn = existing
        else:
            conn = PluginConnection(
                user_id=user_id,
                plugin_id=plugin_id,
                status="connected",
                auth_type=auth_type,
                account_label=account_label,
                credentials_encrypted=encrypted,
                scopes=scopes,
                metadata_json=metadata_json,
            )
            self.db.add(conn)
        await self.db.commit()
        await self.db.refresh(conn)
        return conn

    async def _ensure_fresh_google_token(
        self, conn: PluginConnection, creds: dict[str, Any]
    ) -> dict[str, Any]:
        if int(creds.get("expires_at", 0)) > int(time.time()):
            return creds
        refresh_token = creds.get("refresh_token")
        if not refresh_token or not self._is_google_oauth_configured():
            return creds

        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                GOOGLE_TOKEN_URL,
                data={
                    "client_id": self.settings.google_client_id,
                    "client_secret": self.settings.google_client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            if resp.status_code == 200:
                data = resp.json()
                if getattr(conn, "plugin_id", None) in {"gdrive", "gcalendar"}:
                    if not isinstance(data.get("access_token"), str) or not data["access_token"]:
                        return creds  # No provider-issued replacement; preserve expiry.
                    if "scope" in data:
                        creds["granted_scopes"] = granted_scopes(data.get("scope"))
                creds["access_token"] = data.get("access_token", creds.get("access_token"))
                creds["expires_at"] = int(time.time()) + int(data.get("expires_in", 3600)) - 60
                conn.credentials_encrypted = self.encryption.encrypt(json.dumps(creds))
                await self.db.commit()
        return creds

    @staticmethod
    def _drive_token_expires_at(creds: dict[str, Any]) -> int:
        try:
            return int(creds.get("expires_at", 0))
        except (TypeError, ValueError, OverflowError):
            return 0

    async def _drive_metadata_update(
        self, conn: PluginConnection, expected_credentials: str, **changes: Any
    ) -> None:
        # Do not overwrite a concurrent OAuth callback or disconnect with a
        # stale token refresh/failure. Never persist provider response bodies.
        result = await self.db.execute(
            update(PluginConnection)
            .where(
                PluginConnection.id == conn.id,
                PluginConnection.user_id == conn.user_id,
                PluginConnection.plugin_id == "gdrive",
                PluginConnection.status == "connected",
                PluginConnection.credentials_encrypted == expected_credentials,
            )
            .values(**changes, updated_at=datetime.now(timezone.utc))
            .execution_options(synchronize_session=False)
        )
        await self.db.commit()
        if result.rowcount != 1:
            raise RuntimeError("Google Drive authorization changed. Retry the metadata search.")

    async def _drive_reconnect_required(self, conn: PluginConnection, expected_credentials: str) -> None:
        await self._drive_metadata_update(conn, expected_credentials, status="reconnect_required")
        raise PermissionError(_DRIVE_RECONNECT_MESSAGE)

    async def _refresh_drive_search_token(
        self, conn: PluginConnection, creds: dict[str, Any], expected_credentials: str, *, force: bool = False
    ) -> tuple[dict[str, Any], str, bool]:
        now = int(time.time())
        token = creds.get("access_token")
        expires_at = self._drive_token_expires_at(creds)
        usable = isinstance(token, str) and bool(token) and expires_at > now
        refresh_token = creds.get("refresh_token")
        can_refresh = isinstance(refresh_token, str) and bool(refresh_token) and self._is_google_oauth_configured()
        # expires_at already includes the callback's one-minute safety buffer.
        # Refresh slightly ahead of that conservative deadline when possible.
        if not force and usable and (expires_at > now + 30 or not can_refresh):
            return creds, expected_credentials, False
        if not can_refresh:
            await self._drive_reconnect_required(conn, expected_credentials)
        try:
            async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
                response = await client.post(
                    GOOGLE_TOKEN_URL,
                    data={
                        "client_id": self.settings.google_client_id,
                        "client_secret": self.settings.google_client_secret,
                        "refresh_token": refresh_token,
                        "grant_type": "refresh_token",
                    },
                )
        except httpx.HTTPError:
            raise RuntimeError(_DRIVE_TEMPORARY_MESSAGE) from None
        if response.status_code != 200:
            try:
                body = response.json()
            except ValueError:
                body = None
            if response.status_code == 400 and isinstance(body, dict) and body.get("error") == "invalid_grant":
                await self._drive_reconnect_required(conn, expected_credentials)
            # Other refresh failures (configuration, rate limit, outage)
            # are not proof that a user's OAuth grant was revoked.
            raise RuntimeError(_DRIVE_TEMPORARY_MESSAGE)
        try:
            data = response.json()
            new_token = data.get("access_token")
            lifetime = data.get("expires_in")
            if (not isinstance(new_token, str) or not new_token
                    or type(lifetime) is not int or not 60 < lifetime <= 86_400):
                raise ValueError
        except (ValueError, TypeError, AttributeError, OverflowError):
            raise RuntimeError(_DRIVE_TEMPORARY_MESSAGE) from None
        refreshed = {**creds, "access_token": new_token, "expires_at": int(time.time()) + lifetime - 60}
        if isinstance(data.get("refresh_token"), str) and data["refresh_token"]:
            refreshed["refresh_token"] = data["refresh_token"]
        if "scope" in data:
            refreshed["granted_scopes"] = granted_scopes(data.get("scope"))
        encrypted = self.encryption.encrypt(json.dumps(refreshed))
        await self._drive_metadata_update(conn, expected_credentials, credentials_encrypted=encrypted)
        return refreshed, encrypted, True

    async def _search_drive_metadata(self, conn: PluginConnection, params: dict[str, Any]) -> PluginActionResponse:
        expected = conn.credentials_encrypted
        try:
            creds = json.loads(self.encryption.decrypt(expected))
            if not isinstance(creds, dict) or conn.auth_type != "oauth2":
                raise ValueError
        except (ValueError, TypeError, InvalidToken):
            await self._drive_reconnect_required(conn, expected)
        creds, expected, renewed = await self._refresh_drive_search_token(conn, creds, expected)
        try:
            result = await self._run_drive_action(creds["access_token"], "search_files", params)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 401:
                raise RuntimeError(_DRIVE_TEMPORARY_MESSAGE) from None
            # One refresh total per action. If the provider just rejected a
            # freshly renewed token, another renewal cannot be assumed useful.
            if renewed:
                await self._drive_reconnect_required(conn, expected)
            # A valid-looking stored token can be revoked/rotated early. Only
            # this read-only metadata GET is safely retried, exactly once.
            creds, expected, _ = await self._refresh_drive_search_token(conn, creds, expected, force=True)
            try:
                result = await self._run_drive_action(creds["access_token"], "search_files", params)
            except httpx.HTTPStatusError as retry_error:
                if retry_error.response.status_code == 401:
                    await self._drive_reconnect_required(conn, expected)
                raise RuntimeError(_DRIVE_TEMPORARY_MESSAGE) from None
            except (httpx.HTTPError, ValueError, TypeError, AttributeError):
                raise RuntimeError(_DRIVE_TEMPORARY_MESSAGE) from None
        except (httpx.HTTPError, ValueError, TypeError, AttributeError):
            raise RuntimeError(_DRIVE_TEMPORARY_MESSAGE) from None
        await self._drive_metadata_update(conn, expected, last_used_at=datetime.now(timezone.utc))
        return result

    async def _verify_slack_token(self, token: str) -> str | None:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    "https://slack.com/api/auth.test",
                    headers={"Authorization": f"Bearer {token}"},
                )
                data = resp.json()
                if not data.get("ok"):
                    raise ValueError(f"Slack token rejected: {data.get('error', 'invalid_auth')}")
                return data.get("team") or data.get("user")
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Could not verify Slack token: {safe_error(exc, limit=160)}") from exc

    async def _verify_notion_token(self, token: str) -> str | None:
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.get(
                    "https://api.notion.com/v1/users/me",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Notion-Version": "2022-06-28",
                    },
                )
                if resp.status_code >= 400:
                    raise ValueError("Notion integration token was rejected.")
                data = resp.json()
                return data.get("name") or "Notion Workspace"
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(f"Could not verify Notion token: {safe_error(exc, limit=160)}") from exc

    # ─── Plugin Action Executors ─────────────────────────────────────────────

    async def _run_gmail_action(
        self, access_token: str, action: str, params: dict[str, Any]
    ) -> PluginActionResponse:
        headers = {"Authorization": f"Bearer {access_token}"}
        async with httpx.AsyncClient(timeout=10.0) as client:
            if action == "search_emails":
                q = str(params.get("query", "")).strip()
                max_results = min(int(params.get("max_results", 5)), 10)
                list_resp = await client.get(
                    "https://gmail.googleapis.com/gmail/v1/users/me/messages",
                    headers=headers,
                    params={"q": q, "maxResults": max_results} if q else {"maxResults": max_results},
                )
                list_resp.raise_for_status()
                msgs = list_resp.json().get("messages", [])
                items: list[dict[str, Any]] = []
                for msg in msgs[:max_results]:
                    detail = await client.get(
                        f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{msg['id']}",
                        headers=headers,
                        params={"format": "metadata", "metadataHeaders": ["Subject", "From", "Date"]},
                    )
                    if detail.status_code == 200:
                        d = detail.json()
                        hdrs = {
                            h["name"]: h["value"]
                            for h in d.get("payload", {}).get("headers", [])
                        }
                        items.append(
                            {
                                "id": msg["id"],
                                "subject": hdrs.get("Subject", "(No subject)"),
                                "from": hdrs.get("From", ""),
                                "date": hdrs.get("Date", ""),
                                "snippet": d.get("snippet", "")[:180],
                            }
                        )
                return PluginActionResponse(
                    plugin_id="gmail",
                    action=action,
                    success=True,
                    summary=f"Found {len(items)} email(s) in Gmail.",
                    items=items,
                )
            raise ValueError(f"Unsupported Gmail action: {action}")

    async def _run_calendar_action(
        self, access_token: str, action: str, params: dict[str, Any]
    ) -> PluginActionResponse:
        headers = {"Authorization": f"Bearer {access_token}"}
        async with httpx.AsyncClient(timeout=10.0) as client:
            if action == "list_events":
                max_results = min(int(params.get("max_results", 6)), 15)
                query_params: dict[str, Any] = {
                    "maxResults": max_results,
                    "singleEvents": "true",
                    "orderBy": "startTime",
                    "timeMin": params.get("time_min") or datetime.now(timezone.utc).isoformat(),
                }
                if params.get("query"):
                    query_params["q"] = str(params["query"])[:100]
                resp = await client.get(
                    "https://www.googleapis.com/calendar/v3/calendars/primary/events",
                    headers=headers,
                    params=query_params,
                )
                resp.raise_for_status()
                events = resp.json().get("items", [])
                items = [
                    {
                        "id": ev.get("id"),
                        "summary": ev.get("summary", "(Untitled event)"),
                        "start": ev.get("start", {}).get("dateTime") or ev.get("start", {}).get("date"),
                        "end": ev.get("end", {}).get("dateTime") or ev.get("end", {}).get("date"),
                        "link": ev.get("htmlLink"),
                    }
                    for ev in events[:max_results]
                ]
                return PluginActionResponse(
                    plugin_id="gcalendar",
                    action=action,
                    success=True,
                    summary=f"Retrieved {len(items)} calendar event(s).",
                    items=items,
                )
            raise ValueError(f"Unsupported Calendar action: {action}")

    async def _run_sheets_action(
        self, access_token: str, action: str, params: dict[str, Any]
    ) -> PluginActionResponse:
        headers = {"Authorization": f"Bearer {access_token}"}
        async with httpx.AsyncClient(timeout=10.0) as client:
            if action == "list_sheets":
                max_results = min(int(params.get("max_results", 5)), 10)
                q = "mimeType='application/vnd.google-apps.spreadsheet' and trashed=false"
                resp = await client.get(
                    "https://www.googleapis.com/drive/v3/files",
                    headers=headers,
                    params={"q": q, "pageSize": max_results, "fields": "files(id,name,modifiedTime,webViewLink)"},
                )
                resp.raise_for_status()
                files = resp.json().get("files", [])
                return PluginActionResponse(
                    plugin_id="gsheets",
                    action=action,
                    success=True,
                    summary=f"Found {len(files)} Google Sheet(s).",
                    items=files,
                )
            if action == "read_sheet":
                spreadsheet_id = str(params.get("spreadsheet_id", "")).strip()
                range_name = str(params.get("range", "A1:Z50")).strip()
                if not spreadsheet_id:
                    raise ValueError("spreadsheet_id is required")
                resp = await client.get(
                    f"https://sheets.googleapis.com/v4/spreadsheets/{spreadsheet_id}/values/{range_name}",
                    headers=headers,
                )
                resp.raise_for_status()
                values = resp.json().get("values", [])
                return PluginActionResponse(
                    plugin_id="gsheets",
                    action=action,
                    success=True,
                    summary=f"Read {len(values)} row(s) from Google Sheet.",
                    items=[{"row": r} for r in values[:50]],
                    data={"values": values[:50]},
                )
            raise ValueError(f"Unsupported Google Sheets action: {action}")

    async def _run_drive_action(
        self, access_token: str, action: str, params: dict[str, Any]
    ) -> PluginActionResponse:
        headers = {"Authorization": f"Bearer {access_token}"}
        async with httpx.AsyncClient(timeout=10.0) as client:
            if action == "search_files":
                max_results = min(int(params.get("max_results", 6)), 15)
                q_parts = ["trashed=false"]
                term = str(params.get("query", "")).strip()[:60]
                if term:
                    # Drive query literals require backslash and apostrophe escaping.
                    literal = term.replace("\\", "\\\\").replace("'", "\\'")
                    q_parts.append(f"name contains '{literal}'")
                resp = await client.get(
                    "https://www.googleapis.com/drive/v3/files",
                    headers=headers,
                    params={
                        "q": " and ".join(q_parts),
                        "pageSize": max_results,
                        "fields": "files(id,name,mimeType,modifiedTime,webViewLink,version,size,capabilities(canDownload))",
                    },
                )
                resp.raise_for_status()
                files = resp.json().get("files", [])
                return PluginActionResponse(
                    plugin_id="gdrive",
                    action=action,
                    success=True,
                    summary=f"Found {len(files)} file(s) in Google Drive.",
                    items=files,
                )
            raise ValueError(f"Unsupported Google Drive action: {action}")

    async def _run_slack_action(
        self, creds: dict[str, Any], action: str, params: dict[str, Any]
    ) -> PluginActionResponse:
        token = creds["token"]
        async with httpx.AsyncClient(timeout=10.0) as client:
            if creds.get("auth_type") == "webhook" or action == "post_message" and token.startswith("https://"):
                text = str(params.get("text") or params.get("message") or "").strip()
                if not text:
                    raise ValueError("Message text is required")
                resp = await client.post(token, json={"text": text})
                resp.raise_for_status()
                return PluginActionResponse(
                    plugin_id="slack",
                    action="post_message",
                    success=True,
                    summary="Posted message to Slack webhook.",
                )
            if action == "list_channels":
                resp = await client.get(
                    "https://slack.com/api/conversations.list",
                    headers={"Authorization": f"Bearer {token}"},
                    params={"limit": min(int(params.get("max_results", 8)), 20), "types": "public_channel"},
                )
                data = resp.json()
                if not data.get("ok"):
                    raise ValueError(f"Slack API error: {data.get('error', 'unknown')}")
                channels = [
                    {"id": ch["id"], "name": ch["name"], "num_members": ch.get("num_members", 0)}
                    for ch in data.get("channels", [])
                ]
                return PluginActionResponse(
                    plugin_id="slack",
                    action=action,
                    success=True,
                    summary=f"Found {len(channels)} Slack channel(s).",
                    items=channels,
                )
            if action == "post_message":
                channel = str(params.get("channel", "")).strip()
                text = str(params.get("text", "")).strip()
                if not channel or not text:
                    raise ValueError("channel and text are required")
                resp = await client.post(
                    "https://slack.com/api/chat.postMessage",
                    headers={"Authorization": f"Bearer {token}"},
                    json={"channel": channel, "text": text},
                )
                data = resp.json()
                if not data.get("ok"):
                    raise ValueError(f"Slack API error: {data.get('error', 'unknown')}")
                return PluginActionResponse(
                    plugin_id="slack",
                    action=action,
                    success=True,
                    summary=f"Posted message to #{channel}.",
                )
            raise ValueError(f"Unsupported Slack action: {action}")

    async def _run_notion_action(
        self, token: str, action: str, params: dict[str, Any]
    ) -> PluginActionResponse:
        headers = {
            "Authorization": f"Bearer {token}",
            "Notion-Version": "2022-06-28",
        }
        async with httpx.AsyncClient(timeout=10.0) as client:
            if action == "search_pages":
                payload: dict[str, Any] = {"page_size": min(int(params.get("max_results", 5)), 10)}
                if params.get("query"):
                    payload["query"] = str(params["query"])[:100]
                resp = await client.post(
                    "https://api.notion.com/v1/search",
                    headers=headers,
                    json=payload,
                )
                resp.raise_for_status()
                results = resp.json().get("results", [])
                items = []
                for r in results:
                    title = "Untitled"
                    props = r.get("properties", {})
                    for prop in props.values():
                        if prop.get("type") == "title" and prop.get("title"):
                            title = "".join(t.get("plain_text", "") for t in prop["title"])
                            break
                    items.append(
                        {
                            "id": r.get("id"),
                            "object": r.get("object"),
                            "title": title,
                            "url": r.get("url"),
                        }
                    )
                return PluginActionResponse(
                    plugin_id="notion",
                    action=action,
                    success=True,
                    summary=f"Found {len(items)} Notion page(s).",
                    items=items,
                )
            raise ValueError(f"Unsupported Notion action: {action}")
