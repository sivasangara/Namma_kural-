"""Rapid citizen reports and the volunteer response layer.

Citizen (any signed-in account):
  POST /api/rapid-reports                     raise a fight / crowd / barricade report
  GET  /api/rapid-reports/mine                own reports with their real timeline
  GET  /api/rapid-reports/{code}              track one report (public-safe, no reporter)
  POST /api/rapid-reports/{code}/cancel       reporter or staff closes it
  POST /api/volunteer-applications            apply to serve (changes NO role)
  GET  /api/volunteer-applications/mine

Volunteer / staff:
  GET  /api/volunteer/me                      own duty state
  PUT  /api/volunteer/me/duty                 go on/off duty, opt-in location
  GET  /api/volunteer/incidents               open nearby incidents
  GET  /api/volunteer/my-tasks                tasks this account took
  POST /api/rapid-reports/{code}/acknowledge  accept it (this is when the clock stops)
  POST /api/rapid-reports/{code}/arrived      record arrival
  POST /api/rapid-reports/{code}/clear        record the outcome

Authority:
  GET  /api/admin/rapid-reports               full queue, filters, reporter contact
  POST /api/rapid-reports/{code}/escalate     staff escalates explicitly
  GET  /api/admin/volunteers                  roster
  GET  /api/admin/volunteer-applications      approval queue
  POST /api/admin/volunteer-applications/{id}/approve|reject   admin only
  POST /api/admin/volunteers/{account_id}/verify               admin only

What this module guarantees, and what it deliberately does not:
  * The 5-minute figure is a TARGET measured against `ack_deadline`. When it
    passes with nobody having accepted, the report is Escalated and the citizen
    is told so. No endpoint ever says "help is on the way".
  * Status changes only when a real account performs the matching action, and
    every change writes a `rapid_response_events` row plus an audit entry.
  * `distance_km` is straight-line distance between two self-reported
    coordinates. It is not a route, a travel time or a safety claim, and the
    UI labels it as an estimate.
  * Roles are read from the account row, enforced here with `require_role`.
    Applying to volunteer grants nothing; only an admin's approval flips the
    role, and only from `citizen`.
"""
from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from auth import client_ip, require_admin, require_any_account, require_role
from config import settings
from database import get_db
from models import (
    Complaint,
    ROLE_CITIZEN,
    ROLE_VOLUNTEER,
    Account,
    RapidResponse,
    RapidResponseEvent,
    RepairEvidence,
    StatusUpdate,
    STAFF_ROLES,
    User,
    VolunteerApplication,
    VolunteerProfile,
    utcnow,
)
from schemas import (
    ComplaintOut,
    RAPID_STATUS_SET,
    RapidActionIn,
    RapidReportAdminOut,
    RapidReportCreate,
    RapidResponseOut,
    RapidResponseEventOut,
    VolunteerApplicationCreate,
    VolunteerApplicationOut,
    VolunteerApplicationReview,
    VolunteerDutyUpdate,
    VolunteerMeOut,
    VolunteerRosterOut,
)
from services import audit, evidence_service, rate_limit
from services.evidence_service import EvidenceRejected

logger = logging.getLogger("nammaseolution.volunteers")

router = APIRouter(prefix="/api", tags=["rapid response"])

# Anyone who may act on an incident: volunteers plus the authority roles.
require_responder = require_role(ROLE_VOLUNTEER, *STAFF_ROLES)

CODE_YEAR = 2026

# The emergency notice the citizen screen must show. These numbers are the
# national/police emergency lines for India and are shown as "call these for an
# emergency", never as something this app dispatches.
EMERGENCY_NOTICE = "For a medical or police emergency call 112 or 100 immediately."

_TARGET_NOTE = (
    "5 minutes is this prototype's response TARGET, not a promise. The status "
    "below reflects only actions a real volunteer or official recorded."
)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _next_code(db: Session) -> str:
    prefix = f"RR-{CODE_YEAR}-"
    count = (
        db.query(func.count(RapidResponse.id))
        .filter(RapidResponse.response_code.like(f"{prefix}%"))
        .scalar()
        or 0
    )
    seq = count + 1
    while db.query(RapidResponse.id).filter(
        RapidResponse.response_code == f"{prefix}{seq:04d}"
    ).first():
        seq += 1
    return f"{prefix}{seq:04d}"


