"""Admin authentication for the authority pages and endpoints.

The Authority Dashboard, Analytics and Admin configuration pages are gated by
a single admin password (ADMIN_PASSWORD, default "nammasolution"). A correct
login returns an HMAC-signed token with an expiry; the frontend sends it back
via the X-Admin-Token header and it is verified on every protected API call,
so the admin/analytics APIs cannot be used without logging in.

Tokens stay valid across server restarts because the signing secret is
derived deterministically (ADMIN_SECRET, or a value derived from
ADMIN_PASSWORD when ADMIN_SECRET is empty).
"""
from __future__ import annotations

import hashlib
import hmac
import time

from fastapi import Header, HTTPException

from config import settings

TOKEN_SEPARATOR = "."


def _secret() -> bytes:
    base = settings.ADMIN_SECRET or f"{settings.ADMIN_PASSWORD}::nammaseolution-admin"
    return hashlib.sha256(base.encode("utf-8")).digest()


def _sign(expires_at: int) -> str:
    return hmac.new(
        _secret(), str(expires_at).encode("ascii"), hashlib.sha256
    ).hexdigest()


def verify_password(password: str) -> bool:
    """Constant-time comparison against the configured admin password.

    Leading/trailing whitespace in the submitted password is ignored so an
    accidental space (mobile keyboard, copy-paste) cannot reject a correct
    password.
    """
    return hmac.compare_digest((password or "").strip(), settings.ADMIN_PASSWORD)


def issue_token() -> dict:
    """Create a signed admin token valid for ADMIN_TOKEN_HOURS hours."""
    expires_at = int(time.time()) + settings.ADMIN_TOKEN_HOURS * 3600
    token = f"{expires_at}{TOKEN_SEPARATOR}{_sign(expires_at)}"
    return {"token": token, "expires_at": expires_at}


def _token_valid(token: str) -> bool:
    try:
        expires_s, signature = token.split(TOKEN_SEPARATOR, 1)
        expires_at = int(expires_s)
    except (AttributeError, ValueError):
        return False
    if time.time() > expires_at:
        return False
    return hmac.compare_digest(_sign(expires_at), signature)


def require_admin(x_admin_token: str | None = Header(default=None)) -> None:
    """FastAPI dependency: reject requests without a valid admin token."""
    if not x_admin_token or not _token_valid(x_admin_token):
        raise HTTPException(status_code=401, detail="Admin login required.")
