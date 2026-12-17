"""Repair verification endpoints (feature 1).

GET    /api/repair/{code}                       what one viewer may see
POST   /api/repair/{code}/assign                internal department/officer assignment
POST   /api/repair/{code}/evidence              record proof (staff or assigned volunteer)
GET    /api/repair/{code}/evidence/{eid}/file   the stored photo, authorization-checked
POST   /api/repair/{code}/feedback              the complainant confirms or disputes
POST   /api/repair-review/{id}/accept           staff reopens after a dispute
POST   /api/repair-review/{id}/reject           staff declines to reopen, with a reason

Two rules shape every route here:

  * `Resolved` cannot be reached without evidence, and evidence cannot come from
    a citizen — both checks live in these handlers, not in the UI;
  * evidence files are served one at a time after an access decision. They are
    stored outside the static mount, so no unlisted URL can reach them.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from auth import client_ip, get_current_account, require_any_account, require_role, require_staff
from config import settings
from database import get_db
from models import (
    Account,
    CitizenFeedback,
    Complaint,
    Department,
    RepairEvidence,
    ReviewRequest,
    ROLE_ADMIN,
    ROLE_VOLUNTEER,
    RapidResponse,
    RapidResponseEvent,
    STAFF_ROLES,
    StatusUpdate,
    VolunteerProfile,
    utcnow,
)
from schemas import (
    CitizenFeedbackIn,
    CitizenFeedbackOut,
    ComplaintAssignIn,
    NotificationOut,
    RepairEvidenceOut,
    RepairEvidenceOCROut,
    RepairViewOut,
    ReviewHandleIn,
    ReviewRequestOut,
)
from services import (
    access_service,
    audit,
    deadline_service,
    evidence_service,
    notify_service,
    ocr_service,
    rate_limit,
)
from services.evidence_service import EvidenceRejected

router = APIRouter(prefix="/api", tags=["repair"])

STAFF_FOR_ASSIGNMENT = set(STAFF_ROLES)
require_repair_worker = require_role(ROLE_VOLUNTEER, *STAFF_ROLES)


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------
def _get_complaint(db: Session, code: str) -> Complaint:
    c = db.query(Complaint).filter(
        Complaint.complaint_code == (code or "").strip()
    ).first()
    if not c:
        raise HTTPException(status_code=404, detail="complaint_not_found")
    return c


def _owner_account(db: Session, complaint: Complaint) -> Optional[Account]:
    if complaint.account_id is None:
        return None
    return db.get(Account, complaint.account_id)


def _lang(account: Optional[Account], complaint: Complaint, db: Session) -> str:
    """Language of the *recipient*, not of whoever is acting right now."""
    target = account or _owner_account(db, complaint)
    return (target.preferred_language if target else None) or "en"


def _department_name(db: Session, complaint: Complaint) -> Optional[str]:
    if complaint.department_id is None:
        return None
    dept = db.get(Department, complaint.department_id)
    return dept.name if dept else None


def _officer_name(db: Session, complaint: Complaint) -> Optional[str]:
    if complaint.assigned_account_id is None:
        return None
    acc = db.get(Account, complaint.assigned_account_id)
    return acc.display_name if acc else None


def _evidence_out(e: RepairEvidence, code: str, *, authorized: bool) -> RepairEvidenceOut:
    out = RepairEvidenceOut.model_validate(e)
    out.has_after = bool(e.after_file)
    out.has_before = bool(e.before_file or e.original_image_url)
    out.original_url = e.original_image_url
    if authorized and e.after_file:
        out.after_url = f"/api/repair/{code}/evidence/{e.id}/file"
    if authorized and e.before_file:
        out.before_url = f"/api/repair/{code}/evidence/{e.id}/before-file"
    elif authorized and e.original_image_url and e.original_image_url.startswith("/api/"):
        out.before_url = e.original_image_url
    return out


def _build_view(db: Session, c: Complaint, account: Optional[Account]) -> RepairViewOut:
    may_see_evidence = access_service.can_view_evidence(account, c)
    evidence_rows = []
    if may_see_evidence:
        rows = (
            db.query(RepairEvidence)
            .filter(RepairEvidence.complaint_id == c.id)
            .order_by(RepairEvidence.created_at.desc())
            .limit(50)
            .all()
        )
        evidence_rows = [_evidence_out(e, c.complaint_code, authorized=True) for e in rows]

    feedback_rows: list[CitizenFeedbackOut] = []
    review_rows: list[ReviewRequestOut] = []
    notification_rows: list[NotificationOut] = []
    if may_see_evidence:
        feedback_rows = [
            CitizenFeedbackOut.model_validate(f)
            for f in db.query(CitizenFeedback)
            .filter(CitizenFeedback.complaint_id == c.id)
            .order_by(CitizenFeedback.created_at.desc())
            .limit(50)
            .all()
        ]
        review_rows = [
            ReviewRequestOut.model_validate(r)
            for r in db.query(ReviewRequest)
            .filter(ReviewRequest.complaint_id == c.id)
            .order_by(ReviewRequest.created_at.desc())
            .limit(50)
            .all()
        ]
        notification_rows = [
            NotificationOut.model_validate(n)
            for n in notify_service.summary_for(db, c.id)
        ]

    return RepairViewOut(
        complaint_code=c.complaint_code,
        status=c.status,
        category=c.category,
        severity=c.severity,
        description=c.description,
        locality=c.locality,
        address=c.address if may_see_evidence else None,
        department_name=_department_name(db, c),
        officer_name=_officer_name(db, c) if may_see_evidence else None,
        created_at=c.created_at,
        due_at=c.due_at,
        resolved_at=c.resolved_at,
        escalation_level=c.escalation_level,
        reopened_count=c.reopened_count,
        has_original_photo=bool(c.image_url),
        is_demo=bool(c.is_demo),
        verification_state=access_service.verification_state(db, c),
        can_view_evidence=may_see_evidence,
        can_upload_evidence=access_service.can_upload_evidence(account, c),
        can_set_resolved=access_service.can_set_resolved(account, c),
        can_give_feedback=access_service.can_give_feedback(account, c),
        can_handle_review=access_service.can_handle_review(account),
        is_owner=access_service.is_owner(account, c),
        evidence=evidence_rows,
        feedback=feedback_rows,
        review_requests=review_rows,
        notifications=notification_rows,
    )


def _status_row(db: Session, complaint: Complaint, status: str, remarks: str,
                actor: Account) -> None:
    db.add(
        StatusUpdate(
            complaint_id=complaint.id,
            status=status,
            remarks=remarks[:1000],
            updated_by=f"{actor.display_name} ({actor.role})",
        )
    )


# --------------------------------------------------------------------------
# Read
# --------------------------------------------------------------------------
@router.get("/repair/{code}", response_model=RepairViewOut)
def read_repair(
    code: str,
    db: Session = Depends(get_db),
    account: Optional[Account] = Depends(get_current_account),
) -> RepairViewOut:
    c = _get_complaint(db, code)
    return _build_view(db, c, account)


@router.get("/repair/{code}/evidence/{evidence_id}/file")
def read_evidence_file(
    code: str,
    evidence_id: int,
    db: Session = Depends(get_db),
    account: Optional[Account] = Depends(get_current_account),
) -> FileResponse:
    """Serve one stored proof, after asking who is asking.

    The complaint code is part of the path so a mismatch between an evidence id
    and a complaint is a 404, not a leak of someone else's photograph.
    """
    c = _get_complaint(db, code)
    e = (
        db.query(RepairEvidence)
        .filter(RepairEvidence.id == evidence_id,
                RepairEvidence.complaint_id == c.id)
        .first()
    )
    if not e:
        raise HTTPException(status_code=404, detail="evidence_not_found")
    if not access_service.can_view_evidence(account, c):
        raise HTTPException(status_code=403, detail="evidence_forbidden")
    try:
        path, mime = evidence_service.read(e.after_file)
    except EvidenceRejected as exc:
        raise HTTPException(status_code=404, detail=exc.code) from exc
    return FileResponse(path, media_type=mime, filename=path.name)


@router.get("/repair/{code}/evidence/{evidence_id}/before-file")
def read_evidence_before_file(
    code: str,
    evidence_id: int,
    db: Session = Depends(get_db),
    account: Optional[Account] = Depends(get_current_account),
) -> FileResponse:
    c = _get_complaint(db, code)
    e = (
        db.query(RepairEvidence)
        .filter(RepairEvidence.id == evidence_id, RepairEvidence.complaint_id == c.id)
        .first()
    )
    if not e:
        raise HTTPException(status_code=404, detail="evidence_not_found")
    if not access_service.can_view_evidence(account, c):
        raise HTTPException(status_code=403, detail="evidence_forbidden")
    if not e.before_file:
        raise HTTPException(status_code=404, detail="before_photo_missing")
    try:
        path, mime = evidence_service.read(e.before_file)
    except EvidenceRejected as exc:
        raise HTTPException(status_code=404, detail=exc.code) from exc
    return FileResponse(path, media_type=mime, filename=path.name)


def _original_photo_bytes(
    db: Session,
    evidence: RepairEvidence,
    complaint_code: str,
    visited: set[int] | None = None,
) -> bytes | None:
    seen = visited or set()
    if evidence.id in seen:
        return None
    seen.add(evidence.id)

    if evidence.before_file:
        try:
            path, _ = evidence_service.read(evidence.before_file)
        except EvidenceRejected:
            return None
        return path.read_bytes()

    image_url = (evidence.original_image_url or "").strip()
    public_name = evidence_service.public_url_to_name(image_url)
    if public_name:
        try:
            return (settings.UPLOAD_DIR / public_name).read_bytes()
        except OSError:
            return None

    match = re.fullmatch(
        rf"/api/repair/{re.escape(complaint_code)}/evidence/(\d+)/before-file",
        image_url,
    )
    if not match:
        return None
    previous = (
        db.query(RepairEvidence)
        .filter(
            RepairEvidence.id == int(match.group(1)),
            RepairEvidence.complaint_id == evidence.complaint_id,
        )
        .first()
    )
    if previous is None:
        return None
    return _original_photo_bytes(db, previous, complaint_code, seen)


@router.post(
    "/repair/{code}/evidence/{evidence_id}/ocr",
    response_model=RepairEvidenceOCROut,
)
def read_evidence_ocr(
    code: str,
    evidence_id: int,
    request: Request,
    db: Session = Depends(get_db),
    account: Optional[Account] = Depends(get_current_account),
) -> RepairEvidenceOCROut:
    """Extract text only after an authorized reviewer explicitly requests it."""
    c = _get_complaint(db, code)
    if not access_service.can_view_evidence(account, c):
        raise HTTPException(status_code=403, detail="evidence_forbidden")
    rate_limit.enforce(request, "repair_evidence_ocr", 10)

    evidence = (
        db.query(RepairEvidence)
        .filter(
            RepairEvidence.id == evidence_id,
            RepairEvidence.complaint_id == c.id,
        )
        .first()
    )
    if evidence is None:
        raise HTTPException(status_code=404, detail="evidence_not_found")
    try:
        after_path, _ = evidence_service.read(evidence.after_file)
    except EvidenceRejected as exc:
        raise HTTPException(status_code=404, detail=exc.code) from exc

    before_bytes = _original_photo_bytes(db, evidence, c.complaint_code)
    after_bytes = after_path.read_bytes()
    before_result = (
        ocr_service.extract_text(before_bytes)
        if before_bytes is not None
        else {"status": "no_photo", "code": "before_photo_unavailable", "text": None}
    )
    return RepairEvidenceOCROut(
        languages=ocr_service.LANGUAGE_ARGUMENT,
        before=before_result,
        after=ocr_service.extract_text(after_bytes),
    )


# --------------------------------------------------------------------------
# Assignment
# --------------------------------------------------------------------------
@router.post("/repair/{code}/assign", response_model=RepairViewOut)
def assign_complaint(
    code: str,
    payload: ComplaintAssignIn,
    request: Request,
    staff: Account = Depends(require_staff),
    db: Session = Depends(get_db),
) -> RepairViewOut:
    c = _get_complaint(db, code)
    if not access_service.can_write(staff, c):
        raise HTTPException(status_code=403, detail="not_your_complaint")

    if payload.department_id is not None:
        dept = db.get(Department, payload.department_id)
        if not dept or not dept.active:
            raise HTTPException(status_code=422, detail="department_not_found")
        c.department_id = dept.id

    if payload.account_id is not None:
        officer = db.get(Account, payload.account_id)
        if not officer or not officer.is_active:
            raise HTTPException(status_code=422, detail="officer_not_assignable")
        if officer.role == ROLE_VOLUNTEER:
            if staff.role != ROLE_ADMIN:
                raise HTTPException(status_code=403, detail="volunteer_assignment_admin_only")
            profile = db.get(VolunteerProfile, officer.id)
            if not profile or not profile.identity_verified:
                raise HTTPException(status_code=422, detail="volunteer_not_verified")
        elif officer.role not in STAFF_FOR_ASSIGNMENT:
            raise HTTPException(status_code=422, detail="officer_not_assignable")
        c.assigned_account_id = officer.id
        if c.department_id is None:
            c.department_id = officer.department_id

    c.assigned_at = utcnow()
    if c.status in ("Reported", "Verified"):
        c.status = "Assigned"
        _status_row(db, c, "Assigned",
                    payload.remarks or "Assigned internally on this prototype.", staff)
    c.updated_at = utcnow()

    rule = deadline_service.rule_for(db, c)
    c.due_at = deadline_service.apply_deadline(c, rule)

    db.commit()
    db.refresh(c)

    label = _department_name(db, c) or _officer_name(db, c) or "an internal team"
    audit.record(
        db, action="complaint.assigned", account=staff,
        entity_type="complaint", entity_id=c.complaint_code,
        detail={"department_id": c.department_id,
                "officer_id": c.assigned_account_id,
                "due_at": c.due_at.isoformat() if c.due_at else None},
        ip=client_ip(request),
    )
    owner = _owner_account(db, c)
    notify_service.enqueue(
        db, notify_service.EVENT_ASSIGNED, complaint=c,
        account_id=owner.id if owner else None,
        language=_lang(owner, c, db), extra=label,
    )
    if c.assigned_account_id and c.assigned_account_id != staff.id:
        officer = db.get(Account, c.assigned_account_id)
        notify_service.enqueue(
            db, notify_service.EVENT_ASSIGNED, complaint=c,
            account_id=officer.id,
            language=(officer.preferred_language or "en"),
            extra=label,
        )
    db.commit()
    return _build_view(db, c, staff)


# --------------------------------------------------------------------------
# Evidence
# --------------------------------------------------------------------------
def _parse_completed_at(raw: Optional[str], complaint: Complaint) -> datetime:
    """A repair worker may state when the work finished; the server keeps the record."""
    now = utcnow()
    if not (raw or "").strip():
        return now
    try:
        value = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="evidence_completed_at_invalid") from exc
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    created = complaint.created_at
    if created is not None and created.tzinfo is None:
        created = created.replace(tzinfo=timezone.utc)
    if value > now:
        raise HTTPException(status_code=422, detail="evidence_completed_at_future")
    if created is not None and value < created:
        raise HTTPException(status_code=422, detail="evidence_completed_at_before_report")
    return value


@router.post("/repair/{code}/evidence", response_model=RepairViewOut)
async def record_evidence(
    code: str,
    request: Request,
    staff: Account = Depends(require_repair_worker),
    db: Session = Depends(get_db),
    file: UploadFile = File(...),
    before_file: Optional[UploadFile] = File(None),
    description: str = Form(...),
    completion_note: Optional[str] = Form(None),
    completed_at: Optional[str] = Form(None),
) -> RepairViewOut:
    c = _get_complaint(db, code)
    if not access_service.can_upload_evidence(staff, c):
        raise HTTPException(status_code=403, detail="evidence_upload_forbidden")

    text = (description or "").strip()
    if len(text) < 5:
        raise HTTPException(status_code=422, detail="evidence_description_required")

    before_data = None
    before_mime = None
    before_name = None
    if c.image_url:
        if before_file is not None:
            raise HTTPException(status_code=422, detail="before_photo_already_exists")
    else:
        if before_file is None:
            raise HTTPException(status_code=422, detail="before_photo_required")
        before_data = await before_file.read()
        try:
            before_mime = evidence_service.validate_image(before_file.filename, before_data)
        except EvidenceRejected as exc:
            raise HTTPException(status_code=422, detail=exc.code) from exc

    data = await file.read()
    try:
        mime = evidence_service.validate_image(file.filename, data)
        if before_data is not None and before_mime is not None:
            before_name = evidence_service.store(c.complaint_code, before_data, before_mime)
        name = evidence_service.store(c.complaint_code, data, mime)
    except EvidenceRejected as exc:
        raise HTTPException(status_code=422, detail=exc.code) from exc

    stamp = _parse_completed_at(completed_at, c)
    suggestion, suggestion_note = evidence_service.suggest_review(
        data, c, stamp, original_data=before_data
    )

    # One transaction: the proof, the status, and the timeline entry land together.
    previous = c.status
    active = access_service.latest_active_evidence(db, c.id)
    evidence = RepairEvidence(
        complaint_id=c.id,
        after_file=name,
        after_mime=mime,
        after_bytes=len(data),
        before_file=before_name,
        before_mime=before_mime,
        before_bytes=len(before_data) if before_data is not None else None,
        original_image_url=c.image_url,
        description=text[:5000],
        completion_note=(completion_note or "").strip()[:2000] or None,
        completed_at=stamp,
        recorded_by_account_id=staff.id,
        recorded_by_label=staff.display_name,
        recorded_by_role=staff.role,
        suggestion=suggestion,
        suggestion_note=suggestion_note,
        is_demo=bool(c.is_demo),
    )
    db.add(evidence)
    db.flush()
    if before_name:
        evidence.original_image_url = (
            f"/api/repair/{c.complaint_code}/evidence/{evidence.id}/before-file"
        )
        c.image_url = evidence.original_image_url
    if active is not None:
        active.superseded_by_id = evidence.id

    open_reviews = (
        db.query(ReviewRequest)
        .filter(ReviewRequest.complaint_id == c.id, ReviewRequest.status == "open")
        .all()
    )
    for review in open_reviews:
        review.status = "accepted"
        review.handled_by_account_id = staff.id
        review.handled_at = utcnow()
        review.handle_note = (
            "New repair evidence was submitted after the citizen reported the issue remained."
        )

    c.status = "Resolved"
    c.resolved_at = stamp
    c.updated_at = utcnow()
    _status_row(db, c, "Resolved", text, staff)
    rapid = (
        db.query(RapidResponse)
        .filter(RapidResponse.complaint_id == c.id)
        .first()
    )
    if rapid:
        now = utcnow()
        rapid.status = "Cleared"
        rapid.cleared_at = now
        rapid.outcome_note = (completion_note or text).strip()[:500]
        rapid.updated_at = now
        db.add(RapidResponseEvent(
            response_id=rapid.id,
            status="Cleared",
            note=rapid.outcome_note,
            actor_account_id=staff.id,
            actor_label=staff.display_name,
            actor_role=staff.role,
            created_at=now,
        ))
    db.commit()
    db.refresh(c)

    audit.record(
        db, action="repair.evidence_recorded", account=staff,
        entity_type="complaint", entity_id=c.complaint_code,
        detail={"before": previous, "after": "Resolved",
                "evidence_id": evidence.id, "bytes": len(data),
                "mime": mime, "suggestion": suggestion},
        ip=client_ip(request),
    )
    if rapid:
        audit.record(
            db, action="rapid.cleared_from_repair", account=staff,
            entity_type="rapid_response", entity_id=rapid.response_code,
            detail={"complaint_code": c.complaint_code, "evidence_id": evidence.id},
            ip=client_ip(request),
        )
    owner = _owner_account(db, c)
    notify_service.enqueue(
        db, notify_service.EVENT_EVIDENCE, complaint=c,
        account_id=owner.id if owner else None,
        language=_lang(owner, c, db),
    )
    if owner is None:
        # An anonymous reporter gets the note through the contact on the record.
        notify_service.enqueue(
            db, notify_service.EVENT_EVIDENCE, complaint=c, language="en"
        )
    db.commit()
    return _build_view(db, c, staff)


# --------------------------------------------------------------------------
# Citizen feedback and review
# --------------------------------------------------------------------------
@router.post("/repair/{code}/feedback", response_model=RepairViewOut)
def record_feedback(
    code: str,
    payload: CitizenFeedbackIn,
    request: Request,
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> RepairViewOut:
    c = _get_complaint(db, code)
    if not access_service.is_owner(account, c):
        raise HTTPException(status_code=403, detail="not_your_complaint")
    if c.status != "Resolved":
        raise HTTPException(status_code=409, detail="feedback_needs_resolved")

    evidence = access_service.latest_active_evidence(db, c.id)
    if evidence is not None and (
        db.query(CitizenFeedback.id)
        .filter(
            CitizenFeedback.complaint_id == c.id,
            CitizenFeedback.evidence_id == evidence.id,
            CitizenFeedback.account_id == account.id,
        )
        .first()
    ):
        raise HTTPException(status_code=409, detail="feedback_already_submitted")
    feedback = CitizenFeedback(
        complaint_id=c.id,
        evidence_id=evidence.id if evidence else None,
        account_id=account.id,
        verdict=payload.verdict,
        note=(payload.note or "").strip()[:2000] or None,
        reviewer_label=account.display_name,
    )
    db.add(feedback)
    db.flush()

    if payload.verdict == "remains":
        db.add(
            ReviewRequest(
                complaint_id=c.id,
                evidence_id=evidence.id if evidence else None,
                feedback_id=feedback.id,
                reason=feedback.note,
                raised_by_account_id=account.id,
                status="open",
            )
        )
        c.status = "In Progress"
        c.resolved_at = None
        c.reopened_count = (c.reopened_count or 0) + 1
        c.updated_at = utcnow()
        _status_row(
            db, c, "In Progress",
            "Citizen reported that the issue remains after resolution.",
            account,
        )
    db.commit()
    db.refresh(c)

    audit.record(
        db, action="citizen.feedback_recorded", account=account,
        entity_type="complaint", entity_id=c.complaint_code,
        detail={"verdict": payload.verdict, "evidence_id": feedback.evidence_id},
        ip=client_ip(request),
    )

    recipients = {c.assigned_account_id}
    if payload.verdict == "remains":
        authorities = (
            db.query(Account)
            .filter(
                Account.role.in_(STAFF_ROLES),
                Account.is_active.is_(True),
            )
            .limit(500)
            .all()
        )
        for authority in authorities:
            if authority.role == ROLE_ADMIN or (
                c.department_id is not None
                and authority.department_id == c.department_id
            ):
                recipients.add(authority.id)
    extra = "The work is complete." if payload.verdict == "complete" else (
        f"The citizen says the problem is still there: {feedback.note or ''}".strip()
    )
    for rid in filter(None, recipients):
        acc = db.get(Account, rid)
        notify_service.enqueue(
            db,
            notify_service.EVENT_FEEDBACK if payload.verdict == "remains"
            else notify_service.EVENT_RESOLVED_VERIFIED,
            complaint=c, account_id=rid,
            language=(acc.preferred_language if acc else None) or "en",
            extra=extra,
        )
    db.commit()
    return _build_view(db, c, account)


def _load_open_review(db: Session, review_id: int) -> tuple[ReviewRequest, Complaint]:
    review = db.get(ReviewRequest, review_id)
    if not review:
        raise HTTPException(status_code=404, detail="review_not_found")
    c = db.get(Complaint, review.complaint_id)
    if not c:
        raise HTTPException(status_code=404, detail="complaint_not_found")
    if review.status != "open":
        raise HTTPException(status_code=409, detail="review_already_handled")
    return review, c


@router.post("/repair-review/{review_id}/accept", response_model=RepairViewOut)
def accept_review(
    review_id: int,
    payload: ReviewHandleIn,
    request: Request,
    staff: Account = Depends(require_staff),
    db: Session = Depends(get_db),
) -> RepairViewOut:
    review, c = _load_open_review(db, review_id)
    if c.status != "Resolved":
        raise HTTPException(status_code=409, detail="review_already_reopened")
    if not access_service.can_write(staff, c):
        raise HTTPException(status_code=403, detail="not_your_complaint")

    review.status = "accepted"
    review.handled_by_account_id = staff.id
    review.handled_at = utcnow()
    review.handle_note = payload.note.strip()[:2000]

    # Evidence is never deleted: the disputed photo stays on the record and only
    # a *new* upload supersedes it, so the verification history survives reopening.
    c.status = "In Progress"
    c.resolved_at = None
    c.reopened_count = (c.reopened_count or 0) + 1
    c.updated_at = utcnow()
    _status_row(db, c, "In Progress", f"Reopened after review: {payload.note.strip()}", staff)
    db.commit()
    db.refresh(c)

    audit.record(
        db, action="repair.review_accepted", account=staff,
        entity_type="review_request", entity_id=review.id,
        detail={"complaint": c.complaint_code, "note": payload.note[:300]},
        ip=client_ip(request),
    )
    owner = _owner_account(db, c)
    notify_service.enqueue(
        db, notify_service.EVENT_REOPENED, complaint=c,
        account_id=owner.id if owner else None,
        language=_lang(owner, c, db), extra=payload.note.strip()[:200],
    )
    if c.assigned_account_id:
        notify_service.enqueue(
            db, notify_service.EVENT_REOPENED, complaint=c,
            account_id=c.assigned_account_id, extra=payload.note.strip()[:200],
        )
    db.commit()
    return _build_view(db, c, staff)


@router.post("/repair-review/{review_id}/reject", response_model=RepairViewOut)
def reject_review(
    review_id: int,
    payload: ReviewHandleIn,
    request: Request,
    staff: Account = Depends(require_staff),
    db: Session = Depends(get_db),
) -> RepairViewOut:
    review, c = _load_open_review(db, review_id)
    if c.status != "Resolved":
        raise HTTPException(status_code=409, detail="review_already_reopened")
    if not access_service.can_write(staff, c):
        raise HTTPException(status_code=403, detail="not_your_complaint")

    review.status = "rejected"
    review.handled_by_account_id = staff.id
    review.handled_at = utcnow()
    review.handle_note = payload.note.strip()[:2000]
    db.commit()
    db.refresh(c)

    audit.record(
        db, action="repair.review_rejected", account=staff,
        entity_type="review_request", entity_id=review.id,
        detail={"complaint": c.complaint_code, "note": payload.note[:300]},
        ip=client_ip(request),
    )
    owner = _owner_account(db, c)
    if owner:
        # An unnamed event on purpose: the renderer's generic line says "an
        # update was recorded", which is exactly what happened — the status did
        # not change, so no status-change message is sent.
        notify_service.enqueue(
            db, "repair_review_decided", complaint=c, account_id=owner.id,
            language=owner.preferred_language or "en",
            extra=payload.note.strip()[:200],
        )
        db.commit()
    return _build_view(db, c, staff)
