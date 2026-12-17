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
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from auth import client_ip, get_current_account, require_any_account, require_staff
from config import settings
from database import get_db
from models import (
    Account,
    AreaPriorityVote,
    Complaint,
    ReviewRequest,
    RepairEvidence,
    StatusUpdate,
    User,
)
from schemas import (
    CATEGORIES,
    ComplaintAdminOut,
    ComplaintCreate,
    ComplaintOut,
    MapMarker,
    MyComplaintOut,
    NotificationOut,
    PriorityComplaintOut,
    PriorityVoteOut,
    RoadDnaCell,
    RoadQualityCell,
    SEVERITIES,
    STATUSES,
    StatusUpdateCreate,
    StatusUpdateOut,
)
from services import (
    access_service,
    audit,
    deadline_service,
    notify_service,
    rate_limit,
    routing_service,
)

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


def _admin_out(db: Session, c: Complaint) -> ComplaintAdminOut:
    out = ComplaintAdminOut.model_validate(c)
    out.status_history = [StatusUpdateOut.model_validate(s) for s in c.status_updates]
    out.assigned_account_id = c.assigned_account_id
    out.priority_vote_count = int(
        db.query(func.count(AreaPriorityVote.id))
        .filter(AreaPriorityVote.complaint_id == c.id)
        .scalar()
        or 0
    )
    open_review = (
        db.query(ReviewRequest)
        .filter(ReviewRequest.complaint_id == c.id, ReviewRequest.status == "open")
        .order_by(ReviewRequest.created_at.desc())
        .first()
    )
    out.citizen_reported_unsolved = open_review is not None
    out.unsolved_feedback_note = open_review.reason if open_review else None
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
        sms_consent_at=datetime.now(timezone.utc) if payload.sms_consent else None,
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

    # The complaint is already committed, so a message can never undo or block
    # it. This only queues the receipt; the background sweep delivers it and
    # records honestly whether a provider accepted it.
    language = (account.preferred_language if account else None) or "en"
    queued = notify_service.enqueue(
        db,
        notify_service.EVENT_COMPLAINT_RECEIVED,
        complaint=complaint,
        language=language,
        account_id=complaint.account_id,
    )
    # SMS is a second copy of the same receipt, and only for a number whose
    # owner recorded an opt-in — `enqueue` drops it otherwise.
    queued += notify_service.enqueue(
        db,
        notify_service.EVENT_COMPLAINT_RECEIVED,
        complaint=complaint,
        channel=notify_service.CHANNEL_SMS,
        language=language,
        account_id=complaint.account_id,
    )
    db.commit()

    return {
        "complaint_code": complaint.complaint_code,
        "message": "complaint_registered",
        "complaint": _public_out(complaint),
        # What the site may claim about the receipt: how many messages were
        # queued, and whether a provider could even send them. Never "sent".
        "notification": {
            "queued": queued,
            "providers": notify_service.providers_status(),
            "requested": {
                "email": bool(account.email if account else user.email),
                "sms": bool(
                    payload.sms_consent
                    or (account is not None and account.sms_consent_at is not None)
                ),
            },
        },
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


@router.get("/priority-areas", response_model=list[str])
def priority_areas(db: Session = Depends(get_db)) -> list[str]:
    """Localities with active, non-demo complaints eligible for voting."""
    rows = (
        db.query(Complaint.locality)
        .filter(
            Complaint.locality.is_not(None),
            Complaint.locality != "",
            Complaint.status.notin_(("Resolved", "Rejected")),
            Complaint.is_demo.is_(False),
        )
        .distinct()
        .order_by(Complaint.locality.asc())
        .all()
    )
    unique_areas: dict[str, str] = {}
    for (locality,) in rows:
        if locality:
            unique_areas.setdefault(locality.strip().casefold(), locality.strip())
    return list(unique_areas.values())


@router.get("/priorities", response_model=list[PriorityComplaintOut])
def list_priorities(
    locality: str = Query(..., min_length=1, max_length=120),
    db: Session = Depends(get_db),
    account: Optional[Account] = Depends(get_current_account),
) -> list[PriorityComplaintOut]:
    area = locality.strip()
    if not area:
        raise HTTPException(status_code=422, detail="priority_area_required")
    rows = (
        db.query(Complaint)
        .filter(
            func.lower(func.trim(Complaint.locality)) == area.casefold(),
            Complaint.status.notin_(("Resolved", "Rejected")),
            Complaint.is_demo.is_(False),
        )
        .all()
    )
    if not rows:
        return []
    complaint_ids = [complaint.id for complaint in rows]
    counts = dict(
        db.query(AreaPriorityVote.complaint_id, func.count(AreaPriorityVote.id))
        .filter(AreaPriorityVote.complaint_id.in_(complaint_ids))
        .group_by(AreaPriorityVote.complaint_id)
        .all()
    )
    my_vote = None
    if account is not None:
        my_vote = (
            db.query(AreaPriorityVote)
            .filter(
                AreaPriorityVote.account_id == account.id,
                AreaPriorityVote.area_key == area.casefold(),
            )
            .first()
        )
    severity_rank = {"High": 0, "Medium": 1, "Low": 2}
    rows.sort(
        key=lambda complaint: (
            -int(counts.get(complaint.id, 0)),
            severity_rank.get(complaint.severity, 3),
            complaint.created_at,
        )
    )
    result = []
    for complaint in rows:
        out = PriorityComplaintOut.model_validate(complaint)
        out.status_history = [
            StatusUpdateOut.model_validate(update)
            for update in complaint.status_updates
        ]
        out.priority_vote_count = int(counts.get(complaint.id, 0))
        out.has_voted = bool(my_vote and my_vote.complaint_id == complaint.id)
        result.append(out)
    return result


@router.post("/{code}/priority-vote", response_model=PriorityVoteOut)
def cast_priority_vote(
    code: str,
    request: Request,
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> PriorityVoteOut:
    """Cast or move this account's one priority vote for a locality."""
    rate_limit.enforce(request, "priority_vote", 30, extra_key=str(account.id))
    complaint = (
        db.query(Complaint)
        .filter(Complaint.complaint_code == code.strip())
        .first()
    )
    if complaint is None:
        raise HTTPException(status_code=404, detail="complaint_not_found")
    locality = (complaint.locality or "").strip()
    if not locality:
        raise HTTPException(status_code=422, detail="priority_area_required")
    if complaint.is_demo or complaint.status in ("Resolved", "Rejected"):
        raise HTTPException(status_code=409, detail="complaint_not_open_for_priority")

    area_key = locality.casefold()
    vote = (
        db.query(AreaPriorityVote)
        .filter(
            AreaPriorityVote.account_id == account.id,
            AreaPriorityVote.area_key == area_key,
        )
        .first()
    )
    if vote is None:
        vote = AreaPriorityVote(
            account_id=account.id,
            complaint_id=complaint.id,
            area_key=area_key,
        )
        db.add(vote)
    else:
        vote.complaint_id = complaint.id

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = (
            db.query(AreaPriorityVote)
            .filter(
                AreaPriorityVote.account_id == account.id,
                AreaPriorityVote.area_key == area_key,
            )
            .first()
        )
        if existing is None:
            raise
        existing.complaint_id = complaint.id
        db.commit()

    count = (
        db.query(func.count(AreaPriorityVote.id))
        .filter(AreaPriorityVote.complaint_id == complaint.id)
        .scalar()
        or 0
    )
    return PriorityVoteOut(
        complaint_code=complaint.complaint_code,
        locality=locality,
        priority_vote_count=int(count),
    )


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


@router.get("/road-quality", response_model=list[RoadQualityCell])
def road_quality(
    db: Session = Depends(get_db),
    locality: Optional[str] = Query(None, max_length=120),
) -> list[RoadQualityCell]:
    """Estimate road condition from clustered active, non-demo damage reports.

    The score is a report-based prioritization aid, not a measured pavement
    engineering rating. Resolved/rejected and unrelated complaint categories
    do not lower it.
    """
    road_issues = ("Pothole", "Road Crack", "Damaged Road", "Waterlogging")
    query = db.query(Complaint).filter(
        Complaint.is_demo.is_(False),
        Complaint.status.notin_(("Resolved", "Rejected")),
        or_(
            Complaint.category == "Road",
            Complaint.ai_detected_issue.in_(road_issues),
        ),
    )
    if locality:
        query = query.filter(func.lower(func.trim(Complaint.locality)) == locality.strip().lower())
    rows = query.all()

    cells: dict[tuple[int, int], dict] = {}
    severity_cost = {"High": 70, "Medium": 60, "Low": 20}
    for complaint in rows:
        # A ~100 m cell is a useful neighborhood estimate, not a surveyed road
        # segment. Coordinates stay anchored at cell centers for the map layer.
        lat_cell = round(complaint.latitude * 1000)
        lon_cell = round(complaint.longitude * 1000)
        cell = cells.setdefault(
            (lat_cell, lon_cell),
            {"cost": 0, "reports": 0, "high": 0, "locality": complaint.locality},
        )
        cell["cost"] += severity_cost.get(complaint.severity, 20)
        cell["reports"] += 1
        if complaint.severity == "High":
            cell["high"] += 1

    return [
        RoadQualityCell(
            latitude=lat_cell / 1000,
            longitude=lon_cell / 1000,
            locality=data["locality"],
            road_quality_score=max(0, 100 - data["cost"]),
            active_damage_reports=data["reports"],
            high_reports=data["high"],
        )
        for (lat_cell, lon_cell), data in sorted(
            cells.items(), key=lambda item: (100 - item[1]["cost"], -item[1]["reports"])
        )
    ]


@router.get("/road-dna", response_model=list[RoadDnaCell])
def road_dna(
    db: Session = Depends(get_db),
    locality: Optional[str] = Query(None, max_length=120),
) -> list[RoadDnaCell]:
    """Return privacy-safe report history and prototype risk indicators by map cell."""
    road_issues = ("Pothole", "Road Crack", "Damaged Road", "Waterlogging")
    query = db.query(Complaint).filter(
        Complaint.is_demo.is_(False),
        Complaint.status != "Rejected",
        or_(
            Complaint.category == "Road",
            Complaint.ai_detected_issue.in_(road_issues),
        ),
    )
    if locality:
        query = query.filter(func.lower(func.trim(Complaint.locality)) == locality.strip().lower())
    complaints = query.order_by(Complaint.created_at.asc()).all()
    if not complaints:
        return []

    complaint_ids = [complaint.id for complaint in complaints]
    repairs = (
        db.query(RepairEvidence)
        .filter(
            RepairEvidence.complaint_id.in_(complaint_ids),
            RepairEvidence.is_demo.is_(False),
        )
        .order_by(RepairEvidence.completed_at.asc())
        .all()
    )
    repairs_by_complaint: dict[int, list[RepairEvidence]] = {}
    for repair in repairs:
        repairs_by_complaint.setdefault(repair.complaint_id, []).append(repair)

    cells: dict[tuple[int, int], dict] = {}
    severity_cost = {"High": 70, "Medium": 60, "Low": 20}
    for complaint in complaints:
        lat_cell = round(complaint.latitude * 1000)
        lon_cell = round(complaint.longitude * 1000)
        cell = cells.setdefault(
            (lat_cell, lon_cell),
            {
                "locality": complaint.locality,
                "total": 0,
                "active": 0,
                "resolved": 0,
                "active_cost": 0,
                "high": 0,
                "issues": {},
                "first": complaint.created_at,
                "last": complaint.created_at,
                "repairs": [],
            },
        )
        cell["total"] += 1
        cell["last"] = complaint.created_at
        issue = complaint.ai_detected_issue or "Road damage report"
        cell["issues"][issue] = cell["issues"].get(issue, 0) + 1
        if complaint.status == "Resolved":
            cell["resolved"] += 1
        else:
            cell["active"] += 1
            cell["active_cost"] += severity_cost.get(complaint.severity, 20)
            if complaint.severity == "High":
                cell["high"] += 1
        cell["repairs"].extend(repairs_by_complaint.get(complaint.id, []))

    result = []
    for (lat_cell, lon_cell), cell in cells.items():
        # This is an explainable indicator from complaint recurrence only,
        # not a weather-informed or validated prediction model.
        risk = min(
            100,
            cell["active"] * 30
            + max(0, cell["total"] - 1) * 12
            + cell["high"] * 18,
        )
        risk_level = "High" if risk >= 60 else "Moderate" if risk >= 30 else "Low"
        result.append(
            RoadDnaCell(
                latitude=lat_cell / 1000,
                longitude=lon_cell / 1000,
                locality=cell["locality"],
                road_quality_score=max(0, 100 - cell["active_cost"]),
                total_reports=cell["total"],
                active_damage_reports=cell["active"],
                resolved_reports=cell["resolved"],
                repair_records=len(cell["repairs"]),
                issue_history=cell["issues"],
                first_report_at=cell["first"],
                last_report_at=cell["last"],
                last_repair_at=max(
                    (repair.completed_at for repair in cell["repairs"]),
                    default=None,
                ),
                future_risk_score=risk,
                future_risk_level=risk_level,
            )
        )
    return sorted(
        result,
        key=lambda cell: (-cell.future_risk_score, cell.latitude, cell.longitude),
    )


@router.get("/mine", response_model=list[MyComplaintOut])
def my_complaints(
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> list[MyComplaintOut]:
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
    result = []
    for complaint in rows:
        out = MyComplaintOut.model_validate(complaint)
        out.status_history = [
            StatusUpdateOut.model_validate(update)
            for update in complaint.status_updates
        ]
        out.verification_state = access_service.verification_state(db, complaint)
        active_evidence = access_service.latest_active_evidence(db, complaint.id)
        feedback = (
            access_service.last_feedback(db, complaint.id, active_evidence.id)
            if active_evidence is not None
            else None
        )
        if feedback is not None:
            out.feedback_verdict = feedback.verdict
            out.feedback_note = feedback.note
            out.feedback_created_at = feedback.created_at
        result.append(out)
    return result


@router.get("/{code}", response_model=ComplaintOut)
def get_complaint(code: str, db: Session = Depends(get_db)) -> ComplaintOut:
    c = db.query(Complaint).filter(Complaint.complaint_code == code.strip()).first()
    if not c:
        raise HTTPException(status_code=404, detail="complaint_not_found")
    return _public_out(c)


@router.get("/{code}/notifications", response_model=list[NotificationOut])
def complaint_notifications(
    code: str,
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> list[NotificationOut]:
    """What this site can prove about messages for one complaint.

    Owner or staff only, and the rows carry masked addresses and real statuses
    (`queued`, `sent`, `failed`, `not_configured`, `skipped`) — the list is how
    the page avoids ever saying "we have notified the department".
    """
    c = db.query(Complaint).filter(Complaint.complaint_code == code.strip()).first()
    if not c:
        raise HTTPException(status_code=404, detail="complaint_not_found")
    if not access_service.can_view_detail(account, c):
        raise HTTPException(status_code=403, detail="not_your_complaint")
    return [NotificationOut.model_validate(n) for n in notify_service.summary_for(db, c.id)]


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
    return _admin_out(db, c)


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

    # Staff outside this complaint's department may not move it. Admins can, and
    # an unassigned complaint stays open to any staff member so intake works.
    if not access_service.can_write(staff, c):
        raise HTTPException(status_code=403, detail="not_your_complaint")

    new_status = payload.status.strip()
    if new_status not in STATUSES:
        raise HTTPException(status_code=422, detail="invalid_status")

    # A reason/remark is required when rejecting a complaint.
    if new_status == "Rejected" and not (payload.remarks and payload.remarks.strip()):
        raise HTTPException(status_code=422, detail="remark_required_to_reject")

    # A repair is not "Resolved" because someone typed it in. Proof is required,
    # and it is recorded through /api/repair/{code}/evidence, which also stamps
    # the completion time and the after-photo.
    if new_status == "Resolved":
        if not access_service.can_set_resolved(staff, c):
            raise HTTPException(status_code=403, detail="resolve_forbidden")
        if access_service.latest_active_evidence(db, c.id) is None:
            raise HTTPException(status_code=422, detail="resolution_needs_evidence")

    previous = c.status
    c.status = new_status
    if new_status == "Resolved" and c.resolved_at is None:
        c.resolved_at = datetime.now(timezone.utc)
    if previous == "Resolved" and new_status != "Resolved":
        c.reopened_count = (c.reopened_count or 0) + 1
        c.resolved_at = None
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
    # A status without a deadline cannot be tracked for overdue-ness.
    if c.due_at is None and new_status not in deadline_service.CLOSED_STATUSES:
        c.due_at = deadline_service.apply_deadline(c, deadline_service.rule_for(db, c))
    db.commit()
    db.refresh(c)

    audit.record(
        db, action="complaint.status_changed", account=staff,
        entity_type="complaint", entity_id=c.complaint_code,
        detail={"before": previous, "after": new_status, "remark": payload.remarks},
        ip=client_ip(request),
    )
    # Queued, never blocking: the status change is already committed. Delivery
    # happens in the background and is recorded honestly either way.
    owner = db.get(Account, c.account_id) if c.account_id else None
    deadline_service.notify_status_change(
        db, c, new_status, (owner.preferred_language if owner else None) or "en"
    )
    db.commit()
    return _public_out(c)
