from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import RedirectResponse

from app.config import get_settings
from app.dependencies import get_current_user, get_db
from app.core.log_safety import safe_error
from app.schemas.auth import AuthenticatedUser
from app.schemas.plugins import (
    PluginActionRequest,
    PluginActionResponse,
    PluginCatalogRead,
    PluginConnectRequest,
    PluginOAuthStartResponse,
)
from app.services.plugin_service import PLUGIN_CATALOG, PluginService
from app.services.user_service import ensure_user

router = APIRouter(prefix="/plugins", tags=["plugins"])


@router.get("", response_model=list[PluginCatalogRead])
async def list_plugins(
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    user = await ensure_user(db, current_user)
    service = PluginService(db)
    return await service.list_plugins(user.id)


@router.post("/{plugin_id}/connect", response_model=PluginCatalogRead)
async def connect_plugin(
    plugin_id: str,
    payload: PluginConnectRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    if plugin_id not in PLUGIN_CATALOG:
        raise HTTPException(status_code=404, detail=f"Unknown plugin: {plugin_id}")
    user = await ensure_user(db, current_user)
    service = PluginService(db)
    try:
        await service.connect_token_plugin(
            user_id=user.id,
            plugin_id=plugin_id,
            token=payload.token,
            auth_type=payload.auth_type,
            account_label=payload.account_label,
            metadata=payload.metadata,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=safe_error(exc, limit=200)) from exc
    plugins = await service.list_plugins(user.id)
    return next(p for p in plugins if p.id == plugin_id)


@router.delete("/{plugin_id}")
async def disconnect_plugin(
    plugin_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    user = await ensure_user(db, current_user)
    service = PluginService(db)
    removed = await service.disconnect_plugin(user.id, plugin_id)
    return {"disconnected": removed, "plugin_id": plugin_id}


@router.get("/oauth/google/start", response_model=PluginOAuthStartResponse)
async def start_google_oauth(
    plugin_id: str = Query(...),
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    user = await ensure_user(db, current_user)
    service = PluginService(db)
    try:
        auth_url = service.build_google_oauth_url(user.id, plugin_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=safe_error(exc, limit=200)) from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=safe_error(exc, limit=200)) from exc
    return PluginOAuthStartResponse(auth_url=auth_url, plugin_id=plugin_id)


@router.get("/oauth/google/callback")
async def google_oauth_callback(
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db=Depends(get_db),
):
    settings = get_settings()
    frontend_base = settings.frontend_url.rstrip("/")
    if error:
        return RedirectResponse(f"{frontend_base}/dashboard?plugin_error={quote(error)}")
    if not code or not state:
        return RedirectResponse(f"{frontend_base}/dashboard?plugin_error=missing_oauth_params")

    service = PluginService(db)
    try:
        plugin_id, _label = await service.handle_google_callback(code=code, state=state)
        return RedirectResponse(f"{frontend_base}/dashboard?plugin_connected={quote(plugin_id)}")
    except Exception as exc:
        return RedirectResponse(f"{frontend_base}/dashboard?plugin_error={quote(safe_error(exc, limit=120))}")


@router.post("/{plugin_id}/action", response_model=PluginActionResponse)
async def execute_plugin_action(
    plugin_id: str,
    payload: PluginActionRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    db=Depends(get_db),
):
    if plugin_id not in PLUGIN_CATALOG:
        raise HTTPException(status_code=404, detail=f"Unknown plugin: {plugin_id}")
    user = await ensure_user(db, current_user)
    service = PluginService(db)
    try:
        return await service.execute_action(
            user_id=user.id,
            plugin_id=plugin_id,
            action=payload.action,
            params=payload.params,
            state_change_authorized=payload.confirmed,
        )
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=safe_error(exc, limit=200)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Plugin action failed: {safe_error(exc, limit=200)}") from exc
