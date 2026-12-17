"""Outbound notifications — queued, deduplicated and reported honestly.

Why a queue instead of sending inline: a complaint must never fail because an
SMTP server is slow, and a citizen must never be shown "we have emailed you"
before a server has accepted anything. So a submission only ever *records* an
intent (`queued`), a worker thread performs the delivery, and every row keeps
the real outcome: `sent`, `failed`, `not_configured`, `disabled`, `skipped`.
The UI reads those rows, so the status a citizen sees is the status the
database holds.

Providers are configured or they are not. With no SMTP host the email provider
returns DISABLED and the row is stored as `not_configured` — nothing in this
module ever simulates a send.

Privacy:
  * the recipient address is never stored in the clear on the notification row,
    only a masked hint that is safe to display and log;
  * the real address is re-read from the owner's own record at delivery time;
  * no credential is logged. SMS/SMTP secrets stay in `config.settings`, which
    is not exposed by any endpoint.

Duplicate protection: `dedup_key` is a unique column, so "escalated twice" and
"checked again after restart" produce one message, not one per tick.
"""
from __future__ import annotations

import json
import logging
import base64
import re
import urllib.parse
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Optional

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from config import settings
from models import (
    Account,
    Complaint,
    Notification,
    utcnow,
)
from services import email as email_service

logger = logging.getLogger("nammaseolution.notify")

CHANNEL_EMAIL = "email"
CHANNEL_SMS = "sms"

# Every event the app can notify about. Names are stable codes: they appear in
# the database, in the API and in the translation dictionary.
EVENT_COMPLAINT_RECEIVED = "complaint_received"
EVENT_ASSIGNED = "complaint_assigned"
EVENT_STATUS_CHANGED = "complaint_status_changed"
EVENT_DEADLINE_SOON = "deadline_approaching"
EVENT_OVERDUE = "complaint_overdue"
EVENT_ESCALATED = "escalated_to_supervisor"
EVENT_EVIDENCE = "repair_evidence_submitted"
EVENT_FEEDBACK = "citizen_feedback"
EVENT_REOPENED = "complaint_reopened"
EVENT_RESOLVED_VERIFIED = "complaint_resolved_verified"

MAX_BODY_CHARS = 900


@dataclass(frozen=True)
class ProviderResult:
    status: str          # sent | failed | not_configured | disabled
    code: str = ""

    @property
    def ok(self) -> bool:
        return self.status == "sent"


# --------------------------------------------------------------------------
# Providers
# --------------------------------------------------------------------------
def _email_configured() -> bool:
    return email_service.is_configured()


def sms_configured() -> bool:
    if not settings.SMS_ENABLED:
        return False
    if settings.SMS_PROVIDER == "twilio":
        return bool(
            settings.TWILIO_ACCOUNT_SID
            and settings.TWILIO_AUTH_TOKEN
            and (settings.TWILIO_FROM_NUMBER or settings.TWILIO_MESSAGING_SERVICE_SID)
        )
    return bool(
        settings.SMS_PROVIDER == "generic"
        and settings.SMS_GATEWAY_URL
        and settings.SMS_API_KEY
    )


