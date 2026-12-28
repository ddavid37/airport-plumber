"""Sign-in with Supabase Auth (email magic link), checked on the server.

The browser sends the Supabase access token as "Authorization: Bearer ...". The API asks Supabase
who that token belongs to (GET /auth/v1/user), which also checks its signature and expiry, then
reads the user's role from our app_users table. Roles never come from the browser.

Settings: SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY (public values), ADMIN_EMAILS (comma-separated).
Without them sign-in is off and the app works as before for everyone.
Every refusal (401/403) is also sent to Microsoft Sentinel when it is configured (backend/siem.py).
"""

from __future__ import annotations

import hashlib
import os
import time
from typing import Any

import requests
from fastapi import HTTPException, Request

from backend import accounts, db, limits, siem

CACHE_SECONDS = 60
_cache: dict[str, tuple[float, dict[str, Any]]] = {}


def settings() -> tuple[str | None, str | None]:
    url = (os.environ.get("SUPABASE_URL") or "").rstrip("/") or None
    key = os.environ.get("SUPABASE_PUBLISHABLE_KEY") or os.environ.get("SUPABASE_ANON_KEY") or None
    return url, key


def enabled() -> bool:
    return all(settings())


def admin_emails() -> set[str]:
    return {e.strip().lower() for e in os.environ.get("ADMIN_EMAILS", "").split(",") if e.strip()}


def fetch_supabase_user(token: str) -> dict[str, Any] | None:
    """The Supabase user for a token, or None if Supabase says it is not valid."""
    url, key = settings()
    r = requests.get(f"{url}/auth/v1/user", headers={"apikey": key, "Authorization": f"Bearer {token}"}, timeout=5)
    if r.status_code in (401, 403):
        return None
    r.raise_for_status()
    return r.json()


def _identity(token: str) -> dict[str, Any] | None:
    """Supabase's answer for a token, cached briefly (keyed by a hash, so tokens aren't kept in memory)."""
    key = hashlib.sha256(token.encode()).hexdigest()
    hit = _cache.get(key)
    if hit and hit[0] > time.time():
        return hit[1]
    info = fetch_supabase_user(token)
    if info:
        _cache[key] = (time.time() + CACHE_SECONDS, info)
        if len(_cache) > 5000:
            _cache.clear()
    return info


def _deny(request: Request, status: int, message: str, reason: str, actor: str | None = None,
          role: str | None = None) -> HTTPException:
    """The HTTPException to raise, after sending the refusal to Sentinel."""
    if actor is None:
        forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
        actor = limits.visitor_key(forwarded or (request.client.host if request.client else None))
    siem.send(siem.event("auth_denied", reason, actor, "auth", Role=role, Path=request.url.path, Status=status))
    return HTTPException(status, message)


def current_user(request: Request) -> accounts.User | None:
    """The signed-in user, None for a visitor. 401 for a bad token, 403 for a disabled account."""
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer ") or not enabled():
        return None
    try:
        info = _identity(header[7:].strip())
    except requests.RequestException as e:
        raise HTTPException(503, f"Sign-in service unavailable: {type(e).__name__}") from e
    if not info or not info.get("id") or not info.get("email"):
        raise _deny(request, 401, "Your sign-in has expired. Please sign in again.", "invalid_token")
    email = info["email"].lower()
    meta = info.get("user_metadata") or {}
    name = meta.get("full_name") or meta.get("name")
    admin = email in admin_emails()
    if not db.database_url():  # no database: no stored roles, admins from the setting only
        return accounts.User(info["id"], email, name, "admin" if admin else "analyst")
    with db.connect() as conn:
        user = accounts.upsert_user(conn, info["id"], email, name, admin)
    if user.disabled:
        raise _deny(request, 403, "This account is disabled. Contact the site admin.", "disabled_account",
                    user.email, user.role)
    return user


def require_user(request: Request) -> accounts.User:
    user = current_user(request)
    if not user:
        raise _deny(request, 401, "Please sign in.", "not_signed_in")
    return user


def require_admin(request: Request) -> accounts.User:
    user = require_user(request)
    if user.role != "admin":
        raise _deny(request, 403, "Admins only.", "not_admin", user.email, user.role)
    return user