def _haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line distance. Deliberately NOT a road distance."""
    if None in (lat1, lng1, lat2, lng2):
        return 0.0
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.asin(math.sqrt(a)), 2)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _escalate_overdue(db: Session) -> int:
    """Move overdue, unanswered reports into the authority queue.

    Called on the read paths so the citizen always sees the truth about the
    deadline that has already passed. It never invents a responder: the only
    thing it does is record that nobody answered in time.
    """
    now = utcnow()
    rows = (
        db.query(RapidResponse)
        .filter(
            RapidResponse.status == "Reported",
            RapidResponse.ack_deadline <= now,
        )
        .all()
    )
    for r in rows:
        r.status = "Escalated"
        r.escalated_at = now
        r.updated_at = now
        db.add(
            RapidResponseEvent(
                response_id=r.id,
                status="Escalated",
                note=(
                    "No volunteer recorded taking this within the target time. "
                    "Moved to the authority queue."
                ),
                actor_label="System",
                actor_role=None,
            )
        )
        audit.record(
            db, action="rapid.escalated", account=None,
            entity_type="rapid_response", entity_id=r.response_code,
            detail={"reason": "target_passed"},
        )
    if rows:
        db.commit()
    return len(rows)


def _open_filters(q):
    return q.filter(RapidResponse.status.in_(["Reported", "Escalated"]))


def _profile_for(db: Session, account: Account) -> VolunteerProfile:
    profile = db.get(VolunteerProfile, account.id)
    if profile is None:
        profile = VolunteerProfile(account_id=account.id)
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


def _task_counts(db: Session, account_id: int) -> tuple[int, int]:
    open_n = (
        db.query(func.count(RapidResponse.id))
        .filter(
            RapidResponse.assigned_account_id == account_id,
            RapidResponse.status.in_(["Acknowledged", "On Scene"]),
        )
        .scalar()
        or 0
    )
    done_n = (
        db.query(func.count(RapidResponse.id))
        .filter(
            RapidResponse.assigned_account_id == account_id,
            RapidResponse.status == "Cleared",
        )
        .scalar()
        or 0
    )
    return int(open_n), int(done_n)


def _completed_complaint_count(db: Session, account_id: int) -> int:
    """Count non-demo assigned complaints resolved by this volunteer with active proof."""
    return int(
        db.query(func.count(func.distinct(Complaint.id)))
        .join(RepairEvidence, RepairEvidence.complaint_id == Complaint.id)
        .filter(
            Complaint.assigned_account_id == account_id,
            Complaint.status == "Resolved",
            Complaint.is_demo.is_(False),
            RepairEvidence.recorded_by_account_id == account_id,
            RepairEvidence.recorded_by_role == ROLE_VOLUNTEER,
            RepairEvidence.superseded_by_id.is_(None),
            RepairEvidence.is_demo.is_(False),
        )
        .scalar()
        or 0
    )


def _performance_level(completed_complaints: int) -> int:
    """Levels 1–4 cover five qualifying complaints each; level 5 starts at 20."""
    return min(5, max(1, completed_complaints // 5 + 1))


def _add_performance(db: Session, account_id: int, out: VolunteerMeOut) -> None:
    out.completed_complaints = _completed_complaint_count(db, account_id)
    out.performance_level = _performance_level(out.completed_complaints)
    out.government_posting_consideration = out.performance_level == 5


def _timeline(r: RapidResponse, *, redact_reporter: bool) -> list[RapidResponseEventOut]:
    """The recorded steps of one report.

    With `redact_reporter` the citizen's own name is replaced by the word
    "Reporter": tracking a code must never reveal who filed the report. The
    authority view keeps the real labels, because it also carries the reporter
    fields and needs to know who did what.
    """
    steps = []
    for e in r.events:
        step = RapidResponseEventOut.model_validate(e)
        if redact_reporter and r.account_id and e.actor_account_id == r.account_id:
            step.actor_label = "Reporter"
        steps.append(step)
    return steps


def _out(r: RapidResponse) -> RapidResponseOut:
    """Public-safe view + the countdown computed from real columns.

    The timeline is exactly the rows real accounts recorded — nothing is
    synthesised here.
    """
    out = RapidResponseOut.model_validate(r)
    out.events = _timeline(r, redact_reporter=True)
    out.complaint_code = r.complaint.complaint_code if r.complaint else None
    out.has_before_photo = bool(r.before_file)
    remaining = int((_as_utc(r.ack_deadline) - utcnow()).total_seconds())
    out.seconds_remaining = remaining
    out.target_passed = r.status == "Escalated" or (r.status == "Reported" and remaining <= 0)
    out.response_made = r.acknowledged_at is not None
    return out


def _link_assigned_complaint(
    db: Session, report: RapidResponse, volunteer: Account, now: datetime
) -> Complaint:
    complaint = db.get(Complaint, report.complaint_id) if report.complaint_id else None
    if complaint is None:
        complaint = (
            db.query(Complaint)
            .filter(Complaint.complaint_code == report.response_code)
            .first()
        )
        if complaint is not None:
            report.complaint_id = complaint.id
    if complaint is None:
        reporter = db.get(Account, report.account_id) if report.account_id else None
        if reporter is None:
            raise HTTPException(status_code=409, detail="reporter_account_missing")
        user = db.get(User, reporter.user_id) if reporter.user_id else None
        if user is None and reporter.mobile:
            user = db.query(User).filter(User.mobile == reporter.mobile).first()
        if user is None:
            user = User(
                name=reporter.display_name,
                mobile=reporter.mobile or f"rapid-{reporter.id}",
                email=reporter.email,
            )
            db.add(user)
            db.flush()
            if reporter.user_id is None:
                reporter.user_id = user.id

        complaint = Complaint(
            complaint_code=report.response_code,
            user_id=user.id,
            account_id=report.account_id,
            category="Public Safety",
            description=report.description,
            severity="High",
            latitude=report.latitude,
            longitude=report.longitude,
            address=report.address,
            locality=report.locality,
            taluk=report.taluk,
            district=report.district,
            zone=report.zone,
            ward=report.ward,
            status="Reported",
            image_url=(
                f"/api/rapid-reports/{report.response_code}/before-image"
                if report.before_file else None
            ),
            is_demo=report.is_demo,
            created_at=report.created_at,
        )
        db.add(complaint)
        db.flush()
        db.add(StatusUpdate(
            complaint_id=complaint.id,
            status="Reported",
            remarks="Urgent report raised by citizen.",
            updated_by="Reporter",
            created_at=report.created_at,
        ))
        report.complaint_id = complaint.id

    if complaint.status == "Resolved":
        raise HTTPException(status_code=409, detail="linked_complaint_already_resolved")
    if complaint.assigned_account_id not in (None, volunteer.id):
        raise HTTPException(status_code=409, detail="linked_complaint_already_assigned")
    complaint.assigned_account_id = volunteer.id
    complaint.assigned_at = complaint.assigned_at or now
    complaint.status = "In Progress"
    complaint.updated_at = now
    if report.before_file and not complaint.image_url:
        complaint.image_url = f"/api/rapid-reports/{report.response_code}/before-image"
    db.add(StatusUpdate(
        complaint_id=complaint.id,
        status="In Progress",
        remarks=f"Urgent report accepted by {volunteer.display_name}.",
        updated_by=f"{volunteer.display_name} ({volunteer.role})",
        created_at=now,
    ))
    db.flush()
    return complaint


def _link_legacy_assigned_reports(db: Session, account: Account) -> None:
    """Make reports accepted by older app versions available as repair tasks."""
    reports = (
        db.query(RapidResponse)
        .filter(
            RapidResponse.assigned_account_id == account.id,
            RapidResponse.complaint_id.is_(None),
            RapidResponse.status.in_(("Acknowledged", "On Scene", "Cleared")),
        )
        .all()
    )
    linked = []
    for report in reports:
        previous_status = report.status
        complaint = _link_assigned_complaint(
            db,
            report,
            account,
            report.assigned_at or report.acknowledged_at or utcnow(),
        )
        if previous_status == "Cleared":
            now = utcnow()
            note = (
                "Reopened to collect the required before- and after-repair photos; "
                "the earlier completion had no repair evidence."
            )
            report.status = "On Scene"
            report.cleared_at = None
            report.outcome_note = None
            report.updated_at = now
            complaint.updated_at = now
            db.add(RapidResponseEvent(
                response_id=report.id,
                status="On Scene",
                note=note,
                actor_label="System",
                actor_role="system",
                created_at=now,
            ))
            db.add(StatusUpdate(
                complaint_id=complaint.id,
                status="In Progress",
                remarks=note,
                updated_by="System",
                created_at=now,
            ))
        linked.append((report, previous_status, complaint))
    if reports:
        db.commit()
        for report, previous_status, complaint in linked:
            audit.record(
                db,
                action="rapid.legacy_reconciled",
                actor_label="System",
                entity_type="rapid_response",
                entity_id=report.response_code,
                detail={
                    "previous_status": previous_status,
                    "status": report.status,
                    "complaint_code": complaint.complaint_code,
                },
            )


def _assigned_name(db: Session, r: RapidResponse) -> str | None:
    if not r.assigned_account_id:
        return None
    acc = db.get(Account, r.assigned_account_id)
    return acc.display_name if acc else None


def _add_event(db: Session, r: RapidResponse, actor: Account, note: str | None) -> None:
    db.add(
        RapidResponseEvent(
            response_id=r.id,
            status=r.status,
            note=note,
            actor_account_id=actor.id,
            actor_label=actor.display_name,
            actor_role=actor.role,
        )
    )


def _get_report(db: Session, code: str) -> RapidResponse:
    r = db.query(RapidResponse).filter(
        RapidResponse.response_code == code.strip().upper()
    ).first()
    if not r:
        raise HTTPException(status_code=404, detail="report_not_found")
    return r


@router.post("/rapid-reports/{code}/before-image", response_model=RapidResponseOut)
async def upload_rapid_before_image(
    code: str,
    file: UploadFile = File(...),
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> RapidResponseOut:
    report = _get_report(db, code)
    if report.account_id != account.id:
        raise HTTPException(status_code=403, detail="before_photo_forbidden")
    if report.status != "Reported":
        raise HTTPException(status_code=409, detail="before_photo_closed")
    if report.before_file:
        raise HTTPException(status_code=409, detail="before_photo_already_uploaded")

    data = await file.read()
    try:
        mime = evidence_service.validate_image(file.filename, data)
        name = evidence_service.store(report.response_code, data, mime)
    except EvidenceRejected as exc:
        raise HTTPException(status_code=422, detail=exc.code) from exc

    report.before_file = name
    report.before_mime = mime
    report.before_bytes = len(data)
    db.commit()
    db.refresh(report)
    return _out(report)


@router.get("/rapid-reports/{code}/before-image")
def read_rapid_before_image(
    code: str,
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> FileResponse:
    report = _get_report(db, code)
    may_view = (
        account.id in (report.account_id, report.assigned_account_id)
        or account.role in STAFF_ROLES
    )
    if not may_view:
        raise HTTPException(status_code=403, detail="before_photo_forbidden")
    if not report.before_file:
        raise HTTPException(status_code=404, detail="before_photo_missing")
    try:
        path, mime = evidence_service.read(report.before_file)
    except EvidenceRejected as exc:
        raise HTTPException(status_code=404, detail=exc.code) from exc
    return FileResponse(path, media_type=mime, filename=path.name)


def _require_respondable(r: RapidResponse) -> None:
    if r.status in ("Cleared", "Cancelled"):
        raise HTTPException(status_code=409, detail="report_closed")


# ---------------------------------------------------------------------------
# citizen: raise + track
# ---------------------------------------------------------------------------
@router.post("/rapid-reports", response_model=dict)
def create_rapid_report(
    payload: RapidReportCreate,
    request: Request,
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> dict:
    if not settings.RAPID_RESPONSE_ENABLED:
        raise HTTPException(status_code=403, detail="rapid_response_disabled")
    rate_limit.enforce(request, "rapid_report_create", settings.RATE_LIMIT_RAPID,
                       extra_key=str(account.id))

    _escalate_overdue(db)

    now = utcnow()
    target = settings.RAPID_RESPONSE_TARGET_SECONDS

    # How many on-duty volunteers the matcher actually saw. Stored on the row so
    # the citizen's screen can say "2 volunteers were on duty" instead of
    # implying one is coming.
    on_duty = (
        db.query(VolunteerProfile)
        .join(Account, Account.id == VolunteerProfile.account_id)
        .filter(
            VolunteerProfile.on_duty.is_(True),
            Account.is_active.is_(True),
            Account.role == ROLE_VOLUNTEER,
        )
        .all()
    )
    near = [
        p for p in on_duty
        if p.latitude is not None
        and _haversine_km(payload.latitude, payload.longitude, p.latitude, p.longitude)
        <= (p.radius_km or settings.RAPID_RESPONSE_RADIUS_KM)
    ]

    report = RapidResponse(
        response_code=_next_code(db),
        account_id=account.id,
        kind=payload.kind,
        description=payload.description.strip(),
        latitude=payload.latitude,
        longitude=payload.longitude,
        address=payload.address,
        locality=payload.locality,
        taluk=payload.taluk,
        district=payload.district,
        zone=payload.zone,
        ward=payload.ward,
        status="Reported",
        target_seconds=target,
        ack_deadline=now + timedelta(seconds=target),
        volunteers_notified=len(near),
        is_demo=False,
    )
    db.add(report)
    db.flush()
    _add_event(db, report, account, "Report raised by citizen.")
    db.commit()
    db.refresh(report)

    audit.record(
        db, action="rapid.created", account=account,
        entity_type="rapid_response", entity_id=report.response_code,
        detail={"kind": report.kind, "locality": report.locality,
                "volunteers_on_duty": len(on_duty), "volunteers_nearby": len(near)},
        ip=client_ip(request),
    )

    return {
        "response_code": report.response_code,
        "report": _out(report).model_dump(),
        "target_seconds": target,
        "target_note": _TARGET_NOTE,
        "emergency_notice": EMERGENCY_NOTICE,
        "message": "report_recorded",
    }


@router.get("/rapid-reports/mine", response_model=list[RapidResponseOut])
def my_rapid_reports(
    limit: int = Query(50, le=200),
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> list[RapidResponseOut]:
    _escalate_overdue(db)
    rows = (
        db.query(RapidResponse)
        .filter(RapidResponse.account_id == account.id)
        .order_by(RapidResponse.created_at.desc())
        .limit(limit)
        .all()
    )
    out = []
    for r in rows:
        item = _out(r)
        item.assigned_name = _assigned_name(db, r)
        out.append(item)
    return out


@router.get("/rapid-reports/{code}", response_model=RapidResponseOut)
def get_rapid_report(code: str, db: Session = Depends(get_db)) -> RapidResponseOut:
    """Track a report by its code. Returns no reporter identity."""
    _escalate_overdue(db)
    r = _get_report(db, code)
    item = _out(r)
    item.assigned_name = _assigned_name(db, r)
    return item


@router.post("/rapid-reports/{code}/cancel", response_model=RapidResponseOut)
def cancel_rapid_report(
    code: str,
    payload: RapidActionIn,
    request: Request,
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> RapidResponseOut:
    r = _get_report(db, code)
    if r.account_id != account.id and account.role not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="insufficient_role")
    _require_respondable(r)
    r.status = "Cancelled"
    r.cancelled_at = utcnow()
    r.outcome_note = payload.note or r.outcome_note
    _add_event(db, r, account, payload.note or "Cancelled by reporter.")
    db.commit()
    db.refresh(r)
    audit.record(
        db, action="rapid.cancelled", account=account,
        entity_type="rapid_response", entity_id=r.response_code,
        detail={"note": payload.note}, ip=client_ip(request),
    )
    return _out(r)


# ---------------------------------------------------------------------------
# volunteer: duty + tasks
# ---------------------------------------------------------------------------
@router.get("/volunteer/me", response_model=VolunteerMeOut)
def volunteer_me(
    account: Account = Depends(require_responder),
    db: Session = Depends(get_db),
) -> VolunteerMeOut:
    profile = _profile_for(db, account)
    open_n, done_n = _task_counts(db, account.id)
    out = VolunteerMeOut.model_validate(profile)
    out.display_name = account.display_name
    out.role = account.role
    out.open_tasks = open_n
    out.completed_tasks = done_n
    _add_performance(db, account.id, out)
    return out


@router.put("/volunteer/me/duty", response_model=VolunteerMeOut)
def set_duty(
    payload: VolunteerDutyUpdate,
    request: Request,
    account: Account = Depends(require_role(ROLE_VOLUNTEER)),
    db: Session = Depends(get_db),
) -> VolunteerMeOut:
    """On/off duty for a volunteer account.

    Location is only stored when the volunteer opted in on this call; a client
    cannot silently push coordinates.
    """
    rate_limit.enforce(request, "volunteer_duty", 60, extra_key=str(account.id))
    profile = _profile_for(db, account)
    was = profile.on_duty
    profile.on_duty = payload.on_duty
    profile.duty_since = utcnow() if (payload.on_duty and not was) else (
        profile.duty_since if payload.on_duty else None
    )
    if payload.radius_km:
        profile.radius_km = payload.radius_km
    if payload.share_location and payload.latitude is not None:
        profile.latitude = payload.latitude
        profile.longitude = payload.longitude
        profile.location_at = utcnow()
    db.commit()
    db.refresh(profile)
    audit.record(
        db, action="volunteer.duty", account=account,
        entity_type="volunteer_profile", entity_id=account.id,
        detail={"on_duty": profile.on_duty, "shared_location": payload.share_location},
        ip=client_ip(request),
    )
    open_n, done_n = _task_counts(db, account.id)
    out = VolunteerMeOut.model_validate(profile)
    out.display_name = account.display_name
    out.role = account.role
    out.open_tasks = open_n
    out.completed_tasks = done_n
    _add_performance(db, account.id, out)
    return out


@router.get("/volunteer/incidents", response_model=list[RapidResponseOut])
def nearby_incidents(
    latitude: float | None = Query(None, ge=-90, le=90),
    longitude: float | None = Query(None, ge=-180, le=180),
    radius_km: float | None = Query(None, ge=0.2, le=50),
    account: Account = Depends(require_responder),
    db: Session = Depends(get_db),
) -> list[RapidResponseOut]:
    """Unassigned incidents, nearest first when the caller shares a position.

    `distance_km` here is computed live for sorting and is a straight-line
    estimate between two self-reported points — never a route or a travel time.
    """
    _escalate_overdue(db)
    q = db.query(RapidResponse).filter(
        RapidResponse.status.in_(["Reported", "Escalated"]),
        RapidResponse.assigned_account_id.is_(None),
    )
    rows = q.order_by(RapidResponse.created_at.desc()).limit(100).all()
    items = []
    for r in rows:
        item = _out(r)
        if latitude is not None and longitude is not None:
            item.distance_km = _haversine_km(latitude, longitude, r.latitude, r.longitude)
        items.append(item)
    if latitude is not None and longitude is not None:
        limit = radius_km or settings.RAPID_RESPONSE_RADIUS_KM
        items.sort(key=lambda i: (i.distance_km is None, i.distance_km or 0))
        items = [i for i in items if i.distance_km is not None and i.distance_km <= limit]
    return items


@router.get("/volunteer/my-tasks", response_model=list[RapidResponseOut])
def my_tasks(
    account: Account = Depends(require_responder),
    db: Session = Depends(get_db),
) -> list[RapidResponseOut]:
    _escalate_overdue(db)
    _link_legacy_assigned_reports(db, account)
    rows = (
        db.query(RapidResponse)
        .filter(RapidResponse.assigned_account_id == account.id)
        .order_by(RapidResponse.created_at.desc())
        .limit(100)
        .all()
    )
    items = []
    for r in rows:
        item = _out(r)
        item.assigned_name = account.display_name
        items.append(item)
    return items


@router.get("/volunteer/complaints", response_model=list[ComplaintOut])
def assigned_complaints(
    account: Account = Depends(require_role(ROLE_VOLUNTEER)),
    db: Session = Depends(get_db),
) -> list[ComplaintOut]:
    """Public-safe complaint records assigned specifically to this volunteer."""
    _link_legacy_assigned_reports(db, account)
    rows = (
        db.query(Complaint)
        .filter(Complaint.assigned_account_id == account.id)
        .order_by(Complaint.updated_at.desc())
        .all()
    )
    return [ComplaintOut.model_validate(complaint) for complaint in rows]


# ---------------------------------------------------------------------------
# the response lifecycle — every step needs a real actor
# ---------------------------------------------------------------------------
def _transition(db, r, account, *, status, when_attr, note, action, request, extra=None):
    r.status = status
    setattr(r, when_attr, utcnow())
    if extra:
        for k, v in extra.items():
            setattr(r, k, v)
    r.updated_at = utcnow()
    _add_event(db, r, account, note)
    db.commit()
    db.refresh(r)
    audit.record(
        db, action=action, account=account,
        entity_type="rapid_response", entity_id=r.response_code,
        detail={"status": status, "note": note}, ip=client_ip(request),
    )
    return r


@router.post("/rapid-reports/{code}/acknowledge", response_model=RapidResponseOut)
def acknowledge(
    code: str,
    payload: RapidActionIn,
    request: Request,
    account: Account = Depends(require_responder),
    db: Session = Depends(get_db),
) -> RapidResponseOut:
    """The account calling this accepts the task — this is the moment the
    target stops, and the only moment the UI may say anyone responded."""
    r = _get_report(db, code)
    _require_respondable(r)
    if r.assigned_account_id and r.assigned_account_id != account.id:
        raise HTTPException(status_code=409, detail="already_taken")
    if account.role == ROLE_VOLUNTEER:
        profile = _profile_for(db, account)
        if not profile.on_duty:
            raise HTTPException(status_code=409, detail="not_on_duty")
    else:
        profile = None

    now = utcnow()
    distance = None
    if profile and profile.latitude is not None:
        distance = _haversine_km(profile.latitude, profile.longitude, r.latitude, r.longitude)

    _link_assigned_complaint(db, r, account, now)
    r = _transition(
        db, r, account,
        status="Acknowledged", when_attr="acknowledged_at",
        note=payload.note or "Accepted by responder.",
        action="rapid.acknowledged", request=request,
        extra={
            "assigned_account_id": account.id,
            "assigned_at": now,
            "acknowledged_at": now,
            "distance_km": distance,
        },
    )
    out = _out(r)
    out.assigned_name = account.display_name
    return out


@router.post("/rapid-reports/{code}/arrived", response_model=RapidResponseOut)
def mark_arrived(
    code: str,
    payload: RapidActionIn,
    request: Request,
    account: Account = Depends(require_responder),
    db: Session = Depends(get_db),
) -> RapidResponseOut:
    r = _get_report(db, code)
    _require_respondable(r)
    if r.status not in ("Acknowledged", "Escalated"):
        raise HTTPException(status_code=409, detail="accept_first")
    if r.assigned_account_id != account.id and account.role not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="not_assigned_to_you")
    r = _transition(
        db, r, account,
        status="On Scene", when_attr="arrived_at",
        note=payload.note or "Arrived at the location.",
        action="rapid.arrived", request=request,
        extra={"arrived_at": utcnow()},
    )
    out = _out(r)
    out.assigned_name = _assigned_name(db, r)
    return out


@router.post("/rapid-reports/{code}/clear", response_model=RapidResponseOut)
def mark_cleared(
    code: str,
    payload: RapidActionIn,
    request: Request,
    account: Account = Depends(require_responder),
    db: Session = Depends(get_db),
) -> RapidResponseOut:
    """Closing an incident requires the responder's own words about what
    happened — a blank "cleared" is not accepted."""
    note = (payload.note or "").strip()
    if len(note) < 5:
        raise HTTPException(status_code=422, detail="outcome_note_required")
    r = _get_report(db, code)
    _require_respondable(r)
    if r.assigned_account_id != account.id and account.role not in STAFF_ROLES:
        raise HTTPException(status_code=403, detail="not_assigned_to_you")
    if r.complaint_id is not None:
        raise HTTPException(status_code=409, detail="completion_requires_repair_evidence")
    r = _transition(
        db, r, account,
        status="Cleared", when_attr="cleared_at",
        note=note, action="rapid.cleared", request=request,
        extra={"cleared_at": utcnow(), "outcome_note": note},
    )
    out = _out(r)
    out.assigned_name = _assigned_name(db, r)
    return out


@router.post("/rapid-reports/{code}/escalate", response_model=RapidResponseOut)
def escalate(
    code: str,
    payload: RapidActionIn,
    request: Request,
    staff: Account = Depends(require_role(*STAFF_ROLES)),
    db: Session = Depends(get_db),
) -> RapidResponseOut:
    r = _get_report(db, code)
    _require_respondable(r)
    if r.status in ("Escalated",):
        raise HTTPException(status_code=409, detail="already_escalated")
    r = _transition(
        db, r, staff,
        status="Escalated", when_attr="escalated_at",
        note=payload.note or "Escalated to the authority queue.",
        action="rapid.escalated", request=request,
        extra={"escalated_at": utcnow()},
    )
    return _out(r)


# ---------------------------------------------------------------------------
# authority queue
# ---------------------------------------------------------------------------
@router.get("/admin/rapid-reports", response_model=list[RapidReportAdminOut])
def admin_list(
    status: str | None = Query(None, max_length=16),
    kind: str | None = Query(None, max_length=32),
    scope: str = Query("all", pattern="^(all|open|escalated|closed)$"),
    limit: int = Query(100, le=500),
    staff: Account = Depends(require_role(*STAFF_ROLES)),
    db: Session = Depends(get_db),
) -> list[RapidReportAdminOut]:
    _escalate_overdue(db)
    if status and status not in RAPID_STATUS_SET:
        raise HTTPException(status_code=422, detail="invalid_status")
    q = db.query(RapidResponse)
    if status:
        q = q.filter(RapidResponse.status == status)
    if kind:
        q = q.filter(RapidResponse.kind == kind)
    if scope == "open":
        q = _open_filters(q)
    elif scope == "escalated":
        q = q.filter(RapidResponse.status == "Escalated")
    elif scope == "closed":
        q = q.filter(RapidResponse.status.in_(["Cleared", "Cancelled"]))
    rows = q.order_by(RapidResponse.created_at.desc()).limit(limit).all()

    items = []
    for r in rows:
        out = RapidReportAdminOut.model_validate(_out(r).model_dump())
        # The authority sees the real actor labels and the reporter contact:
        # this endpoint is role-gated above, and follow-up needs both.
        out.events = _timeline(r, redact_reporter=False)
        out.assigned_name = _assigned_name(db, r)
        acc = db.get(Account, r.account_id) if r.account_id else None
        if acc:
            out.reporter_name = acc.display_name
            out.reporter_mobile = acc.mobile
            out.reporter_email = acc.email
        items.append(out)
    return items


# ---------------------------------------------------------------------------
# volunteer applications — citizen applies, ADMIN approves
# ---------------------------------------------------------------------------
@router.post("/volunteer-applications", response_model=VolunteerApplicationOut)
def apply_as_volunteer(
    payload: VolunteerApplicationCreate,
    request: Request,
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> VolunteerApplicationOut:
    """Record an application. Nothing here changes the account's role."""
    rate_limit.enforce(request, "volunteer_apply", 5, extra_key=str(account.id))
    if account.role != ROLE_CITIZEN:
        raise HTTPException(status_code=409, detail="already_issued_role")
    pending = (
        db.query(VolunteerApplication)
        .filter(
            VolunteerApplication.account_id == account.id,
            VolunteerApplication.status == "pending",
        )
        .first()
    )
    if pending:
        raise HTTPException(status_code=409, detail="application_already_pending")

    app = VolunteerApplication(
        account_id=account.id,
        full_name=payload.full_name.strip(),
        mobile=payload.mobile or account.mobile,
        email=(account.email or payload.email),
        service_area=payload.service_area,
        reason=payload.reason,
        status="pending",
    )
    db.add(app)
    db.commit()
    db.refresh(app)
    audit.record(
        db, action="volunteer.application_submitted", account=account,
        entity_type="volunteer_application", entity_id=app.id,
        detail={"service_area": app.service_area}, ip=client_ip(request),
    )
    return VolunteerApplicationOut.model_validate(app)


