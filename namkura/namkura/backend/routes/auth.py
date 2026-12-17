"""Account endpoints: register, login, session, verification, password recovery.

Roles are never accepted from the client. Registration creates a `citizen`;
promotion to staff roles happens only through an authenticated admin
(`routes/admin.py`). Passwords are bcrypt-hashed and only the hash is stored.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from auth import (
    as_utc,
    authenticate,
    check_password_policy,
    client_ip,
    find_account,
    hash_password,
    hash_token,
    issue_session,
    language_or_default,
    new_opaque_token,
    normalize_identifier,
    public_view,
    require_any_account,
    verify_password,
)
from config import settings
from database import get_db
from models import ROLE_CITIZEN, Account, User, utcnow
from schemas import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileUpdate,
    RegisterRequest,
    ResetPasswordRequest,
    VerifyAccountRequest,
)
from services import audit, email, rate_limit
from validators import normalize_email, normalize_mobile

logger = logging.getLogger("nammaseolution.auth.routes")

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _fail(code: str, status: int = 400) -> HTTPException:
    """Errors carry a stable code; the frontend renders it in Tamil or English."""
    return HTTPException(status_code=status, detail=code)


def _policy_or_raise(password: str) -> None:
    code = check_password_policy(password)
    if code:
        raise _fail(code, 422)


def _link_profile(db: Session, email_addr: str | None, mobile: str | None, name: str) -> int | None:
    """Attach the account to an existing citizen contact record when the mobile
    number or email already has one, so a person's earlier anonymous reports and
    their new account are recognisably the same citizen.

    Returns the `users.id`, or None when there is no real contact detail to
    record — an email-only registration must not invent a mobile number.
    """
    existing: User | None = None
    if mobile:
        existing = db.scalar(select(User).where(User.mobile == mobile))
    if existing is None and email_addr:
        existing = db.scalar(select(User).where(User.email == email_addr).limit(1))
    if existing is not None:
        if not existing.email and email_addr:
            existing.email = email_addr
        db.flush()
        return existing.id
    if not mobile:
        return None
    created = User(name=name[:160], mobile=mobile, email=email_addr)
    db.add(created)
    db.flush()
    return created.id


# --------------------------------------------------------------------------
# Register
# --------------------------------------------------------------------------
@router.post("/register", status_code=201)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)):
    rate_limit.enforce(request, "register", settings.RATE_LIMIT_REGISTER)

    email_addr = normalize_email(payload.email)
    mobile = normalize_mobile(payload.mobile)
    _policy_or_raise(payload.password)

    if payload.email and not email_addr:
        raise _fail("invalid_email", 422)
    if payload.mobile and not mobile:
        raise _fail("invalid_mobile", 422)

    if email_addr and db.scalar(select(Account).where(Account.email == email_addr)):
        raise _fail("email_taken", 409)
    if mobile and db.scalar(select(Account).where(Account.mobile == mobile)):
        raise _fail("mobile_taken", 409)

    account = Account(
        display_name=payload.display_name.strip()[:160],
        email=email_addr,
        mobile=mobile,
        password_hash=hash_password(payload.password),
        role=ROLE_CITIZEN,  # never taken from the request body
        preferred_language=language_or_default(payload.preferred_language),
        is_active=True,
        consent_terms_at=utcnow(),
    )
    account.user_id = _link_profile(db, email_addr, mobile, account.display_name)

    delivery = None
    if email_addr:
        # The token is always created when an address is on file, so an
        # operator can complete verification later; send() reports honestly
        # whether a mail server actually accepted the message.
        token = new_opaque_token()
        account.verification_token_hash = hash_token(token)
        account.verification_expires_at = utcnow() + timedelta(
            hours=settings.VERIFY_TOKEN_HOURS
        )
        account.is_verified = False
        link = f"{settings.PUBLIC_SITE_URL.rstrip('/')}/verify.html?token={token}"
        subject, body = email.verification_email(account.display_name, link)
        delivery = email.send(email_addr, subject, body)
    else:
        account.is_verified = True  # mobile-only account, nothing to confirm

    db.add(account)
    db.commit()
    db.refresh(account)

    audit.record(
        db,
        action="account.register",
        account=account,
        entity_type="account",
        entity_id=account.id,
        detail={"role": account.role, "email_delivery": delivery},
        ip=client_ip(request),
    )

    return {
        "account": public_view(account),
        "message": "registered",
        "email_delivery": delivery,
    }


@router.post("/verify")
def verify_account(payload: VerifyAccountRequest, request: Request, db: Session = Depends(get_db)):
    rate_limit.enforce(request, "verify", settings.RATE_LIMIT_PASSWORD_RESET)
    token_hash = hash_token(payload.token.strip())
    account = db.scalar(select(Account).where(Account.verification_token_hash == token_hash))
    if account is None:
        raise _fail("invalid_verification_token", 400)
    if account.verification_expires_at is None or as_utc(
        account.verification_expires_at
    ) < utcnow():
        raise _fail("verification_expired", 400)

    account.is_verified = True
    account.verification_token_hash = None
    account.verification_expires_at = None
    db.commit()
    audit.record(
        db, action="account.verified", account=account,
        entity_type="account", entity_id=account.id, ip=client_ip(request),
    )
    return {"message": "email_verified", "account": public_view(account)}


# --------------------------------------------------------------------------
# Login / logout / session
# --------------------------------------------------------------------------
@router.post("/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)):
    rate_limit.enforce(
        request, "login", settings.RATE_LIMIT_LOGIN, extra_key=payload.identifier
    )

    account, error = authenticate(db, payload.identifier, payload.password)
    if account is None:
        audit.record(
            db,
            action=f"login.failed.{error}",
            detail={"identifier_kind": normalize_identifier(payload.identifier)[0]},
            ip=client_ip(request),
        )
        raise _fail(error or "invalid_credentials", 401)

    issued = issue_session(account, remember=payload.remember)
    audit.record(
        db, action="login.success", account=account,
        entity_type="account", entity_id=account.id, ip=client_ip(request),
    )
    return {
        "token": issued["token"],
        "expires_at": issued["expires_at"],
        "account": public_view(account),
        "message": "logged_in",
    }


@router.post("/logout")
def logout(
    request: Request,
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
):
    # Rotating the token version invalidates every issued session token for
    # this account, so a copied token cannot outlive a logout.
    account.token_version = (account.token_version or 0) + 1
    db.commit()
    audit.record(
        db, action="logout", account=account,
        entity_type="account", entity_id=account.id, ip=client_ip(request),
    )
    return {"message": "logged_out"}


@router.get("/me")
def me(account: Account = Depends(require_any_account)):
    return {"account": public_view(account)}


@router.patch("/me")
def update_me(
    payload: ProfileUpdate,
    request: Request,
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
):
    if payload.display_name is not None:
        account.display_name = payload.display_name.strip()[:160]
    if payload.preferred_language is not None:
        account.preferred_language = language_or_default(payload.preferred_language)

    consent = {}
    if payload.notify_email is not None:
        account.notify_email = bool(payload.notify_email)
        consent["notify_email"] = account.notify_email
    if payload.sms_consent is not None:
        # The stamp is the evidence that the owner asked for SMS. Withdrawing
        # the consent clears it, so the next send finds no opt-in.
        account.sms_consent_at = utcnow() if payload.sms_consent else None
        consent["sms_consent"] = bool(payload.sms_consent)

    db.commit()
    db.refresh(account)
    audit.record(
        db, action="account.profile_updated", account=account,
        entity_type="account", entity_id=account.id,
        detail=consent or None, ip=client_ip(request),
    )
    return {"account": public_view(account)}


# --------------------------------------------------------------------------
# Password change / recovery
# --------------------------------------------------------------------------
@router.post("/password/change")
def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
):
    rate_limit.enforce(request, "password_change", settings.RATE_LIMIT_PASSWORD_RESET)
    if not verify_password(payload.current_password, account.password_hash):
        audit.record(
            db, action="password.change.failed", account=account,
            entity_type="account", entity_id=account.id, ip=client_ip(request),
        )
        raise _fail("invalid_current_password", 403)
    _policy_or_raise(payload.new_password)

    account.password_hash = hash_password(payload.new_password)
    account.token_version = (account.token_version or 0) + 1
    db.commit()
    audit.record(
        db, action="password.changed", account=account,
        entity_type="account", entity_id=account.id, ip=client_ip(request),
    )
    return {"message": "password_changed", "account": public_view(account)}


@router.post("/password/forgot")
def forgot_password(payload: ForgotPasswordRequest, request: Request, db: Session = Depends(get_db)):
    rate_limit.enforce(
        request, "forgot", settings.RATE_LIMIT_PASSWORD_RESET, extra_key=payload.identifier
    )
    account = find_account(db, payload.identifier)

    if account is None:
        # Identical response either way: this endpoint must not confirm which
        # identifiers have accounts.
        audit.record(
            db, action="password.reset.requested_unknown_identifier",
            ip=client_ip(request),
        )
        return {"message": "reset_requested"}

    token = new_opaque_token()
    account.reset_token_hash = hash_token(token)
    account.reset_expires_at = utcnow() + timedelta(hours=settings.RESET_TOKEN_HOURS)
    db.commit()
    audit.record(
        db, action="password.reset.requested", account=account,
        entity_type="account", entity_id=account.id, ip=client_ip(request),
    )

    delivery = email.DISABLED
    if account.email:
        link = f"{settings.PUBLIC_SITE_URL.rstrip('/')}/reset.html?token={token}"
        subject, body = email.reset_email(
            account.display_name, link, settings.RESET_TOKEN_HOURS * 60
        )
        delivery = email.send(account.email, subject, body)

    # Never return the token over HTTP: possession of the email is the proof.
    return {
        "message": "reset_requested",
        "email_delivery": delivery,
        "expires_in_minutes": settings.RESET_TOKEN_HOURS * 60,
    }


@router.post("/password/reset")
def reset_password(payload: ResetPasswordRequest, request: Request, db: Session = Depends(get_db)):
    rate_limit.enforce(request, "reset", settings.RATE_LIMIT_PASSWORD_RESET)
    token_hash = hash_token(payload.token.strip())
    account = db.scalar(select(Account).where(Account.reset_token_hash == token_hash))
    if account is None:
        raise _fail("invalid_reset_token", 400)
    if account.reset_expires_at is None or as_utc(account.reset_expires_at) < utcnow():
        raise _fail("reset_expired", 400)
    _policy_or_raise(payload.new_password)

    account.password_hash = hash_password(payload.new_password)
    account.reset_token_hash = None
    account.reset_expires_at = None
    account.failed_login_count = 0
    account.locked_until = None
    account.token_version = (account.token_version or 0) + 1  # old sessions end
    account.is_active = True
    db.commit()
    audit.record(
        db, action="password.reset.completed", account=account,
        entity_type="account", entity_id=account.id, ip=client_ip(request),
    )
    return {"message": "password_reset"}
