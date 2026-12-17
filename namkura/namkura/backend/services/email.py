"""Outbound email for account verification and password recovery.

Disabled until SMTP is configured (`EMAIL_ENABLED=1` plus `SMTP_HOST`), so the
API can tell the truth: nothing is "sent" unless a mail server accepted it.
Verification and reset tokens are still created and hashed when email is off —
an operator with database access can hand a token to a user — which keeps the
code path identical once SMTP is configured.
"""
from __future__ import annotations

import logging
import smtplib
import ssl
from email.message import EmailMessage

from config import settings

logger = logging.getLogger("nammaseolution.email")

# Status values the routes report to the client.
DISABLED = "disabled"
SENT = "sent"
FAILED = "failed"


def is_configured() -> bool:
    return bool(settings.EMAIL_ENABLED and settings.SMTP_HOST and settings.MAIL_FROM)


def send(to: str, subject: str, body: str, timeout: float = 8.0) -> str:
    """Send one plain-text mail. Returns SENT, FAILED or DISABLED."""
    if not is_configured():
        return DISABLED
    if not to or "@" not in to:
        return FAILED

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = settings.MAIL_FROM
    message["To"] = to
    message.set_content(body)

    try:
        context = ssl.create_default_context()
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=timeout) as smtp:
            if settings.SMTP_USE_TLS:
                smtp.starttls(context=context)
            if settings.SMTP_USERNAME:
                smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            smtp.send_message(message)
        return SENT
    except Exception as exc:  # smtplib raises many transport-level errors
        logger.error("Email to %s failed: %s", to, exc)
        return FAILED


def verification_email(name: str, link: str) -> tuple[str, str]:
    subject = "Confirm your Namma Kural account"
    body = (
        f"Hello {name},\n\n"
        "Confirm this email address to finish setting up your Namma Kural "
        "account:\n\n"
        f"{link}\n\n"
        "If you did not create this account, ignore this message.\n"
    )
    return subject, body


def reset_email(name: str, link: str, minutes: int) -> tuple[str, str]:
    subject = "Reset your Namma Kural password"
    body = (
        f"Hello {name},\n\n"
        "Use this link to choose a new password. It expires in "
        f"{minutes} minutes and can be used once.\n\n"
        f"{link}\n\n"
        "If you did not request this, no action is needed — your current "
        "password stays unchanged.\n"
    )
    return subject, body
