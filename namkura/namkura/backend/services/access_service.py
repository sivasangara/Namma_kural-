"""Who may do what to a complaint — decided in one place, on the server.

Every route in this project asks these functions instead of trusting a hidden
button. The rules implement the project's safety constraints:

  * a citizen sees evidence only for complaints that their own account raised;
  * a department user acts only on complaints assigned to them or to their
    department, while an account is unassigned any staff member may still work
    it (that is how the prototype behaved before, and intake has to stay open);
  * repair evidence and resolution belong to assigned staff or the volunteer
    explicitly assigned to that complaint;
  * an anonymous request has no account at all, so it gets the public view.
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from models import (
    Account,
    CitizenFeedback,
    Complaint,
    RepairEvidence,
    ReviewRequest,
    ROLE_ADMIN,
    ROLE_VOLUNTEER,
    STAFF_ROLES,
)

# Shown to the citizen-facing UI; each is a statement about the record, not a
# promise about a government department.
NOT_RESOLVED = "not_resolved"
AWAITING_EVIDENCE = "awaiting_evidence"
AWAITING_FEEDBACK = "awaiting_feedback"
CITIZEN_CONFIRMED = "citizen_confirmed"
DISPUTED = "disputed"


def is_staff(account: Account | None) -> bool:
    return bool(account) and account.role in STAFF_ROLES


def is_admin(account: Account | None) -> bool:
    return bool(account) and account.role == ROLE_ADMIN


def is_owner(account: Account | None, complaint: Complaint) -> bool:
    """True when the report belongs to this account or its linked citizen profile."""
    if account is None:
        return False
    return complaint.account_id == account.id or (
        account.user_id is not None and complaint.user_id == account.user_id
    )


def assigned_to(account: Account, complaint: Complaint) -> bool:
    if account.role == ROLE_VOLUNTEER:
        return complaint.assigned_account_id == account.id
    return account.role in STAFF_ROLES and (
        complaint.assigned_account_id == account.id
        or (
            complaint.department_id is not None
            and account.department_id is not None
            and complaint.department_id == account.department_id
        )
    )


def can_view_detail(account: Account | None, complaint: Complaint) -> bool:
    """Full status detail (including the before photo), not private contact data."""
    if is_staff(account) or (
        account is not None
        and account.role == ROLE_VOLUNTEER
        and assigned_to(account, complaint)
    ):
        return True
    return is_owner(account, complaint)


def can_view_evidence(account: Account | None, complaint: Complaint) -> bool:
    return can_view_detail(account, complaint)


def can_write(account: Account | None, complaint: Complaint) -> bool:
    """May this account change this complaint's status or assignment?"""
    if account is not None and account.role == ROLE_VOLUNTEER:
        return assigned_to(account, complaint)
    if not is_staff(account):
        return False
    if is_admin(account):
        return True
    # Unassigned work stays open to any staff member (today's behaviour).
    if complaint.department_id is None and complaint.assigned_account_id is None:
        return True
    return assigned_to(account, complaint)


def can_upload_evidence(account: Account | None, complaint: Complaint) -> bool:
    """Only authorised staff or the volunteer assigned to the case may record proof."""
    return can_write(account, complaint)


def can_set_resolved(account: Account | None, complaint: Complaint) -> bool:
    return can_write(account, complaint)


def can_give_feedback(account: Account | None, complaint: Complaint) -> bool:
    return is_owner(account, complaint) and complaint.status == "Resolved"


def can_handle_review(account: Account | None) -> bool:
    return is_staff(account)


def latest_active_evidence(db: Session, complaint_id: int) -> RepairEvidence | None:
    """The proof currently under review — superseded rows stay for history."""
    return (
        db.query(RepairEvidence)
        .filter(
            RepairEvidence.complaint_id == complaint_id,
            RepairEvidence.superseded_by_id.is_(None),
        )
        .order_by(RepairEvidence.created_at.desc())
        .first()
    )


def open_review(db: Session, complaint_id: int) -> ReviewRequest | None:
    return (
        db.query(ReviewRequest)
        .filter(ReviewRequest.complaint_id == complaint_id,
                ReviewRequest.status == "open")
        .order_by(ReviewRequest.created_at.desc())
        .first()
    )


def last_feedback(db: Session, complaint_id: int, evidence_id: int | None) -> CitizenFeedback | None:
    q = db.query(CitizenFeedback).filter(CitizenFeedback.complaint_id == complaint_id)
    if evidence_id is not None:
        q = q.filter(CitizenFeedback.evidence_id == evidence_id)
    return q.order_by(CitizenFeedback.created_at.desc()).first()


def verification_state(db: Session, complaint: Complaint) -> str:
    """One word for where the repair stands, derived only from stored rows."""
    if complaint.status != "Resolved":
        return NOT_RESOLVED
    evidence = latest_active_evidence(db, complaint.id)
    if evidence is None:
        return AWAITING_EVIDENCE
    review = open_review(db, complaint.id)
    if review is not None:
        return DISPUTED
    feedback = last_feedback(db, complaint.id, evidence.id)
    if feedback is None:
        return AWAITING_FEEDBACK
    return CITIZEN_CONFIRMED if feedback.verdict == "complete" else DISPUTED