@router.get("/volunteer-applications/mine", response_model=VolunteerApplicationOut)
def my_application(
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> VolunteerApplicationOut:
    app = (
        db.query(VolunteerApplication)
        .filter(VolunteerApplication.account_id == account.id)
        .order_by(VolunteerApplication.created_at.desc())
        .first()
    )
    if not app:
        raise HTTPException(status_code=404, detail="no_application")
    return VolunteerApplicationOut.model_validate(app)


@router.get("/admin/volunteer-applications", response_model=list[VolunteerApplicationOut])
def admin_applications(
    status: str = Query("pending", pattern="^(pending|approved|rejected|all)$"),
    staff: Account = Depends(require_role(*STAFF_ROLES)),
    db: Session = Depends(get_db),
) -> list[VolunteerApplicationOut]:
    q = db.query(VolunteerApplication)
    if status != "all":
        q = q.filter(VolunteerApplication.status == status)
    rows = q.order_by(VolunteerApplication.created_at.desc()).limit(200).all()
    return [VolunteerApplicationOut.model_validate(a) for a in rows]


@router.post("/admin/volunteer-applications/{app_id}/approve",
             response_model=VolunteerApplicationOut)
def approve_application(
    app_id: int,
    payload: VolunteerApplicationReview,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> VolunteerApplicationOut:
    """The ONLY path that grants the volunteer role, and it needs an admin.

    A pending application from a citizen becomes `volunteer`. An account that
    already holds another role is not silently re-assigned.
    """
    app = db.get(VolunteerApplication, app_id)
    if not app:
        raise HTTPException(status_code=404, detail="application_not_found")
    if app.status != "pending":
        raise HTTPException(status_code=409, detail="already_reviewed")
    account = db.get(Account, app.account_id)
    if not account or not account.is_active:
        raise HTTPException(status_code=409, detail="account_unavailable")
    if account.role != ROLE_CITIZEN:
        raise HTTPException(status_code=409, detail="account_role_changed")

    account.role = ROLE_VOLUNTEER
    app.status = "approved"
    app.review_note = payload.note
    app.reviewed_by = admin.id
    app.reviewed_at = utcnow()
    db.flush()
    profile = db.get(VolunteerProfile, account.id)
    if profile is None:
        db.add(VolunteerProfile(
            account_id=account.id,
            service_area=app.service_area,
            phone=app.mobile or account.mobile,
        ))
    db.commit()
    db.refresh(app)
    audit.record(
        db, action="volunteer.approved", account=admin,
        entity_type="volunteer_application", entity_id=app.id,
        detail={"account_id": account.id, "role": "volunteer"},
        ip=client_ip(request),
    )
    return VolunteerApplicationOut.model_validate(app)


@router.post("/admin/volunteer-applications/{app_id}/reject",
             response_model=VolunteerApplicationOut)
def reject_application(
    app_id: int,
    payload: VolunteerApplicationReview,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> VolunteerApplicationOut:
    app = db.get(VolunteerApplication, app_id)
    if not app:
        raise HTTPException(status_code=404, detail="application_not_found")
    if app.status != "pending":
        raise HTTPException(status_code=409, detail="already_reviewed")
    app.status = "rejected"
    app.review_note = payload.note
    app.reviewed_by = admin.id
    app.reviewed_at = utcnow()
    db.commit()
    db.refresh(app)
    audit.record(
        db, action="volunteer.rejected", account=admin,
        entity_type="volunteer_application", entity_id=app.id,
        detail={"note": payload.note}, ip=client_ip(request),
    )
    return VolunteerApplicationOut.model_validate(app)


@router.get("/admin/volunteers", response_model=list[VolunteerRosterOut])
def admin_roster(
    staff: Account = Depends(require_role(*STAFF_ROLES)),
    db: Session = Depends(get_db),
) -> list[VolunteerRosterOut]:
    rows = (
        db.query(VolunteerProfile)
        .join(Account, Account.id == VolunteerProfile.account_id)
        .filter(Account.role == ROLE_VOLUNTEER)
        .order_by(VolunteerProfile.on_duty.desc(), Account.display_name.asc())
        .limit(500)
        .all()
    )
    items = []
    for p in rows:
        out = VolunteerRosterOut.model_validate(p)
        acc = db.get(Account, p.account_id)
        out.display_name = acc.display_name if acc else "?"
        out.is_active = bool(acc and acc.is_active)
        out.open_tasks, out.completed_tasks = _task_counts(db, p.account_id)
        items.append(out)
    return items


@router.post("/admin/volunteers/{account_id}/verify", response_model=VolunteerRosterOut)
def verify_volunteer(
    account_id: int,
    payload: VolunteerApplicationReview,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> VolunteerRosterOut:
    """Record that an admin checked this volunteer's identity documents.

    Until this is true the UI must not describe the volunteer as verified.
    """
    account = db.get(Account, account_id)
    if not account or account.role != ROLE_VOLUNTEER:
        raise HTTPException(status_code=404, detail="volunteer_not_found")
    profile = _profile_for(db, account)
    profile.identity_verified = True
    profile.verified_by = admin.id
    profile.verified_at = utcnow()
    db.commit()
    db.refresh(profile)
    audit.record(
        db, action="volunteer.identity_verified", account=admin,
        entity_type="volunteer_profile", entity_id=account.id,
        detail={"note": payload.note}, ip=client_ip(request),
    )
    out = VolunteerRosterOut.model_validate(profile)
    out.display_name = account.display_name
    out.is_active = account.is_active
    return out
