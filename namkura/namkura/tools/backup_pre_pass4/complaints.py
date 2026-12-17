"""Complaint endpoints.

POST   /api/complaints                 create a complaint (+ initial status)
GET    /api/complaints                 list complaints (filters supported)
GET    /api/complaints/map             public-safe markers for the live map
GET    /api/complaints/mine            the signed-in account's own complaints
GET    /api/complaints/{code}          track a single complaint by code
PUT    /api/complaints/{code}/status   staff status update (role enforced here)
GET    /api/complaints/admin/{code}    authorized detail incl. citizen contact (staff)

Public endpoints stay anonymous-capable: a citizen can report without an
account. When a request carries a valid session the report is linked to that
account, which is what makes "My complaints" work.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from auth import client_ip, get_current_account, require_any_account, require_staff
from config import settings
from database import get_db
from models import Account, Complaint, StatusUpdate, User
from schemas import (
    CATEGORIES,
    ComplaintAdminOut,
    ComplaintCreate,
    ComplaintOut,
    MapMarker,
    SEVERITIES,
    STATUSES,
    StatusUpdateCreate,
    StatusUpdateOut,
)
from services import audit, rate_limit, routing_service

router = APIRouter(prefix="/api/complaints", tags=["complaints"])

CODE_YEAR = 2026


def _next_code(db: Session) -> str:
    """Generate the next NS-<year>-#### complaint code."""
    prefix = f"NS-{CODE_YEAR}-"
    count = (
        db.query(func.count(Complaint.id))
        .filter(Complaint.complaint_code.like(f"{prefix}%"))
        .scalar()
        or 0
    )
    # Scan upward to avoid collisions if rows were deleted.
    seq = count + 1
    while True:
        code = f"{prefix}{seq:04d}"
        exists = (
            db.query(Complaint.id).filter(Complaint.complaint_code == code).first()
        )
        if not exists:
            return code
        seq += 1


def _public_out(c: Complaint) -> ComplaintOut:
    out = ComplaintOut.model_validate(c)
    out.status_history = [StatusUpdateOut.model_validate(s) for s in c.status_updates]
    return out


def _admin_out(c: Complaint) -> ComplaintAdminOut:
    out = ComplaintAdminOut.model_validate(c)
    out.status_history = [StatusUpdateOut.model_validate(s) for s in c.status_updates]
    if c.user:
        out.citizen_name = c.user.name
        out.citizen_mobile = c.user.mobile
        out.citizen_email = c.user.email
    return out


@router.post("", response_model=dict)
def create_complaint(
    payload: ComplaintCreate,
    request: Request,
    db: Session = Depends(get_db),
    account: Optional[Account] = Depends(get_current_account),
) -> dict:
    rate_limit.enforce(request, "complaint_create", settings.RATE_LIMIT_COMPLAINT)

    # Find or create the citizen (matched by mobile; contact stays private).
    user = db.query(User).filter(User.mobile == payload.mobile).first()
    if not user:
        user = User(name=payload.name, mobile=payload.mobile, email=payload.email)
        db.add(user)
        db.flush()
    else:
        # keep latest name/email if provided
        if payload.name:
            user.name = payload.name
        if payload.email:
            user.email = payload.email

    # A signed-in account owns its own contact profile; the mobile number a
    # stranger typed into the form never attaches a report to someone else.
    if account is not None:
        if account.user_id and account.user_id != user.id:
            user = db.get(User, account.user_id) or user
        # Never overwrite a verified account's contact details with form input.

    category = payload.category or routing_service.category_for_issue(payload.ai_detected_issue)
    if category not in CATEGORIES:
        category = "Other"
    severity = (payload.severity or "Medium").strip()
    if severity not in SEVERITIES:
        severity = "Medium"

    suggested = routing_service.suggested_authority(db, category)
    code = _next_code(db)

    complaint = Complaint(
        complaint_code=code,
        user_id=user.id,
        account_id=account.id if account else None,
        category=category,
        description=payload.description,
        ai_detected_issue=payload.ai_detected_issue,
        ai_confidence=payload.ai_confidence,
        ai_mode=payload.ai_mode or "prototype",
        severity=severity,
        severity_reason=payload.severity_reason,
        latitude=payload.latitude,
        longitude=payload.longitude,
        gps_accuracy=payload.gps_accuracy,
        address=payload.address,
        locality=payload.locality,
        taluk=payload.taluk,
        district=payload.district,
        zone=payload.zone,
        ward=payload.ward,
        suggested_authority=suggested,
        status="Reported",
        image_url=payload.image_url,
        is_demo=False,
    )
    db.add(complaint)
    db.flush()

    db.add(
        StatusUpdate(
            complaint_id=complaint.id,
            status="Reported",
            remarks="Complaint submitted by citizen.",
            updated_by="Citizen",
        )
    )
    db.commit()
    db.refresh(complaint)

    audit.record(
        db,
        action="complaint.created",
        account=account,
        entity_type="complaint",
        entity_id=complaint.complaint_code,
        detail={"category": category, "severity": severity, "locality": complaint.locality},
        ip=client_ip(request),
    )

    return {
        "complaint_code": complaint.complaint_code,
        "message": "complaint_registered",
        "complaint": _public_out(complaint),
    }


