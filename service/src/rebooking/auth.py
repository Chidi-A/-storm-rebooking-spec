"""Supabase Auth for the API. Only signed-in users with app_metadata.role = 'agent' get through."""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import Settings

_bearer = HTTPBearer(auto_error=False)


def get_settings() -> Settings:
    return Settings.from_env()


def fetch_supabase_user(settings: Settings, token: str) -> dict[str, Any] | None:
    settings.require("supabase_url", "supabase_anon_key")
    response = httpx.get(
        settings.supabase_url.rstrip("/") + "/auth/v1/user",
        headers={"apikey": settings.supabase_anon_key, "Authorization": f"Bearer {token}"},
        timeout=10,
    )
    if response.status_code != 200:
        return None
    return response.json()


def require_agent(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    if credentials is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing bearer token")
    user = fetch_supabase_user(settings, credentials.credentials)
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "invalid or expired token")
    if (user.get("app_metadata") or {}).get("role") != "agent":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "agent role required")
    return user
