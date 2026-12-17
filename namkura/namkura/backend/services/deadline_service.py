"""Resolution deadlines and escalation — computed on the server, recorded once.

How a complaint becomes "overdue":

1. A `DeadlineRule` is matched to the complaint (category + severity +
   department, falling back through category+severity, category, then the
   default row). `due_at` is stored at creation and recomputed on assignment.
2. The sweep compares `due_at` with the server clock. A complaint that reached
   `Resolved` or `Rejected` first is never escalated — the status is the fact.
3. Each escalation level fires exactly one `EscalationEvent` row, keyed by
   `(complaint, level)` in a unique column. Re-running the sweep a hundred
   times cannot produce a hundred notifications for the same slip.
4. Level 1 goes to the responsible officer and their department; level 2 and
   above additionally go to administrators, which is this project's stand-in
   for "a supervisor or higher-level administrator".

Deliberate limits, stated so nobody reads more into the numbers than they hold:
  * a deadline here is an internal service target for the prototype, not a
    statutory period, and the UI says so;
  * the app does not know anything about the real world (staffing, monsoon,
    permissions), so it never claims a complaint *should* have been resolved —
    only that its own recorded target passed;
  * `overdue` is a derived flag on the complaint plus events. It is never
    presented as misconduct by anyone.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from config import settings
from models import (
    ROLE_ADMIN,
    Account,
    Complaint,
    DeadlineRule,
    EscalationEvent,
    utcnow,
)
from services import notify_service

logger = logging.getLogger("nammaseolution.deadlines")

# A complaint in one of these states is finished for deadline purposes.
CLOSED_STATUSES = {"Resolved", "Rejected"}
# How long before the target the "deadline approaching" notice is sent.
APPROACHING_FRACTION = 0.25
APPROACHING_CAP_HOURS = 12


def _as_utc(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _specificity(rule: DeadlineRule) -> tuple[int, int, int]:
    return (
        1 if rule.category else 0,
        1 if rule.severity else 0,
        1 if rule.department_id else 0,
    )


def rule_for(db: Session, complaint: Complaint) -> DeadlineRule:
    """Most specific active rule, else a built-in default (never nothing)."""
    rows = db.query(DeadlineRule).filter(DeadlineRule.active.is_(True)).all()
    candidates = [
        r for r in rows
        if (r.category is None or r.category == complaint.category)
        and (r.severity is None or r.severity == complaint.severity)
        and (r.department_id is None or r.department_id == complaint.department_id)
    ]
    if candidates:
        return max(candidates, key=_specificity)
    # The fallback row is synthetic: it exists so a deadline is always
    # calculable, and it is never written to the database or shown as editable.
    return DeadlineRule(
        category=None,
        severity=None,
        department_id=None,
        deadline_hours=settings.DEADLINE_DEFAULT_HOURS,
        escalation_interval_hours=settings.ESCALATION_INTERVAL_HOURS,
        max_level=settings.ESCALATION_MAX_LEVEL,
        active=True,
    )


def apply_deadline(complaint: Complaint, rule: DeadlineRule, now: datetime | None = None) -> datetime:
    """Set and return `due_at` from the complaint's creation time."""
    created = _as_utc(complaint.created_at) or (now or utcnow())
    due = created + timedelta(hours=max(1, int(rule.deadline_hours)))
    complaint.due_at = due
    return due


def remaining_seconds(complaint: Complaint, now: datetime) -> int | None:
    due = _as_utc(complaint.due_at)
    if due is None:
        return None
    return int((due - now).total_seconds())


def state_for(db: Session, complaint: Complaint, now: datetime) -> str:
    """Deadline state, derived from stored columns only — never from a guess.

    `met` means the recorded completion happened before the recorded target;
    `closed` covers a rejection or a late finish, neither of which escalates
    because the complaint is no longer waiting on anybody.
    """
    due = _as_utc(complaint.due_at)
    if due is None:
        return "no_deadline"
    if complaint.status in CLOSED_STATUSES:
        resolved = _as_utc(complaint.resolved_at)
        return "met" if resolved and resolved <= due else "closed"
    if now > due:
        return "overdue"
    if _approaching(complaint, rule_for(db, complaint), now):
        return "approaching"
    return "open"


def _approaching(complaint: Complaint, rule: DeadlineRule, now: datetime) -> bool:
    due = _as_utc(complaint.due_at)
    created = _as_utc(complaint.created_at)
    if not due or not created or due <= created:
        return False
    window = min(
        (due - created) * APPROACHING_FRACTION,
        timedelta(hours=APPROACHING_CAP_HOURS),
    )
    return timedelta(0) < (due - now) <= window


def _staff_recipients(db: Session, complaint: Complaint) -> list[Account]:
    """The officer on the case, then anyone in the assigned department."""
    out: list[Account] = []
    if complaint.assigned_account_id:
        one = db.get(Account, complaint.assigned_account_id)
        if one and one.is_active:
            out.append(one)
    if complaint.department_id:
        for acc in (
            db.query(Account)
            .filter(
                Account.department_id == complaint.department_id,
                Account.is_active.is_(True),
            )
            .limit(50)
            .all()
        ):
            if acc.id not in {a.id for a in out}:
                out.append(acc)
    if not out:
        # Unassigned complaints belong to whoever can act: the admin queue.
        out = [
            a for a in db.query(Account).filter(Account.role == ROLE_ADMIN,
                                                Account.is_active.is_(True)).limit(10).all()
        ]
    return out