class SmsGatewayProvider:
    """Twilio SMS or a configurable generic HTTP gateway.

    The request shape is deliberately plain (`to`, `message`, `sender_id` as
    JSON, bearer key) so any provider can be adapted behind it. Nothing is
    tried when it is not configured — the honest answer is `not_configured`.
    """

    name = "sms_gateway"

    def is_configured(self) -> bool:
        return sms_configured()

    def send(self, to: str, body: str) -> ProviderResult:
        if not self.is_configured():
            return ProviderResult("not_configured", "sms_not_configured")
        if not to:
            return ProviderResult("failed", "no_recipient")
        if settings.SMS_PROVIDER == "twilio":
            return self._send_twilio(to, body)
        payload = json.dumps(
            {"to": to, "message": body[:MAX_BODY_CHARS], "sender": settings.SMS_SENDER_ID}
        ).encode("utf-8")
        req = urllib.request.Request(
            settings.SMS_GATEWAY_URL,
            data=payload,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {settings.SMS_API_KEY}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=settings.SMS_TIMEOUT_SECONDS) as resp:
                if 200 <= resp.status < 300:
                    return ProviderResult("sent")
                return ProviderResult("failed", f"sms_http_{resp.status}")
        except urllib.error.HTTPError as exc:
            logger.warning("SMS delivery failed: HTTP %s", exc.code)  # never the key
            return ProviderResult("failed", f"sms_http_{exc.code}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            logger.warning("SMS delivery failed: %s", type(exc).__name__)
            return ProviderResult("failed", "sms_unreachable")

    def _send_twilio(self, to: str, body: str) -> ProviderResult:
        account_sid = settings.TWILIO_ACCOUNT_SID.strip()
        digits = re.sub(r"\D", "", to)
        if to.strip().startswith("+"):
            recipient = f"+{digits}"
        elif len(digits) == 10:
            recipient = f"+91{digits}"
        elif len(digits) == 12 and digits.startswith("91"):
            recipient = f"+{digits}"
        else:
            return ProviderResult("failed", "invalid_phone")
        endpoint = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
        fields = {"To": recipient, "Body": body[:MAX_BODY_CHARS]}
        if settings.TWILIO_MESSAGING_SERVICE_SID:
            fields["MessagingServiceSid"] = settings.TWILIO_MESSAGING_SERVICE_SID
        else:
            fields["From"] = settings.TWILIO_FROM_NUMBER
        credentials = base64.b64encode(
            f"{account_sid}:{settings.TWILIO_AUTH_TOKEN}".encode("utf-8")
        ).decode("ascii")
        req = urllib.request.Request(
            endpoint,
            data=urllib.parse.urlencode(fields).encode("ascii"),
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "Authorization": f"Basic {credentials}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=settings.SMS_TIMEOUT_SECONDS) as resp:
                if 200 <= resp.status < 300:
                    return ProviderResult("sent")
                return ProviderResult("failed", f"twilio_http_{resp.status}")
        except urllib.error.HTTPError as exc:
            logger.warning("Twilio SMS delivery failed: HTTP %s", exc.code)
            return ProviderResult("failed", f"twilio_http_{exc.code}")
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            logger.warning("Twilio SMS delivery failed: %s", type(exc).__name__)
            return ProviderResult("failed", "sms_unreachable")


# --------------------------------------------------------------------------
# Templates (bilingual, short, no invented facts)
# --------------------------------------------------------------------------
TRACK_PATH = "/track.html"


def _track_link(code: str) -> str:
    return f"{settings.PUBLIC_SITE_URL.rstrip('/')}{TRACK_PATH}?code={code}"


def _mask_email(value: str) -> str:
    v = str(value or "")
    local, _, domain = v.partition("@")
    if not domain:
        return "***"
    head = local[:1] if local else ""
    return f"{head}***@{domain}"


def _mask_mobile(value: str) -> str:
    digits = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(digits) < 4:
        return "***"
    return f"{digits[:2]}••••{digits[-2:]}"


def mask_for(channel: str, value: str) -> str:
    return _mask_email(value) if channel == CHANNEL_EMAIL else _mask_mobile(value)


EN = "en"
TA = "ta"

# One entry per event: (english subject, english body, tamil subject, tamil body)
# `{code}` and `{extra}` are the only variables — a notification never carries
# another person's details, so there is nothing else to leak.
TEMPLATES: dict[str, tuple[str, str, str, str]] = {
    EVENT_COMPLAINT_RECEIVED: (
        "Complaint {code} received",
        "Your complaint {code} has been recorded in Namma Kural. "
        "You can follow its status at any time using this code.\n{link}",
        "புகார் {code} பதிவு செய்யப்பட்டது",
        "உங்கள் புகார் {code} நம்ம குரல் தளத்தில் பதிவு செய்யப்பட்டுள்ளது. "
        "இந்த எண்ணைப் பயன்படுத்தி எப்போதும் நிலையைக் காணலாம்.\n{link}",
    ),
    EVENT_ASSIGNED: (
        "Complaint {code} assigned",
        "Complaint {code} has been assigned internally to {extra} on this prototype. "
        "This is an internal record, not a government acknowledgement.\n{link}",
        "புகார் {code} ஒதுக்கப்பட்டது",
        "புகார் {code} இந்த முன்மாதிரியில் {extra}க்கு உள்நாட்டு அடிப்படையில் ஒதுக்கப்பட்டுள்ளது. "
        "இது அரசு ஏற்பு அல்ல.\n{link}",
    ),
    EVENT_STATUS_CHANGED: (
        "Complaint {code} status: {extra}",
        "The status of complaint {code} is now “{extra}”.\n{link}",
        "புகார் {code} நிலை: {extra}",
        "புகார் {code} இப்போது “{extra}” நிலையில் உள்ளது.\n{link}",
    ),
    EVENT_DEADLINE_SOON: (
        "Complaint {code} deadline approaching",
        "Complaint {code} is due soon ({extra}) and is still open.\n{link}",
        "புகார் {code} கடைசி நேரம் நெருங்குகிறது",
        "புகார் {code} இன்னும் முடியவில்லை; கடைசி நேரம் நெருங்குகிறது ({extra}).\n{link}",
    ),
    EVENT_OVERDUE: (
        "Complaint {code} is overdue",
        "Complaint {code} passed its internal target date ({extra}) without a "
        "recorded resolution.\n{link}",
        "புகார் {code} காலம் தாழ்ந்தது",
        "புகார் {code} உள்நாட்டு இலக்கு நேரத்தை ({extra}) தாண்டியுள்ளது; தீர்வு பதிவு செய்யப்படவில்லை.\n{link}",
    ),
    EVENT_ESCALATED: (
        "Complaint {code} escalated (level {extra})",
        "Complaint {code} was escalated to level {extra} because it is still open.\n{link}",
        "புகார் {code} மேல்நிலைக்கு அனுப்பப்பட்டது (நிலை {extra})",
        "புகார் {code} இன்னும் தீர்க்கப்படாததால் நிலை {extra}க்கு அனுப்பப்பட்டது.\n{link}",
    ),
    EVENT_EVIDENCE: (
        "Repair proof uploaded for {code}",
        "Repair evidence and notes were recorded for complaint {code}. "
        "Please check the photographs and confirm whether the work looks complete.\n{link}",
        "{code} பழுதுபார்ப்பு ஆதாரம் பதிவேற்றப்பட்டது",
        "புகார் {code}க்கு பழுதுபார்ப்பு புகைப்படமும் விவரங்களும் பதிவு செய்யப்பட்டன. "
        "வேலை முடிந்ததாகத் தெரியுமா என்று புகைப்படங்களைப் பார்த்து உறுதி செய்யவும்.\n{link}",
    ),
    EVENT_FEEDBACK: (
        "Citizen feedback on {code}",
        "The citizen who filed complaint {code} responded: {extra}.\n{link}",
        "{code} குடிமகன் கருத்து",
        "புகார் {code} அளித்த குடிமகன் கருத்து: {extra}.\n{link}",
    ),
    EVENT_REOPENED: (
        "Complaint {code} reopened",
        "Complaint {code} was reopened after review: {extra}.\n{link}",
        "புகார் {code} மீண்டும் திறக்கப்பட்டது",
        "ஆய்வுக்குப் பிறகு புகார் {code} மீண்டும் திறக்கப்பட்டது: {extra}.\n{link}",
    ),
    EVENT_RESOLVED_VERIFIED: (
        "Complaint {code} resolved and confirmed",
        "Complaint {code} is resolved and the citizen confirmed the repair looks complete.\n{link}",
        "புகார் {code} தீர்க்கப்பட்டு உறுதி செய்யப்பட்டது",
        "புகார் {code} தீர்க்கப்பட்டது; பழுதுபார்ப்பு முடிந்ததாகக் குடிமகன் உறுதி செய்தார்.\n{link}",
    ),
}


def render(event: str, language: str, *, code: str = "", extra: str = "") -> tuple[str, str]:
    """Return (subject, body) in the requested language.

    An unknown event falls back to a generic line rather than an English
    template in a Tamil message, because a mislabelled notification about
    someone's complaint is worse than a plain one.
    """
    tpl = TEMPLATES.get(event)
    link = _track_link(code) if code else ""
    lang = language if language in (EN, TA) else EN
    if not tpl:
        if lang == TA:
            return (
                f"புகார் {code}",
                f"புகார் {code} குறித்த புதிய தகவல். {extra}\n{link}".strip(),
            )
        return (
            f"Update on complaint {code}",
            f"An update was recorded for complaint {code}. {extra}\n{link}".strip(),
        )
    subject, body, ta_subject, ta_body = tpl
    if lang == TA:
        subject, body = ta_subject, ta_body
    return (
        subject.format(code=code, extra=extra),
        body.format(code=code, extra=extra, link=link).strip(),
    )


# --------------------------------------------------------------------------
# Enqueue
# --------------------------------------------------------------------------
def _recipient_for(db: Session, account_id: Optional[int],
                   complaint: Optional[Complaint], channel: str) -> tuple[str, Optional[int], Optional[int]]:
    """(raw address, account_id, user_id) for one channel.

    Account details win; otherwise the contact profile on the complaint itself.
    A signed-in account that has not opted in gets nothing on its own — consent
    is checked by the caller, not assumed here.
    """
    account = db.get(Account, account_id) if account_id else None
    if channel == CHANNEL_EMAIL:
        if account and account.email:
            return account.email, account.id, None
        if complaint is not None and complaint.user and complaint.user.email:
            return complaint.user.email, None, complaint.user_id
        return "", None, None
    if account and account.mobile:
        return account.mobile, account.id, None
    if complaint is not None and complaint.user and complaint.user.mobile:
        return complaint.user.mobile, None, complaint.user_id
    return "", None, None


def enqueue(
    db: Session,
    event: str,
    *,
    complaint: Optional[Complaint] = None,
    channel: str = CHANNEL_EMAIL,
    language: str = EN,
    account_id: Optional[int] = None,
    extra: str = "",
    notify_admins: bool = False,
    dedup_suffix: str = "",
) -> int:
    """Record one (or several) queued notifications. Returns how many were added.

    Never sends, never raises into the caller's transaction path: a complaint
    that cannot queue a message is still a valid complaint.
    """
    if not settings.NOTIFY_ENABLED:
        return 0
    added = 0
    code = complaint.complaint_code if complaint else ""
    try:
        targets: list[tuple[Optional[int], Optional[Complaint]]] = [(account_id, complaint)]
        if notify_admins:
            from models import ROLE_ADMIN

            for admin in db.query(Account).filter(Account.role == ROLE_ADMIN,
                                                  Account.is_active.is_(True)).limit(20).all():
                if admin.id != account_id:
                    targets.append((admin.id, complaint))
        for acc_id, comp in targets:
            raw, resolved_account, user_id = _recipient_for(db, acc_id, comp, channel)
            if not raw:
                continue
            if channel == CHANNEL_SMS and not _sms_consent_ok(
                db, resolved_account, user_id, comp
            ):
                continue
            if (
                channel == CHANNEL_EMAIL
                and comp is not None
                and resolved_account
                and resolved_account == comp.account_id
                and event != EVENT_COMPLAINT_RECEIVED
            ):
                # The receipt of one's own complaint is the record of what the
                # citizen just did, so it goes to the address they filed with.
                # Every later update is opt-in on the account. Staff and admin
                # copies are operational notices inside the system and are not
                # gated by a citizen's preference.
                owner = db.get(Account, resolved_account)
                if not (owner and owner.notify_email):
                    continue
            subject, body = render(event, language, code=code, extra=extra)
            key = f"{event}:{channel}:{resolved_account or user_id or 'anon'}:{code}{dedup_suffix}"
            if db.query(Notification.id).filter(Notification.dedup_key == key).first():
                continue
            db.add(
                Notification(
                    event=event,
                    entity_type="complaint" if comp else "system",
                    entity_id=comp.id if comp else None,
                    complaint_id=comp.id if comp else None,
                    channel=channel,
                    language=language,
                    recipient_hint=mask_for(channel, raw),
                    account_id=resolved_account,
                    subject=subject[:200],
                    body=body[:MAX_BODY_CHARS],
                    status="queued",
                    dedup_key=key[:160],
                )
            )
            added += 1
        if added:
            db.flush()
    except Exception as exc:  # notifications must never break the main action
        logger.error("Could not queue %s: %s", event, exc)
        db.rollback()
        return 0
    return added


def _sms_consent_ok(
    db: Session,
    account_id: Optional[int],
    user_id: Optional[int],
    complaint: Optional[Complaint],
) -> bool:
    """SMS requires an account opt-in or explicit consent on this complaint."""
    if (
        complaint is not None
        and complaint.sms_consent_at is not None
        and (
            (account_id is not None and complaint.account_id == account_id)
            or (account_id is None and user_id == complaint.user_id)
        )
    ):
        return True
    if account_id:
        account = db.get(Account, account_id)
        return bool(account and account.sms_consent_at)
    if user_id:
        from models import User

        user = db.get(User, user_id)
        if user:
            account = db.query(Account).filter(Account.mobile == user.mobile).first()
            return bool(account and account.sms_consent_at)
    return False


# --------------------------------------------------------------------------
# Delivery
# --------------------------------------------------------------------------
def _address_for(db: Session, n: Notification) -> str:
    if n.channel == CHANNEL_EMAIL:
        if n.account_id:
            account = db.get(Account, n.account_id)
            return (account.email or "") if account else ""
        complaint = db.get(Complaint, n.complaint_id) if n.complaint_id else None
        return (complaint.user.email or "") if complaint and complaint.user else ""
    if n.account_id:
        account = db.get(Account, n.account_id)
        return (account.mobile or "") if account else ""
    complaint = db.get(Complaint, n.complaint_id) if n.complaint_id else None
    return (complaint.user.mobile or "") if complaint and complaint.user else ""


def deliver_pending(db: Session, limit: int = 10) -> dict:
    """Try every queued row. Returns counts by outcome (for logs and tests)."""
    counts = {"sent": 0, "failed": 0, "not_configured": 0, "skipped": 0}
    if not settings.NOTIFY_ENABLED:
        return counts
    eligible = [Notification.status == "queued"]
    if _email_configured():
        eligible.append(
            and_(
                Notification.status == "not_configured",
                Notification.channel == CHANNEL_EMAIL,
            )
        )
    if sms_configured():
        eligible.append(
            and_(
                Notification.status == "not_configured",
                Notification.channel == CHANNEL_SMS,
            )
        )
    rows = (
        db.query(Notification)
        .filter(or_(*eligible))
        .order_by(Notification.created_at)
        .limit(limit)
        .all()
    )
    for n in rows:
        n.attempts = (n.attempts or 0) + 1
        if n.attempts > settings.NOTIFY_MAX_ATTEMPTS:
            n.status = "skipped"
            n.error_code = "attempts_exhausted"
            counts["skipped"] += 1
            continue
        to = _address_for(db, n)
        if not to:
            n.status = "skipped"
            n.error_code = "no_recipient"
            counts["skipped"] += 1
            continue
        if n.channel == CHANNEL_EMAIL:
            if not _email_configured():
                n.status = "not_configured"
                n.error_code = "smtp_not_configured"
                counts["not_configured"] += 1
                continue
            result = email_service.send(to, n.subject or "", n.body or "")
            outcome = {"sent": "sent", "failed": "failed"}.get(result, "not_configured")
            code = f"email_{result}"
        else:
            provider = SmsGatewayProvider()
            if not provider.is_configured():
                n.status = "not_configured"
                n.error_code = "sms_not_configured"
                counts["not_configured"] += 1
                continue
            res = provider.send(to, n.body or "")
            outcome, code = res.status, res.code or f"sms_{res.status}"
        n.status = outcome
        if outcome == "sent":
            n.sent_at = utcnow()
            counts["sent"] += 1
        else:
            n.error_code = code[:64]
            counts[outcome if outcome in counts else "failed"] += 1
            if outcome == "failed" and n.attempts < settings.NOTIFY_MAX_ATTEMPTS:
                n.status = "queued"
            else:
                n.status = "failed"
    try:
        db.commit()
    except Exception as exc:  # pragma: no cover
        db.rollback()
        logger.error("Notification status update failed: %s", exc)
    return counts


def summary_for(db: Session, complaint_id: int) -> list[dict]:
    """What the UI is allowed to say about one complaint's notifications.

    Addresses are already masked on the row, so this is safe to hand to the
    citizen who owns the complaint — it proves what happened, including the
    times nothing was sent.
    """
    rows = (
        db.query(Notification)
        .filter(Notification.complaint_id == complaint_id)
        .order_by(Notification.created_at.desc())
        .limit(30)
        .all()
    )
    return [
        {
            "event": n.event,
            "channel": n.channel,
            "language": n.language,
            "status": n.status,
            "recipient_hint": n.recipient_hint,
            "attempts": n.attempts,
            "error_code": n.error_code,
            "created_at": n.created_at,
            "sent_at": n.sent_at,
        }
        for n in rows
    ]


def providers_status() -> dict:
    """Used by /api/health so the frontend can never promise a delivery."""
    return {
        "enabled": bool(settings.NOTIFY_ENABLED),
        "email": "configured" if _email_configured() else "not_configured",
        "sms": "configured" if sms_configured() else "not_configured",
        "note": (
            "A notification is only reported as sent when the provider "
            "accepted it; otherwise the stored status says so."
        ),
    }
