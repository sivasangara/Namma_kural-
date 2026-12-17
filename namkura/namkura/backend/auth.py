"""Authentication and role-based access control.

Real accounts, bcrypt password hashes, and HMAC-signed session tokens that
carry the account id, role and token version. Every privileged endpoint checks
the role on the backend — hiding a button is never the control.

Token format:  v1.<account_id>.<role>.<token_version>.<expiry>.<signature>

Roles come from `models.ROLES`. A client can never choose its own role:
registration always creates a `citizen`, and only an existing `admin` can
promote an account (see routes/admin.py).

The signing secret is `SECRET_KEY` (or the legacy `ADMIN_SECRET`) when set;
otherwise a random secret is generated once and kept in
`backend/.session_secret`. Tokens are therefore unpredictable and still
survive a restart, without being derivable from the admin password.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from database import get_db
from models import ROLE_ADMIN, ROLES, STAFF_ROLES, Account, utcnow
from validators import normalize_email

logger = logging.getLogger("nammaseolution.auth")

TOKEN_PREFIX = "v1"
TOKEN_SEPARATOR = "."
AUTH_HEADER = "X-Admin-Token"


# --------------------------------------------------------------------------
# Signing secret
# --------------------------------------------------------------------------
_secret_cache: bytes | None = None


def _load_secret() -> bytes:
    global _secret_cache
    if _secret_cache is not None:
        return _secret_cache

    configured = (settings.SECRET_KEY or settings.ADMIN_SECRET).strip()
    if configured:
        _secret_cache = hashlib.sha256(configured.encode("utf-8")).digest()
        return _secret_cache

    path = settings.SESSION_SECRET_FILE
    try:
        if path.exists():
            stored = path.read_text(encoding="utf-8").strip()
            if stored:
                _secret_cache = hashlib.sha256(stored.encode("utf-8")).digest()
                return _secret_cache
        generated = secrets.token_hex(32)
        path.write_text(generated, encoding="utf-8")
        try:
            path.chmod(0o600)
        except OSError:  # not supported on some platforms
            pass
        logger.info("Generated a session signing secret at %s", path.name)
        _secret_cache = hashlib.sha256(generated.encode("utf-8")).digest()
    except OSError as exc:
        logger.error("Cannot persist session secret (%s); using an in-memory one.", exc)
        _secret_cache = hashlib.sha256(secrets.token_bytes(32)).digest()
    return _secret_cache


def _sign(payload: str) -> str:
    return hmac.new(_load_secret(), payload.encode("utf-8"), hashlib.sha256).hexdigest()


# --------------------------------------------------------------------------
# Passwords
# --------------------------------------------------------------------------
def _prehash(password: str) -> bytes:
    """SHA-256 then base64 so any-length passphrases reach bcrypt intact."""
    return base64.b64encode(hashlib.sha256(password.encode("utf-8")).digest())


def hash_password(password: str) -> str:
    return bcrypt.hashpw(_prehash(password), bcrypt.gensalt(rounds=settings.BCRYPT_ROUNDS)).decode()


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password or not password_hash:
        return False
    try:
        return bcrypt.checkpw(_prehash(password), password_hash.encode("utf-8"))
    except ValueError:
        return False


# Hash of a random value, used to equalise timing when an identifier is unknown.
_DUMMY_HASH = hash_password(secrets.token_hex(16))


COMMON_PASSWORDS = {"nammasolution", "password", "qwertyuiop", "chennai", "administrator"}


def check_password_policy(password: str) -> str | None:
    """Return an error code, or None when the password is acceptable."""
    if len(password) < settings.PASSWORD_MIN_LENGTH:
        return "password_too_short"
    if len(password) > settings.PASSWORD_MAX_LENGTH:
        return "password_too_long"
    if password.strip() != password or not password.strip():
        return "password_blank"
    lowered = password.lower()
    if not any(ch.isdigit() for ch in password) or not any(ch.isalpha() for ch in password):
        return "password_needs_letter_and_number"
    # Trailing digits/punctuation do not make "password123" a strong choice.
    stem = re.sub(r"[^a-z]+$", "", lowered)
    if stem in COMMON_PASSWORDS or stem in (settings.ADMIN_PASSWORD or "").lower():
        return "password_too_common"
    return None


# --------------------------------------------------------------------------
# Sessions
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Session:
    account_id: int
    role: str
    token_version: int
    expires_at: int

    @property
    def is_staff(self) -> bool:
        return self.role in STAFF_ROLES


def issue_session(account: Account, remember: bool = False) -> dict:
    hours = settings.TOKEN_REMEMBER_HOURS if remember else settings.TOKEN_HOURS
    expires_at = int(time.time()) + hours * 3600
    payload = TOKEN_SEPARATOR.join(
        [TOKEN_PREFIX, str(account.id), account.role, str(account.token_version), str(expires_at)]
    )
    token = f"{payload}{TOKEN_SEPARATOR}{_sign(payload)}"
    return {"token": token, "expires_at": expires_at}


def decode_session(token: str) -> Session | None:
    try:
        prefix, account_id, role, token_version, expires_s, signature = token.split(
            TOKEN_SEPARATOR
        )
    except ValueError:
        return None
    if prefix != TOKEN_PREFIX or role not in ROLES:
        return None
    try:
        expires_at = int(expires_s)
        payload = TOKEN_SEPARATOR.join(
            [prefix, account_id, role, token_version, str(expires_at)]
        )
        parsed_id = int(account_id)
        parsed_version = int(token_version)
    except ValueError:
        return None
    if time.time() > expires_at:
        return None
    if not hmac.compare_digest(_sign(payload), signature):
        return None
    return Session(parsed_id, role, parsed_version, expires_at)


def load_account(db: Session, session: Session) -> Account | None:
    account = db.get(Account, session.account_id)
    if account is None or not account.is_active:
        return None
    if account.token_version != session.token_version:
        return None  # logged out or password changed since this token was issued
    if account.locked_until is not None and as_utc(account.locked_until) > utcnow():
        return None
    return account


def token_or_none(x_admin_token: str | None = Header(default=None)) -> str | None:
    return x_admin_token


def get_current_account(
    db: Session = Depends(get_db),
    raw_token: str | None = Depends(token_or_none),
) -> Account | None:
    """The signed-in account, or None. Never raises — use for optional auth."""
    if not raw_token:
        return None
    session = decode_session(raw_token)
    if session is None:
        return None
    return load_account(db, session)


def require_role(*roles: str):
    """Dependency factory: 401 when anonymous, 403 when the role is not allowed."""

    allowed = set(roles)

    def dependency(
        db: Session = Depends(get_db),
        raw_token: str | None = Depends(token_or_none),
    ) -> Account:
        if not raw_token:
            raise HTTPException(status_code=401, detail="login_required")
        session = decode_session(raw_token)
        if session is None:
            raise HTTPException(status_code=401, detail="session_expired")
        account = load_account(db, session)
        if account is None:
            raise HTTPException(status_code=401, detail="session_expired")
        if account.role not in allowed:
            raise HTTPException(status_code=403, detail="insufficient_role")
        return account

    return dependency


require_admin = require_role(ROLE_ADMIN)
require_staff = require_role(*STAFF_ROLES)
require_any_account = require_role(*ROLES)


# --------------------------------------------------------------------------
# Credentials + lockout
# --------------------------------------------------------------------------
def normalize_identifier(raw: str) -> tuple[str, str | None, str | None]:
    """Return (kind, email, mobile) for a login identifier.

    kind is "email", "mobile" or "text" (a username).
    """
    value = (raw or "").strip()
    email = normalize_email(value)
    if email:
        return ("email", email, None)
    digits = re.sub(r"[^0-9]", "", value)
    if digits and len(digits) in {10, 11, 12}:
        # "+91 98765 43210", "919876543210" and "09876543210" all mean the same
        # number, so compare on the last 10 digits and let the stricter
        # mobile/username check decide whether it is a valid one.
        return ("mobile", None, digits[-10:])
    return ("text", None, None)


def find_account(db: Session, identifier: str) -> Account | None:
    kind, email, mobile = normalize_identifier(identifier)
    if kind == "email" and email:
        return db.scalar(select(Account).where(Account.email == email))
    if kind == "mobile" and mobile:
        return db.scalar(select(Account).where(Account.mobile == mobile))
    text_key = (identifier or "").strip().lower()
    if not text_key:
        return None
    return db.scalar(select(Account).where(Account.username == text_key))


def as_utc(value: datetime) -> datetime:
    """Columns store naive UTC datetimes; make them comparable."""
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def is_locked(account: Account) -> bool:
    return account.locked_until is not None and as_utc(account.locked_until) > utcnow()


def register_login_failure(db: Session, account: Account) -> None:
    account.failed_login_count = (account.failed_login_count or 0) + 1
    if account.failed_login_count >= settings.LOGIN_MAX_ATTEMPTS:
        account.locked_until = utcnow() + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
        account.failed_login_count = 0
        logger.warning("Account %s locked after repeated failed logins.", account.id)
    db.commit()


def note_login_success(db: Session, account: Account) -> None:
    account.failed_login_count = 0
    account.locked_until = None
    account.last_login_at = utcnow()
    db.commit()


def authenticate(db: Session, identifier: str, password: str) -> tuple[Account | None, str | None]:
    """Return (account, error_code). The error code is what the client shows."""
    account = find_account(db, identifier)
    if account is None:
        # Burn the same bcrypt work factor as a real check, so response time
        # does not reveal whether the identifier exists.
        verify_password(password or f"nomatch{time.time()}", _DUMMY_HASH)
        return None, "invalid_credentials"
    if is_locked(account):
        return None, "account_locked"
    if not account.is_active or not account.password_hash:
        return None, "account_disabled"
    if not verify_password(password or "", account.password_hash):
        register_login_failure(db, account)
        return None, "invalid_credentials"
    note_login_success(db, account)
    return account, None


# --------------------------------------------------------------------------
# Request helpers
# --------------------------------------------------------------------------
def client_ip(request: Request) -> str:
    """Best-effort client address for rate limiting and the audit trail."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded:
        return forwarded.split(",")[0].strip()[:60]
    return (request.client.host if request.client else "unknown")[:60]


def hash_token(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def new_opaque_token() -> str:
    return secrets.token_urlsafe(32)


def language_or_default(raw: str | None) -> str:
    value = (raw or "en").strip().lower()[:2]
    return value if value in ("en", "ta") else "en"


def public_view(account: Account) -> dict:
    """What the frontend may know about the signed-in account. No secrets."""
    return {
        "id": account.id,
        "display_name": account.display_name,
        "role": account.role,
        "preferred_language": account.preferred_language,
        "is_verified": account.is_verified,
        "email": account.email,
        "mobile": account.mobile,
        "username": account.username,
        # Notification consent, so the account page can show the real state
        # instead of a toggle that always reads "on".
        "notify_email": bool(account.notify_email),
        "sms_consent_at": account.sms_consent_at,
    }
