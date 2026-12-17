"""Administrator / staff endpoints.

Access is enforced per route by role, not by hiding buttons:

  * department and locality routing configuration -> `admin`
  * complaint lists with citizen contact -> staff roles (`gov_staff`,
    `project_manager`, `admin`)
  * account roles and the audit trail -> `admin`

Every mutation writes an audit entry (who, what, when, from where).
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from auth import client_ip, public_view, require_admin, require_staff
from database import get_db
from models import (
    ROLES, Account, AreaPriorityVote, AuditLog, Complaint, Department, Location,
    ReviewRequest, StatusUpdate,
)
from schemas import (
    AccountAdminUpdate,
    ComplaintAdminOut,
    DepartmentOut,
    DepartmentUpsert,
    LocationOut,
    LocationUpsert,
    StatusUpdateOut,
)
from services import audit

router = APIRouter(prefix="/api/admin", tags=["admin"])


# ------------------------------- departments -------------------------------
@router.get("/departments", response_model=list[DepartmentOut],
            dependencies=[Depends(require_staff)])
def list_departments(db: Session = Depends(get_db)) -> list[DepartmentOut]:
    return [DepartmentOut.model_validate(d) for d in db.query(Department).all()]


@router.post("/departments", response_model=DepartmentOut,
             dependencies=[Depends(require_admin)])
def create_department(
    payload: DepartmentUpsert,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> DepartmentOut:
    dept = Department(**payload.model_dump())
    db.add(dept)
    db.commit()
    db.refresh(dept)
    audit.record(
        db, action="department.created", account=admin,
        entity_type="department", entity_id=dept.id,
        detail={"name": dept.name, "category": dept.category}, ip=client_ip(request),
    )
    return DepartmentOut.model_validate(dept)


@router.put("/departments/{dept_id}", response_model=DepartmentOut,
            dependencies=[Depends(require_admin)])
def update_department(
    dept_id: int,
    payload: DepartmentUpsert,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> DepartmentOut:
    dept = db.get(Department, dept_id)
    if not dept:
        raise HTTPException(status_code=404, detail="department_not_found")
    before = {"name": dept.name, "category": dept.category, "active": dept.active}
    for k, v in payload.model_dump().items():
        setattr(dept, k, v)
    db.commit()
    db.refresh(dept)
    audit.record(
        db, action="department.updated", account=admin,
        entity_type="department", entity_id=dept.id,
        detail={"before": before, "after": payload.model_dump()}, ip=client_ip(request),
    )
    return DepartmentOut.model_validate(dept)


@router.delete("/departments/{dept_id}", dependencies=[Depends(require_admin)])
def delete_department(
    dept_id: int,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    dept = db.get(Department, dept_id)
    if not dept:
        raise HTTPException(status_code=404, detail="department_not_found")
    snapshot = {"name": dept.name, "category": dept.category}
    db.delete(dept)
    db.commit()
    audit.record(
        db, action="department.deleted", account=admin,
        entity_type="department", entity_id=dept_id, detail=snapshot,
        ip=client_ip(request),
    )
    return {"deleted": dept_id}


# -------------------------------- locations --------------------------------
@router.get("/locations", response_model=list[LocationOut],
            dependencies=[Depends(require_staff)])
def list_locations(db: Session = Depends(get_db)) -> list[LocationOut]:
    return [
        LocationOut.model_validate(loc)
        for loc in db.query(Location).order_by(Location.locality).all()
    ]


@router.post("/locations", response_model=LocationOut,
             dependencies=[Depends(require_admin)])
def create_location(
    payload: LocationUpsert,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> LocationOut:
    loc = Location(**payload.model_dump())
    db.add(loc)
    db.commit()
    db.refresh(loc)
    audit.record(
        db, action="location.created", account=admin,
        entity_type="location", entity_id=loc.id,
        detail={"locality": loc.locality, "ward": loc.ward}, ip=client_ip(request),
    )
    return LocationOut.model_validate(loc)


@router.put("/locations/{loc_id}", response_model=LocationOut,
            dependencies=[Depends(require_admin)])
def update_location(
    loc_id: int,
    payload: LocationUpsert,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> LocationOut:
    loc = db.get(Location, loc_id)
    if not loc:
        raise HTTPException(status_code=404, detail="location_not_found")
    before = {"locality": loc.locality, "zone": loc.zone, "ward": loc.ward}
    for k, v in payload.model_dump().items():
        setattr(loc, k, v)
    db.commit()
    db.refresh(loc)
    audit.record(
        db, action="location.updated", account=admin,
        entity_type="location", entity_id=loc.id,
        detail={"before": before, "after": payload.model_dump()}, ip=client_ip(request),
    )
    return LocationOut.model_validate(loc)


@router.delete("/locations/{loc_id}", dependencies=[Depends(require_admin)])
def delete_location(
    loc_id: int,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    loc = db.get(Location, loc_id)
    if not loc:
        raise HTTPException(status_code=404, detail="location_not_found")
    snapshot = {"locality": loc.locality, "zone": loc.zone, "ward": loc.ward}
    db.delete(loc)
    db.commit()
    audit.record(
        db, action="location.deleted", account=admin,
        entity_type="location", entity_id=loc_id, detail=snapshot,
        ip=client_ip(request),
    )
    return {"deleted": loc_id}


# ------------------------------ admin complaints ------------------------------
@router.get("/complaints", response_model=list[ComplaintAdminOut],
            dependencies=[Depends(require_staff)])
def admin_complaints(
    db: Session = Depends(get_db),
    status: Optional[str] = None,
    severity: Optional[str] = None,
    category: Optional[str] = None,
    locality: Optional[str] = None,
    include_demo: bool = True,
    limit: int = Query(500, le=2000),
) -> list[ComplaintAdminOut]:
    query = db.query(Complaint)
    if status:
        query = query.filter(Complaint.status == status)
    if severity:
        query = query.filter(Complaint.severity == severity)
    if category:
        query = query.filter(Complaint.category == category)
    if locality:
        query = query.filter(Complaint.locality == locality)
    if not include_demo:
        query = query.filter(Complaint.is_demo.is_(False))
    rows = query.order_by(Complaint.created_at.desc()).limit(limit).all()
    open_reviews: dict[int, ReviewRequest] = {}
    if rows:
        reviews = (
            db.query(ReviewRequest)
            .filter(
                ReviewRequest.complaint_id.in_([complaint.id for complaint in rows]),
                ReviewRequest.status == "open",
            )
            .order_by(ReviewRequest.created_at.desc())
            .all()
        )
        for review in reviews:
            open_reviews.setdefault(review.complaint_id, review)
    out: list[ComplaintAdminOut] = []
    vote_counts = dict(
        db.query(AreaPriorityVote.complaint_id, func.count(AreaPriorityVote.id))
        .filter(AreaPriorityVote.complaint_id.in_([complaint.id for complaint in rows]))
        .group_by(AreaPriorityVote.complaint_id)
        .all()
    ) if rows else {}
    for c in rows:
        o = ComplaintAdminOut.model_validate(c)
        o.status_history = [StatusUpdateOut.model_validate(s) for s in c.status_updates]
        o.assigned_account_id = c.assigned_account_id
        review = open_reviews.get(c.id)
        o.citizen_reported_unsolved = review is not None
        o.unsolved_feedback_note = review.reason if review else None
        o.priority_vote_count = int(vote_counts.get(c.id, 0))
        if c.user:
            o.citizen_name = c.user.name
            o.citizen_mobile = c.user.mobile
            o.citizen_email = c.user.email
        out.append(o)
    return out


# ------------------------------ account roles ------------------------------
@router.get("/accounts", dependencies=[Depends(require_admin)])
def list_accounts(
    role: Optional[str] = None,
    limit: int = Query(200, le=1000),
    db: Session = Depends(get_db),
) -> dict:
    query = select(Account)
    if role:
        query = query.where(Account.role == role)
    rows = db.scalars(query.order_by(Account.created_at.desc()).limit(limit)).all()
    # is_active and created_at are admin-view-only account facts; public_view()
    # keeps them out of /api/auth/me, so the management table adds them here.
    return {
        "accounts": [
            {**public_view(a), "is_active": a.is_active, "created_at": a.created_at}
            for a in rows
        ],
        "roles": list(ROLES),
    }


@router.patch("/accounts/{account_id}", dependencies=[Depends(require_admin)])
def update_account(
    account_id: int,
    payload: AccountAdminUpdate,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    """Promote, demote, or disable an account. Only an admin can reach this."""
    target = db.get(Account, account_id)
    if not target:
        raise HTTPException(status_code=404, detail="account_not_found")

    changes: dict = {}
    if payload.role is not None:
        if payload.role not in ROLES:
            raise HTTPException(status_code=422, detail="unknown_role")
        if target.id == admin.id and payload.role != target.role:
            # Locking yourself out of the admin role is never what was intended.
            raise HTTPException(status_code=400, detail="cannot_change_own_role")
        if target.role == "admin" and payload.role != "admin":
            remaining = db.scalar(
                select(Account).where(
                    Account.role == "admin", Account.is_active.is_(True), Account.id != target.id
                ).limit(1)
            )
            if remaining is None:
                raise HTTPException(status_code=400, detail="cannot_demote_last_admin")
        changes["role"] = {"before": target.role, "after": payload.role}
        target.role = payload.role

    if payload.department_id is not None:
        dept = db.get(Department, payload.department_id)
        if dept is None:
            raise HTTPException(status_code=404, detail="department_not_found")
        changes["department_id"] = {
            "before": target.department_id,
            "after": payload.department_id,
        }
        target.department_id = payload.department_id

    if payload.is_active is not None:
        if not payload.is_active and target.id == admin.id:
            raise HTTPException(status_code=400, detail="cannot_disable_self")
        if not payload.is_active and target.role == "admin":
            remaining = db.scalar(
                select(Account).where(
                    Account.role == "admin", Account.is_active.is_(True), Account.id != target.id
                ).limit(1)
            )
            if remaining is None:
                raise HTTPException(status_code=400, detail="cannot_disable_last_admin")
        changes["is_active"] = {"before": target.is_active, "after": payload.is_active}
        target.is_active = payload.is_active
        if payload.is_active is False:
            target.token_version = (target.token_version or 0) + 1  # end sessions

    if not changes:
        raise HTTPException(status_code=422, detail="nothing_to_update")

    db.commit()
    db.refresh(target)
    audit.record(
        db, action="account.updated", account=admin,
        entity_type="account", entity_id=target.id, detail=changes,
        ip=client_ip(request),
    )
    return {"account": public_view(target)}


# -------------------------------- audit log --------------------------------
@router.get("/audit-logs", dependencies=[Depends(require_admin)])
def list_audit_logs(
    action: Optional[str] = None,
    account_id: Optional[int] = None,
    limit: int = Query(100, le=1000),
    db: Session = Depends(get_db),
) -> dict:
    query = select(AuditLog)
    if action:
        query = query.where(AuditLog.action == action)
    if account_id:
        query = query.where(AuditLog.account_id == account_id)
    rows = db.scalars(query.order_by(AuditLog.created_at.desc()).limit(limit)).all()
    return {
        "events": [
            {
                "id": e.id,
                "account_id": e.account_id,
                "actor_label": e.actor_label,
                "role": e.role,
                "action": e.action,
                "entity_type": e.entity_type,
                "entity_id": e.entity_id,
                "detail": e.detail,
                "created_at": e.created_at,
            }
            for e in rows
        ]
    }
