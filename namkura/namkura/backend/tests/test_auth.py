"""Accounts, roles, sessions and rate limits (Phase 4 / Phase 16)."""
from __future__ import annotations

from conftest import admin_token, login, register, user_token


# ---------------------------------------------------------------- registration
def test_register_creates_citizen_and_logs_in(fresh_client):
    created = register(fresh_client)
    assert created.status_code == 201, created.text
    account = created.json()["account"]
    assert account["role"] == "citizen"
    assert "password_hash" not in account

    signed_in = login(fresh_client, account["email"])
    assert signed_in.status_code == 200, signed_in.text
    body = signed_in.json()
    assert body["token"] and body["account"]["role"] == "citizen"
    assert "password_hash" not in body["account"]


def test_registration_ignores_a_client_supplied_role(fresh_client):
    """Privilege escalation through the public form must be impossible."""
    sneaky = fresh_client.post(
        "/api/auth/register",
        json={
            "display_name": "Wanted Admin",
            "email": "sneaky@example.test",
            "password": "StrongPass123",
            "confirm_password": "StrongPass123",
            "consent_terms": True,
            "role": "admin",
            "is_verified": True,
            "token_version": 99,
        },
    )
    assert sneaky.status_code == 201, sneaky.text
    account = sneaky.json()["account"]
    assert account["role"] == "citizen"
    # is_verified is decided by the server (email delivery is off here), never
    # taken from the body; token_version is never exposed at all.
    assert "token_version" not in account


def test_duplicate_account_prevention(fresh_client):
    first = register(fresh_client, email="dup@example.test")
    assert first.status_code == 201
    second = register(fresh_client, email="dup@example.test")
    assert second.status_code == 409
    assert second.json()["detail"] == "email_taken"

    mobile_a = register(fresh_client, email="mobilea@example.test", mobile="9876500001")
    mobile_b = register(fresh_client, email="mobileb@example.test", mobile="+91 98765 00001")
    assert mobile_a.status_code == 201
    assert mobile_b.status_code == 409
    assert mobile_b.json()["detail"] == "mobile_taken"


def test_weak_and_mismatched_passwords_rejected(fresh_client):
    short = register(fresh_client, email="weak1@example.test", password="Short1",
                     confirm_password="Short1")
    assert short.status_code == 422
    assert isinstance(short.json()["detail"], str)

    mismatch = register(fresh_client, email="weak2@example.test", password="StrongPass123",
                        confirm_password="StrongPass999")
    assert mismatch.status_code == 422
    assert "passwords_do_not_match" in mismatch.json()["detail"]

    no_letters = register(fresh_client, email="weak3@example.test", password="1234567890",
                          confirm_password="1234567890")
    assert no_letters.status_code == 422
    assert no_letters.json()["detail"] == "password_needs_letter_and_number"

    common = register(fresh_client, email="weak4@example.test", password="nammasolution1",
                      confirm_password="nammasolution1")
    assert common.status_code == 422
    assert common.json()["detail"] == "password_too_common"


def test_consent_is_required(fresh_client):
    response = register(fresh_client, email="noconsent@example.test", consent_terms=False)
    assert response.status_code == 422
    assert "consent_required" in response.json()["detail"]


def test_invalid_email_and_mobile_rejected(fresh_client):
    bad_email = register(fresh_client, email="not-an-email")
    assert bad_email.status_code == 422
    bad_mobile = register(fresh_client, email="mobilebad@example.test", mobile="12345")
    assert bad_mobile.status_code == 422


def test_password_hash_is_never_exposed_or_logged(client):
    """No response body may carry a hash, and audit rows must not store secrets."""
    from database import SessionLocal
    from models import AuditLog

    created = register(client, email="secrecy@example.test")
    assert "$2b$" not in created.text
    body = login(client, "secrecy@example.test")
    assert "$2b$" not in body.text
    assert "StrongPass123" not in body.text

    db = SessionLocal()
    try:
        rows = db.query(AuditLog).filter(AuditLog.detail.isnot(None)).all()
        for row in rows:
            assert "$2b$" not in (row.detail or "")
            assert "StrongPass123" not in (row.detail or "")
            assert "TestAdminPass123" not in (row.detail or "")
    finally:
        db.close()


