from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


PluginId = Literal["gmail", "gcalendar", "gsheets", "gdrive", "slack", "notion"]


class PluginCatalogRead(BaseModel):
    id: str
    name: str
    description: str
    category: str
    auth_type: Literal["oauth2", "token"]
    oauth_configured: bool = True
    connected: bool = False
    status: str = "disconnected"
    account_label: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    setup_hint: str = ""
    token_label: str = "API Token"
    supports_webhook: bool = False
    last_used_at: datetime | None = None


class PluginConnectRequest(BaseModel):
    token: str = Field(min_length=4, max_length=4096)
    auth_type: Literal["token", "webhook"] = "token"
    account_label: str | None = Field(default=None, max_length=255)
    metadata: dict[str, Any] | None = None


class PluginOAuthStartResponse(BaseModel):
    auth_url: str
    plugin_id: str


class PluginActionRequest(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    params: dict[str, Any] = Field(default_factory=dict)
    # A connector may expose both read and write capabilities.  Callers must
    # opt in to each write invocation; a connection alone is not consent to
    # post or otherwise change data in the provider.
    confirmed: bool = False


class PluginActionResponse(BaseModel):
    plugin_id: str
    action: str
    success: bool
    summary: str
    items: list[dict[str, Any]] = Field(default_factory=list)
    data: dict[str, Any] | None = None
