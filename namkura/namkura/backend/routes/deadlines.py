"""Deadlines and escalations (feature 2).

GET    /api/deadlines                staff: complaints against their target date
GET    /api/deadlines/rules          staff: the configured service targets
POST   /api/deadlines/rules          admin: add a target
PUT    /api/deadlines/rules/{id}     admin: change or retire a target
GET    /api/deadlines/{code}         staff, or the citizen who reported it
POST   /api/deadlines/sweep          admin: run one catch-up pass immediately

Reads never mutate anything. Every number here is derived from columns the
background scheduler maintains (`due_at`, `overdue_at`, `escalation_level`) and
from the recorded `escalation_events` rows, so the page shows what has already
happened rather than what a browser timer thinks should have happened. There is
no DELETE for a rule: retiring one with `active: false` keeps the history of
what was in force when a complaint was measured against it.

A deadline in this prototype is an internal service target. It is not a
statutory period, and passing one says nothing about any person's conduct.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from auth import client_ip, require_admin, require_any_account, require_staff
from config import settings
from database import get_db
from models import Account, Complaint, DeadlineRule, Department, EscalationEvent
from schemas import (
    DeadlineItemOut,
    DeadlineOverviewOut,
    DeadlineRuleIn,
    DeadlineRuleOut,
    EscalationOut,
)
from services import access_service, audit, deadline_service, scheduler

router = APIRouter(prefix="/api/deadlines", tags=["deadlines"])

MAX_PAGE = 200
STATES = ("no_deadline", "open", "approaching", "overdue", "met", "closed")


def _utc(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _names(db: Session, complaints: list[Complaint]) -> tuple[dict, dict]:
    """Department and officer labels for a page of rows, in two queries."""
    dept_ids = {c.department_id for c in complaints if c.department_id}
    acc_ids = {c.assigned_account_id for c in complaints if c.assigned_account_id}
    depts = (
        {
            d.id: d.name
            for d in db.query(Department).filter(Department.id.in_(dept_ids)).all()
        }
        if dept_ids
        else {}
    )
    people = (
        {
            a.id: a.display_name
            for a in db.query(Account).filter(Account.id.in_(acc_ids)).all()
        }
        if acc_ids
        else {}
    )
    return depts, people


def _item(
    db: Session, c: Complaint, now: datetime,
    depts: dict, people: dict,
) -> DeadlineItemOut:
    return DeadlineItemOut(
        complaint_code=c.complaint_code,
        category=c.category,
        severity=c.severity,
        status=c.status,
        locality=c.locality,
        department_name=depts.get(c.department_id) if c.department_id else None,
        officer_name=people.get(c.assigned_account_id) if c.assigned_account_id else None,
        created_at=_utc(c.created_at),
        due_at=_utc(c.due_at),
        overdue_at=_utc(c.overdue_at),
        resolved_at=_utc(c.resolved_at),
        escalation_level=int(c.escalation_level or 0),
        remaining_seconds=deadline_service.remaining_seconds(c, now),
        state=deadline_service.state_for(db, c, now),
        is_demo=bool(c.is_demo),
    )


def _escalations(db: Session, complaint_ids: list[int], *, redact: bool) -> list[EscalationOut]:
    if not complaint_ids:
        return []
    codes = dict(
        db.query(Complaint.id, Complaint.complaint_code)
        .filter(Complaint.id.in_(complaint_ids))
        .all()
    )
    rows = (
        db.query(EscalationEvent)
        .filter(EscalationEvent.complaint_id.in_(complaint_ids))
        .order_by(EscalationEvent.created_at.desc())
        .limit(100)
        .all()
    )
    out: list[EscalationOut] = []
    for e in rows:
        item = EscalationOut.model_validate(e)
        item.complaint_code = codes.get(e.complaint_id)
        item.created_at = _utc(e.created_at)
        if redact:
            # Who personally received an internal notice is not the citizen's
            # business; that a level fired, when and why is.
            item.recipient_label = None
            item.recipient_role = None
        out.append(item)
    return out


@router.get("", response_model=DeadlineOverviewOut)
def overview(
    db: Session = Depends(get_db),
    staff: Account = Depends(require_staff),
    state: Optional[str] = Query(None, max_length=16),
    category: Optional[str] = Query(None, max_length=64),
    department_id: Optional[int] = Query(None, ge=1),
    limit: int = Query(50, ge=1, le=MAX_PAGE),
    offset: int = Query(0, ge=0),
) -> DeadlineOverviewOut:
    """Counters over the whole filtered set; `items` is one page of it."""
    if state and state not in STATES:
        raise HTTPException(status_code=422, detail="deadline_state_invalid")
    q = db.query(Complaint)
    if category:
        q = q.filter(Complaint.category == category)
    if department_id:
        q = q.filter(Complaint.department_id == department_id)
    rows = q.order_by(Complaint.created_at.desc()).all()

    now = datetime.now(timezone.utc)
    counted = [(c, deadline_service.state_for(db, c, now)) for c in rows]
    if state:
        counted = [(c, s) for c, s in counted if s == state]

    totals = {k: 0 for k in STATES}
    for _, s in counted:
        totals[s] += 1

    page = counted[offset:offset + limit]
    depts, people = _names(db, [c for c, _ in page])
    items = [_item(db, c, now, depts, people) for c, _ in page]
    recent = _escalations(
        db, [c.id for c, _ in counted if c.escalation_level], redact=False
    )
    return DeadlineOverviewOut(
        tracked=len(counted),
        approaching=totals["approaching"],
        overdue=totals["overdue"],
        met=totals["met"],
        no_deadline=totals["no_deadline"],
        scheduler=scheduler.status(),
        items=items,
        recent_escalations=recent[:20],
    )


@router.get("/rules", response_model=list[DeadlineRuleOut])
def list_rules(
    db: Session = Depends(get_db),
    staff: Account = Depends(require_staff),
) -> list[DeadlineRuleOut]:
    """Every configured rule, active or retired, most specific first."""
    rows = db.query(DeadlineRule).all()
    return sorted(
        (DeadlineRuleOut.model_validate(r) for r in rows),
        key=lambda r: (-bool(r.category), -bool(r.severity), -bool(r.department_id), r.id),
    )


def _validate_rule(
    payload: DeadlineRuleIn, db: Session, *, exclude_id: Optional[int] = None
) -> None:
    """Category and severity are already checked by the schema; these two need
    the database. Two active rules for the same match would make the effective
    target depend on row order, so only one is allowed."""
    if payload.department_id and not db.get(Department, payload.department_id):
        raise HTTPException(status_code=404, detail="department_not_found")
    q = db.query(DeadlineRule).filter(
        DeadlineRule.category == payload.category,
        DeadlineRule.severity == payload.severity,
        DeadlineRule.department_id == payload.department_id,
        DeadlineRule.active.is_(True),
    )
    if exclude_id is not None:
        q = q.filter(DeadlineRule.id != exclude_id)
    if q.first():
        raise HTTPException(status_code=409, detail="rule_already_exists")


@router.post("/rules", response_model=DeadlineRuleOut)
def create_rule(
    payload: DeadlineRuleIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: Account = Depends(require_admin),
) -> DeadlineRuleOut:
    _validate_rule(payload, db)
    rule = DeadlineRule(
        category=payload.category,
        severity=payload.severity,
        department_id=payload.department_id,
        deadline_hours=payload.deadline_hours,
        escalation_interval_hours=payload.escalation_interval_hours,
        max_level=payload.max_level,
        active=payload.active,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)
    audit.record(
        db, action="deadline.rule_created", account=admin,
        entity_type="deadline_rule", entity_id=str(rule.id),
        detail=payload.model_dump(), ip=client_ip(request),
    )
    return DeadlineRuleOut.model_validate(rule)


@router.put("/rules/{rule_id}", response_model=DeadlineRuleOut)
def update_rule(
    rule_id: int,
    payload: DeadlineRuleIn,
    request: Request,
    db: Session = Depends(get_db),
    admin: Account = Depends(require_admin),
) -> DeadlineRuleOut:
    rule = db.get(DeadlineRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="rule_not_found")
    before = DeadlineRuleOut.model_validate(rule).model_dump()
    if payload.active:
        # Retiring a rule is always allowed, even if it pointed at a department
        # that has since gone; only a rule that stays in force is validated.
        _validate_rule(payload, db, exclude_id=rule.id)
    rule.category = payload.category
    rule.severity = payload.severity
    rule.department_id = payload.department_id
    rule.deadline_hours = payload.deadline_hours
    rule.escalation_interval_hours = payload.escalation_interval_hours
    rule.max_level = payload.max_level
    rule.active = payload.active
    db.commit()
    db.refresh(rule)
    audit.record(
        db, action="deadline.rule_updated", account=admin,
        entity_type="deadline_rule", entity_id=str(rule.id),
        detail={"before": before, "after": DeadlineRuleOut.model_validate(rule).model_dump()},
        ip=client_ip(request),
    )
    return DeadlineRuleOut.model_validate(rule)


@router.get("/{code}")
def read_deadline(
    code: str,
    db: Session = Depends(get_db),
    account: Account = Depends(require_any_account),
) -> dict:
    """One complaint: its target, its state, and what was escalated.

    Staff see the full record. The citizen who reported it sees the same dates
    and levels but not which officer each internal notice was addressed to.
    """
    c = db.query(Complaint).filter(Complaint.complaint_code == code.strip()).first()
    if not c:
        raise HTTPException(status_code=404, detail="complaint_not_found")
    is_staff = access_service.is_staff(account)
    if not is_staff and not access_service.is_owner(account, c):
        raise HTTPException(status_code=403, detail="not_your_complaint")

    now = datetime.now(timezone.utc)
    depts, people = _names(db, [c])
    rule = deadline_service.rule_for(db, c)
    return {
        "item": _item(db, c, now, depts, people).model_dump(),
        "rule": {
            "deadline_hours": rule.deadline_hours,
            "escalation_interval_hours": rule.escalation_interval_hours,
            "max_level": rule.max_level,
            "category": rule.category,
            "severity": rule.severity,
            "department_id": rule.department_id,
        },
        "escalations": [
            e.model_dump() for e in _escalations(db, [c.id], redact=not is_staff)
        ],
        "default_hours": settings.DEADLINE_DEFAULT_HOURS,
    }


@router.post("/sweep", response_model=dict)
def run_sweep(
    request: Request,
    db: Session = Depends(get_db),
    admin: Account = Depends(require_admin),
) -> dict:
    """Run one deadline pass now, then report exactly what it changed.

    The background scheduler does this on its own; this exists so an
    administrator can catch up immediately after changing the rules instead of
    waiting for the next tick.
    """
    counters = deadline_service.sweep(db)
    audit.record(
        db, action="deadline.sweep_ran", account=admin,
        entity_type="system", entity_id="deadlines",
        detail=counters, ip=client_ip(request),
    )
    return {"counters": counters, "scheduler": scheduler.status()}