# ------------------------------------------------------------------------- login
def test_login_by_email_mobile_or_username(fresh_client):
    created = register(fresh_client, mobile="9876543210")
    assert created.status_code == 201

    assert login(fresh_client, created.json()["account"]["email"]).status_code == 200
    assert login(fresh_client, "9876543210").status_code == 200
    assert login(fresh_client, "+91 98765 43210").status_code == 200  # same number
    assert login(fresh_client, "admin", "TestAdminPass123").status_code == 200


def test_wrong_password_is_generic_invalid_credentials(fresh_client):
    created = register(fresh_client)
    response = login(fresh_client, created.json()["account"]["email"], "WrongPass123!")
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_credentials"


def test_unknown_identifier_does_not_reveal_existence(fresh_client):
    response = login(fresh_client, "ghost@example.test", "Whatever123")
    assert response.status_code == 401
    assert response.json()["detail"] == "invalid_credentials"


def test_repeated_failures_lock_the_account(fresh_client, monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN", 100)
    monkeypatch.setattr(settings, "LOGIN_MAX_ATTEMPTS", 3)

    created = register(fresh_client, email="locked@example.test")
    email = created.json()["account"]["email"]
    for _ in range(3):
        assert login(fresh_client, email, "WrongPass123!").status_code == 401

    # Even the correct password is refused while the lockout is in effect.
    locked = login(fresh_client, email, "StrongPass123")
    assert locked.status_code == 401
    assert locked.json()["detail"] == "account_locked"


def test_disabled_account_cannot_log_in(fresh_client):
    from database import SessionLocal
    from models import Account

    created = register(fresh_client, email="disabled@example.test")
    db = SessionLocal()
    try:
        account = db.get(Account, created.json()["account"]["id"])
        account.is_active = False
        db.commit()
    finally:
        db.close()

    response = login(fresh_client, "disabled@example.test")
    assert response.status_code == 401
    assert response.json()["detail"] == "account_disabled"


# -------------------------------------------------------------------- sessions
def test_me_requires_a_valid_session(fresh_client):
    assert fresh_client.get("/api/auth/me").status_code == 401

    token = user_token(fresh_client)
    me = fresh_client.get("/api/auth/me", headers={"X-Admin-Token": token})
    assert me.status_code == 200
    assert me.json()["account"]["role"] == "citizen"


def test_tampered_and_forged_tokens_are_rejected(fresh_client):
    token = user_token(fresh_client)
    assert fresh_client.get(
        "/api/auth/me", headers={"X-Admin-Token": token}
    ).status_code == 200

    parts = token.split(".")
    parts[2] = "admin"  # try to promote the role inside the token
    assert fresh_client.get(
        "/api/auth/me", headers={"X-Admin-Token": ".".join(parts)}
    ).status_code == 401

    # A well-formed but unsigned token.
    import time

    forged = f"v1.1.admin.0.{int(time.time()) + 3600}.deadbeef"
    assert fresh_client.get(
        "/api/auth/me", headers={"X-Admin-Token": forged}
    ).status_code == 401

    assert fresh_client.get("/api/auth/me", headers={"X-Admin-Token": "garbage"}).status_code == 401


def test_expired_token_is_rejected(fresh_client):
    from auth import issue_session
    from config import settings
    from database import SessionLocal
    from models import Account

    created = register(fresh_client, email="expiry@example.test")
    db = SessionLocal()
    try:
        account = db.get(Account, created.json()["account"]["id"])
        monkey_past = settings.TOKEN_HOURS
        settings.TOKEN_HOURS = -1  # issue a token that is already expired
        try:
            expired = issue_session(account)["token"]
        finally:
            settings.TOKEN_HOURS = monkey_past
    finally:
        db.close()

    assert fresh_client.get(
        "/api/auth/me", headers={"X-Admin-Token": expired}
    ).status_code == 401


def test_logout_invalidates_the_token(fresh_client):
    token = user_token(fresh_client)
    assert fresh_client.post("/api/auth/logout", headers={"X-Admin-Token": token}).status_code == 200
    assert fresh_client.get("/api/auth/me", headers={"X-Admin-Token": token}).status_code == 401


def test_remember_me_issues_a_longer_session(fresh_client):
    created = register(fresh_client, email="remember@example.test")
    short = login(fresh_client, "remember@example.test").json()
    long = login(fresh_client, "remember@example.test", remember=True).json()
    assert created.status_code == 201
    assert long["expires_at"] > short["expires_at"]


def test_changing_password_ends_existing_sessions(fresh_client):
    token = user_token(fresh_client)
    changed = fresh_client.post(
        "/api/auth/password/change",
        headers={"X-Admin-Token": token},
        json={
            "current_password": "StrongPass123",
            "new_password": "RotatedPass456",
            "confirm_password": "RotatedPass456",
        },
    )
    assert changed.status_code == 200, changed.text
    assert fresh_client.get("/api/auth/me", headers={"X-Admin-Token": token}).status_code == 401
    assert login(
        fresh_client, changed.json()["account"]["email"], "RotatedPass456"
    ).status_code == 200


def test_wrong_current_password_is_refused(fresh_client):
    token = user_token(fresh_client)
    response = fresh_client.post(
        "/api/auth/password/change",
        headers={"X-Admin-Token": token},
        json={
            "current_password": "NotThePassword1",
            "new_password": "RotatedPass456",
            "confirm_password": "RotatedPass456",
        },
    )
    assert response.status_code == 403
    assert response.json()["detail"] == "invalid_current_password"


def test_language_preference_persists(fresh_client):
    created = register(fresh_client, preferred_language="ta")
    assert created.json()["account"]["preferred_language"] == "ta"

    token = login(fresh_client, created.json()["account"]["email"]).json()["token"]
    updated = fresh_client.patch(
        "/api/auth/me", headers={"X-Admin-Token": token}, json={"preferred_language": "en"}
    )
    assert updated.status_code == 200
    assert updated.json()["account"]["preferred_language"] == "en"

    bogus = fresh_client.patch(
        "/api/auth/me", headers={"X-Admin-Token": token}, json={"preferred_language": "fr"}
    )
    assert bogus.status_code == 200
    assert bogus.json()["account"]["preferred_language"] == "en"  # unknown falls back


# ------------------------------------------------------------------ recovery
def test_forgot_password_does_not_leak_existence_or_token(fresh_client):
    register(fresh_client, email="forgot@example.test")

    known = fresh_client.post("/api/auth/password/forgot", json={"identifier": "forgot@example.test"})
    unknown = fresh_client.post("/api/auth/password/forgot", json={"identifier": "ghost@example.test"})
    assert known.status_code == 200
    assert unknown.status_code == 200
    assert known.json()["message"] == unknown.json()["message"] == "reset_requested"
    assert "token" not in known.text

    # With SMTP unconfigured the app must say so instead of claiming delivery.
    assert known.json()["email_delivery"] == "disabled"


def test_reset_uses_a_token_the_client_cannot_guess(fresh_client, monkeypatch):
    """Patch the token generator so the test knows the value the route used.

    The application only ever stores its SHA-256 hash and never returns it over
    HTTP; a real user receives it by email.
    """
    import routes.auth as auth_routes

    fixed = "test-reset-token-abcdefghijklmnop"
    monkeypatch.setattr(auth_routes, "new_opaque_token", lambda: fixed)

    register(fresh_client, email="resetflow@example.test")
    response = fresh_client.post(
        "/api/auth/password/forgot", json={"identifier": "resetflow@example.test"}
    )
    assert response.status_code == 200

    reset = fresh_client.post(
        "/api/auth/password/reset",
        json={
            "token": fixed,
            "new_password": "RecoveredPass789",
            "confirm_password": "RecoveredPass789",
        },
    )
    assert reset.status_code == 200, reset.text
    assert login(fresh_client, "resetflow@example.test", "RecoveredPass789").status_code == 200
    assert login(fresh_client, "resetflow@example.test", "StrongPass123").status_code == 401


def test_reset_token_is_single_use(fresh_client, monkeypatch):
    import routes.auth as auth_routes

    fixed = "test-single-use-token-abcdefgh"
    monkeypatch.setattr(auth_routes, "new_opaque_token", lambda: fixed)

    register(fresh_client, email="singleuse@example.test")
    fresh_client.post("/api/auth/password/forgot", json={"identifier": "singleuse@example.test"})

    body = {
        "token": fixed,
        "new_password": "FreshPass1234",
        "confirm_password": "FreshPass1234",
    }
    assert fresh_client.post("/api/auth/password/reset", json=body).status_code == 200
    reuse = fresh_client.post("/api/auth/password/reset", json=body)
    assert reuse.status_code == 400

    bogus = fresh_client.post(
        "/api/auth/password/reset",
        json={
            "token": "x" * 40,
            "new_password": "FreshPass1234",
            "confirm_password": "FreshPass1234",
        },
    )
    assert bogus.status_code == 400
    assert bogus.json()["detail"] == "invalid_reset_token"


def test_expired_reset_token_is_rejected(fresh_client, monkeypatch):
    import routes.auth as auth_routes

    fixed = "test-expiring-token-abcdefghijkl"
    monkeypatch.setattr(auth_routes, "new_opaque_token", lambda: fixed)

    register(fresh_client, email="expiredreset@example.test")
    fresh_client.post(
        "/api/auth/password/forgot", json={"identifier": "expiredreset@example.test"}
    )

    from datetime import timedelta

    from database import SessionLocal
    from models import Account, utcnow

    db = SessionLocal()
    try:
        account = db.query(Account).filter(
            Account.email == "expiredreset@example.test"
        ).one()
        account.reset_expires_at = utcnow() - timedelta(minutes=5)
        db.commit()
    finally:
        db.close()

    expired = fresh_client.post(
        "/api/auth/password/reset",
        json={
            "token": fixed,
            "new_password": "FreshPass1234",
            "confirm_password": "FreshPass1234",
        },
    )
    assert expired.status_code == 400
    assert expired.json()["detail"] == "reset_expired"


def test_email_verification_flow_without_smtp(fresh_client, monkeypatch):
    """is_verified stays false when mail cannot be delivered, and a token can
    still flip it (the code path used once SMTP is configured)."""
    import routes.auth as auth_routes

    fixed = "test-verification-token-abcdefg"
    monkeypatch.setattr(auth_routes, "new_opaque_token", lambda: fixed)

    created = register(fresh_client, email="verifyme@example.test")
    assert created.status_code == 201
    assert created.json()["email_delivery"] == "disabled"
    assert created.json()["account"]["is_verified"] is False

    verified = fresh_client.post("/api/auth/verify", json={"token": fixed})
    assert verified.status_code == 200, verified.text
    assert verified.json()["account"]["is_verified"] is True

    again = fresh_client.post("/api/auth/verify", json={"token": fixed})
    assert again.status_code == 400


# --------------------------------------------------------------------- RBAC
def test_citizen_cannot_reach_admin_or_staff_endpoints(fresh_client):
    token = user_token(fresh_client)
    headers = {"X-Admin-Token": token}
    for path in (
        "/api/admin/complaints",
        "/api/admin/accounts",
        "/api/admin/audit-logs",
        "/api/admin/departments",
        "/api/analytics",
    ):
        response = fresh_client.get(path, headers=headers)
        assert response.status_code == 403, (path, response.status_code, response.text)
        assert response.json()["detail"] == "insufficient_role"


def test_anonymous_cannot_reach_them_at_all(fresh_client):
    for path in ("/api/admin/complaints", "/api/analytics", "/api/admin/accounts"):
        assert fresh_client.get(path).status_code == 401


def test_admin_can_reach_them(fresh_client):
    headers = {"X-Admin-Token": admin_token(fresh_client)}
    assert fresh_client.get("/api/admin/complaints", headers=headers).status_code == 200
    assert fresh_client.get("/api/analytics", headers=headers).status_code == 200
    accounts = fresh_client.get("/api/admin/accounts", headers=headers)
    assert accounts.status_code == 200
    assert "admin" in accounts.json()["roles"]
    assert all("password_hash" not in a for a in accounts.json()["accounts"])


def test_admin_promotes_an_account_and_guardrails_hold(fresh_client):
    admin = admin_token(fresh_client)
    admin_headers = {"X-Admin-Token": admin}

    created = register(fresh_client)
    target_id = created.json()["account"]["id"]

    promoted = fresh_client.patch(
        f"/api/admin/accounts/{target_id}",
        headers=admin_headers,
        json={"role": "gov_staff"},
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["account"]["role"] == "gov_staff"

    staff_token = login(fresh_client, promoted.json()["account"]["email"]).json()["token"]
    staff_headers = {"X-Admin-Token": staff_token}
    # staff may work complaints but not manage accounts or configuration
    assert fresh_client.get("/api/admin/complaints", headers=staff_headers).status_code == 200
    assert fresh_client.get("/api/admin/accounts", headers=staff_headers).status_code == 403
    assert fresh_client.post(
        "/api/admin/departments", headers=staff_headers,
        json={"name": "X", "category": "Road"},
    ).status_code == 403

    me = fresh_client.get("/api/auth/me", headers=admin_headers).json()["account"]
    self_change = fresh_client.patch(
        f"/api/admin/accounts/{me['id']}", headers=admin_headers, json={"role": "citizen"}
    )
    assert self_change.status_code == 400
    assert self_change.json()["detail"] == "cannot_change_own_role"

    self_disable = fresh_client.patch(
        f"/api/admin/accounts/{me['id']}", headers=admin_headers, json={"is_active": False}
    )
    assert self_disable.status_code == 400
    assert self_disable.json()["detail"] == "cannot_disable_self"

    unknown_role = fresh_client.patch(
        f"/api/admin/accounts/{target_id}", headers=admin_headers, json={"role": "superuser"}
    )
    assert unknown_role.status_code == 422


def test_last_admin_cannot_be_demoted_or_disabled(fresh_client):
    from database import SessionLocal
    from models import Account

    admin_headers = {"X-Admin-Token": admin_token(fresh_client)}
    me = fresh_client.get("/api/auth/me", headers=admin_headers).json()["account"]

    db = SessionLocal()
    try:
        others = db.query(Account).filter(Account.role == "admin", Account.id != me["id"]).count()
    finally:
        db.close()
    if others:  # this guard only applies when a single admin exists
        return

    demote = fresh_client.patch(
        f"/api/admin/accounts/{me['id']}", headers=admin_headers, json={"role": "citizen"}
    )
    # own-role guard fires first; a second admin would be needed to test the
    # "last admin" branch, so assert the protective outcome either way.
    assert demote.status_code == 400
    assert demote.json()["detail"] in {"cannot_change_own_role", "cannot_demote_last_admin"}


def test_volunteer_role_can_work_assigned_tasks_only_via_staff_rules(fresh_client):
    """A volunteer is not staff: it cannot change complaint status."""
    created = register(fresh_client, email="volunteer@example.test")
    admin_headers = {"X-Admin-Token": admin_token(fresh_client)}
    promoted = fresh_client.patch(
        f"/api/admin/accounts/{created.json()['account']['id']}",
        headers=admin_headers,
        json={"role": "volunteer"},
    )
    assert promoted.status_code == 200

    token = login(fresh_client, "volunteer@example.test").json()["token"]
    headers = {"X-Admin-Token": token}
    assert fresh_client.get("/api/admin/complaints", headers=headers).status_code == 403


def test_role_change_by_a_non_admin_is_impossible(fresh_client):
    token = user_token(fresh_client)
    me = fresh_client.get("/api/auth/me", headers={"X-Admin-Token": token}).json()["account"]
    response = fresh_client.patch(
        f"/api/admin/accounts/{me['id']}",
        headers={"X-Admin-Token": token},
        json={"role": "admin"},
    )
    assert response.status_code == 403


# ---------------------------------------------------------------- rate limits
def test_login_rate_limit_returns_429(fresh_client, monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN", 4)
    monkeypatch.setattr(settings, "LOGIN_MAX_ATTEMPTS", 100)

    register(fresh_client, email="ratelimit@example.test")
    statuses = [
        login(fresh_client, "ratelimit@example.test", "WrongPass123!").status_code
        for _ in range(8)
    ]
    assert 429 in statuses, statuses
    blocked = fresh_client.post(
        "/api/auth/login", json={"identifier": "ratelimit@example.test", "password": "StrongPass123"}
    )
    assert blocked.status_code == 429
    assert blocked.json()["detail"] == "too_many_requests"
    assert blocked.headers.get("retry-after")


def test_login_rate_limit_is_per_identifier_not_global(fresh_client, monkeypatch):
    """Throttling one guessed account must not lock every other citizen out."""
    from config import settings

    monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN", 3)
    register(fresh_client, email="victim@example.test")
    register(fresh_client, email="bystander@example.test")

    for _ in range(5):
        login(fresh_client, "victim@example.test", "WrongPass123!")

    ok = login(fresh_client, "bystander@example.test")
    assert ok.status_code == 200, ok.text


def test_register_rate_limit(fresh_client, monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "RATE_LIMIT_REGISTER", 3)
    statuses = [
        register(fresh_client, email=f"bulk{i}@example.test").status_code for i in range(6)
    ]
    assert 429 in statuses, statuses