@router.get("", response_model=list[ComplaintOut])
def list_complaints(
    db: Session = Depends(get_db),
    category: Optional[str] = None,
    severity: Optional[str] = None,
    status: Optional[str] = None,
    locality: Optional[str] = None,
    q: Optional[str] = Query(None, description="Free text search on code/description/locality"),
    limit: int = Query(200, le=1000),
    include_demo: bool = True,
) -> list[ComplaintOut]:
    query = db.query(Complaint)
    if category:
        query = query.filter(Complaint.category == category)
    if severity:
        query = query.filter(Complaint.severity == severity)
    if status:
        query = query.filter(Complaint.status == status)
    if locality:
        query = query.filter(Complaint.locality == locality)
    if not include_demo:
        query = query.filter(Complaint.is_demo.is_(False))
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                Complaint.complaint_code.ilike(like),
                Complaint.description.ilike(like),
                Complaint.locality.ilike(like),
            )
        )
    rows = query.order_by(Complaint.created_at.desc()).limit(limit).all()
    return [_public_out(c) for c in rows]


@router.get("/map", response_model=list[MapMarker])
def map_markers(
    db: Session = Depends(get_db),
    category: Optional[str] = None,
    severity: Optional[str] = None,
    status: Optional[str] = None,
    locality: Optional[str] = None,
) -> list[MapMarker]:
    """Public-safe markers. No citizen contact info is exposed."""
    query = db.query(Complaint)
    if category:
        query = query.filter(Complaint.category == category)
    if severity:
        query = query.filter(Complaint.severity == severity)
    if status:
        query = query.filter(Complaint.status == status)
    if locality:
        query = query.filter(Complaint.locality == locality)
    rows = query.order_by(Complaint.created_at.desc()).all()
    return [
        MapMarker(
            complaint_code=c.complaint_code,
            category=c.category,
            severity=c.severity,
            status=c.status,
            locality=c.locality,
            latitude=c.latitude,
            longitude=c.longitude,
            created_at=c.created_at,
            is_demo=c.is_demo,
        )
        for c in rows
    ]


@router.get("/mine", response_model=list[ComplaintOut])
def my_complaints(
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> list[ComplaintOut]:
    """This account's own reports: filed while signed in, plus any earlier
    report on the contact profile the account is linked to."""
    rows = (
        db.query(Complaint)
        .filter(
            or_(
                Complaint.account_id == account.id,
                Complaint.user_id == (account.user_id or 0),
            )
        )
        .order_by(Complaint.created_at.desc())
        .all()
    )
    return [_public_out(c) for c in rows]


@router.get("/{code}", response_model=ComplaintOut)
def get_complaint(code: str, db: Session = Depends(get_db)) -> ComplaintOut:
    c = db.query(Complaint).filter(Complaint.complaint_code == code.strip()).first()
    if not c:
        raise HTTPException(status_code=404, detail="complaint_not_found")
    return _public_out(c)


@router.get("/admin/{code}", response_model=ComplaintAdminOut)
def get_complaint_admin(
    code: str,
    request: Request,
    staff: Account = Depends(require_staff),
    db: Session = Depends(get_db),
) -> ComplaintAdminOut:
    c = db.query(Complaint).filter(Complaint.complaint_code == code.strip()).first()
    if not c:
        raise HTTPException(status_code=404, detail="complaint_not_found")
    # Reading a citizen's contact details is itself a recorded action.
    audit.record(
        db, action="complaint.contact_viewed", account=staff,
        entity_type="complaint", entity_id=c.complaint_code, ip=client_ip(request),
    )
    return _admin_out(c)


@router.put("/{code}/status", response_model=ComplaintOut)
def update_status(
    code: str,
    payload: StatusUpdateCreate,
    request: Request,
    staff: Account = Depends(require_staff),
    db: Session = Depends(get_db),
) -> ComplaintOut:
    c = db.query(Complaint).filter(Complaint.complaint_code == code.strip()).first()
    if not c:
        raise HTTPException(status_code=404, detail="complaint_not_found")

    new_status = payload.status.strip()
    if new_status not in STATUSES:
        raise HTTPException(status_code=422, detail="invalid_status")

    # A reason/remark is required when rejecting a complaint.
    if new_status == "Rejected" and not (payload.remarks and payload.remarks.strip()):
        raise HTTPException(status_code=422, detail="remark_required_to_reject")

    previous = c.status
    c.status = new_status
    c.updated_at = datetime.now(timezone.utc)
    actor = f"{staff.display_name} ({staff.role})"
    db.add(
        StatusUpdate(
            complaint_id=c.id,
            status=new_status,
            remarks=payload.remarks,
            updated_by=actor,
        )
    )
    db.commit()
    db.refresh(c)

    audit.record(
        db, action="complaint.status_changed", account=staff,
        entity_type="complaint", entity_id=c.complaint_code,
        detail={"before": previous, "after": new_status, "remark": payload.remarks},
        ip=client_ip(request),
    )
    return _public_out(c)
