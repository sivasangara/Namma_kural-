"""Field validation shared by the API contracts and the auth layer.

Kept in one place so the same normalisation rules apply whether a value arrives
from a registration form, a login form or the report wizard.
"""
from __future__ import annotations

import re

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")
MOBILE_RE = re.compile(r"^[6-9][0-9]{9}$")  # Indian mobile numbers


def normalize_email(raw: str | None) -> str | None:
    value = (raw or "").strip().lower()
    if not value:
        return None
    if len(value) > 160 or not EMAIL_RE.match(value):
        return None
    return value


def normalize_mobile(raw: str | None) -> str | None:
    """Return a 10-digit Indian mobile number, or None if it is not one.

    Accepts "98765 43210", "+91-9876543210" and "09876543210"; rejects landlines
    and numbers that start with 0-5 so a typo cannot silently create an account
    nobody can log in to.
    """
    digits = re.sub(r"[^0-9]", "", raw or "")
    if digits.startswith("91") and len(digits) == 12:
        digits = digits[-10:]
    if digits.startswith("0") and len(digits) == 11:
        digits = digits[-10:]
    return digits if MOBILE_RE.match(digits) else None