def _record_event(
    db: Session, complaint: Complaint, *, level: int, reason: str,
    recipient: Account | None, detail: str,
) -> bool:
    """Insert one escalation event. False when that level already fired."""
    key = f"complaint:{complaint.id}:level:{level}"
    if db.query(EscalationEvent.id).filter(EscalationEvent.dedup_key == key).first():
        return False
    db.add(
        EscalationEvent(
            complaint_id=complaint.id,
            level=level,
            reason=reason,
            recipient_account_id=recipient.id if recipient else None,
            recipient_label=recipient.display_name if recipient else None,
            recipient_role=recipient.role if recipient else None,
            detail=detail[:2000],
            dedup_key=key,
        )
    )
    return True


def escalation_history(db: Session, complaint_id: int) -> list[dict]:
    rows = (
        db.query(EscalationEvent)
        .filter(EscalationEvent.complaint_id == complaint_id)
        .order_by(EscalationEvent.created_at)
        .all()
    )
    return [
        {
            "level": e.level,
            "reason": e.reason,
            "recipient_label": e.recipient_label,
            "recipient_role": e.recipient_role,
            "detail": e.detail,
            "created_at": _as_utc(e.created_at),
        }
        for e in rows
    ]


def notify_status_change(db: Session, complaint: Complaint, new_status: str, language: str) -> None:
    """One message per recorded status change, to the citizen who owns it."""
    account_id = complaint.account_id
    notify_service.enqueue(
        db,
        notify_service.EVENT_STATUS_CHANGED,
        complaint=complaint,
        language=language,
        account_id=account_id,
        extra=new_status,
        dedup_suffix=f":{new_status}:{_as_utc(complaint.updated_at) or ''}",
    )


def sweep(db: Session, now: datetime | None = None) -> dict:
    """Advance deadline state for every open complaint. Idempotent.

    Returns counters the caller logs and the API reports — the numbers are what
    this pass actually changed, not what it expected to.
    """
    now = now or utcnow()
    counters = {
        "checked": 0, "backfilled": 0, "approaching": 0,
        "overdue": 0, "escalated": 0, "due_at": None,
    }
    open_rows = (
        db.query(Complaint)
        .filter(Complaint.status.notin_(CLOSED_STATUSES))
        .all()
    )
    for complaint in open_rows:
        counters["checked"] += 1
        rule = rule_for(db, complaint)
        if complaint.due_at is None:
            # Rows created before deadlines existed get the configured target
            # measured from their own creation time — no invented dates.
            apply_deadline(complaint, rule, now)
            counters["backfilled"] += 1
        due = _as_utc(complaint.due_at)
        if due is None:
            continue
        counters["due_at"] = max(counters["due_at"] or due, due)

        if due - now > timedelta(0) and _approaching(complaint, rule, now):
            if notify_service.enqueue(
                db, notify_service.EVENT_DEADLINE_SOON, complaint=complaint,
                account_id=complaint.account_id, extra="", notify_admins=False,
            ):
                counters["approaching"] += 1

        if now <= due:
            continue

        if complaint.overdue_at is None:
            complaint.overdue_at = now
            counters["overdue"] += 1

        elapsed = now - due
        interval = max(1, int(rule.escalation_interval_hours))
        wanted = min(
            max(1, int(1 + elapsed // timedelta(hours=interval))),
            max(1, int(rule.max_level)),
        )
        current = int(complaint.escalation_level or 0)
        recipients = _staff_recipients(db, complaint)
        while current < wanted:
            current += 1
            detail = (
                f"Target {due.date().isoformat()} passed "
                f"{int(elapsed.total_seconds() // 3600)} hours ago."
            )
            # One event per (complaint, level): the recipient column names the
            # officer who owns it, while the notices below go to everyone who
            # should know. Recording a row per recipient would multiply the
            # history without adding any information.
            _record_event(
                db, complaint, level=current, reason="deadline_passed",
                recipient=recipients[0] if recipients else None, detail=detail,
            )
            complaint.escalation_level = current

            event = (
                notify_service.EVENT_ESCALATED if current >= 2
                else notify_service.EVENT_OVERDUE
            )
            for recipient in recipients:
                notify_service.enqueue(
                    db, event, complaint=complaint, account_id=recipient.id,
                    language=recipient.preferred_language or "en",
                    extra=f"level {current}",
                    dedup_suffix=f":l{current}",
                )
            if current >= 2:
                notify_service.enqueue(
                    db, notify_service.EVENT_ESCALATED, complaint=complaint,
                    notify_admins=True, extra=f"level {current}",
                    dedup_suffix=f":l{current}:admins",
                )
            counters["escalated"] += 1

    try:
        db.commit()
    except Exception as exc:  # pragma: no cover
        db.rollback()
        logger.error("Deadline sweep could not commit: %s", exc)
        raise
    return counters
