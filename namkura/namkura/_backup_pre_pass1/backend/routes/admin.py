"""Admin / configuration endpoints.

These let an administrator change routing and official ward/locality data
WITHOUT editing application code (per spec sections 13 and 24). Every endpoint
requires an admin login (X-Admin-Token header — see backend/auth.py).

Departments (routing):
  GET    /api/admin/departments
  POST   /api/admin/departments
  PUT    /api/admin/departments/{id}
  DELETE /api/admin/departments/{id}

Locations (locality / zone / ward reference):
  GET    /api/admin/locations
  POST   /api/admin/locations
  PUT    /api/admin/locations/{id}
  DELETE /api/admin/locations/{id}

Admin complaint list (authorized view incl. citizen contact):
  GET    /api/admin/complaints
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from auth import require_admin
from database import get_db
from models import Complaint, Department, Location, StatusUpdate, User
from schemas import (
    ComplaintAdminOut,
    DepartmentOut,
    DepartmentUpsert,
    LocationOut,
    LocationUpsert,
    StatusUpdateOut,
)

router = APIRouter(
    prefix="/api/admin", tags=["admin"], dependencies=[Depends(require_admin)]
)


# ------------------------------- departments -------------------------------
@router.get("/departments", response_model=list[DepartmentOut])
def list_departments(db: Session = Depends(get_db)) -> list[DepartmentOut]:
    return [DepartmentOut.model_validate(d) for d in db.query(Department).all()]


@router.post("/departments", response_model=DepartmentOut)
def create_department(payload: DepartmentUpsert, db: Session = Depends(get_db)) -> DepartmentOut:
    dept = Department(**payload.model_dump())
    db.add(dept)
    db.commit()
    db.refresh(dept)
    return DepartmentOut.model_validate(dept)


@router.put("/departments/{dept_id}", response_model=DepartmentOut)
def update_department(dept_id: int, payload: DepartmentUpsert, db: Session = Depends(get_db)) -> DepartmentOut:
    dept = db.get(Department, dept_id)
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")
    for k, v in payload.model_dump().items():
        setattr(dept, k, v)
    db.commit()
    db.refresh(dept)
    return DepartmentOut.model_validate(dept)


@router.delete("/departments/{dept_id}")
def delete_department(dept_id: int, db: Session = Depends(get_db)) -> dict:
    dept = db.get(Department, dept_id)
    if not dept:
        raise HTTPException(status_code=404, detail="Department not found")
    db.delete(dept)
    db.commit()
    return {"deleted": dept_id}


# -------------------------------- locations --------------------------------
@router.get("/locations", response_model=list[LocationOut])
def list_locations(db: Session = Depends(get_db)) -> list[LocationOut]:
    return [LocationOut.model_validate(l) for l in db.query(Location).order_by(Location.locality).all()]


@router.post("/locations", response_model=LocationOut)
def create_location(payload: LocationUpsert, db: Session = Depends(get_db)) -> LocationOut:
    loc = Location(**payload.model_dump())
    db.add(loc)
    db.commit()
    db.refresh(loc)
    return LocationOut.model_validate(loc)


@router.put("/locations/{loc_id}", response_model=LocationOut)
def update_location(loc_id: int, payload: LocationUpsert, db: Session = Depends(get_db)) -> LocationOut:
    loc = db.get(Location, loc_id)
    if not loc:
        raise HTTPException(status_code=404, detail="Location not found")
    for k, v in payload.model_dump().items():
        setattr(loc, k, v)
    db.commit()
    db.refresh(loc)
    return LocationOut.model_validate(loc)


@router.delete("/locations/{loc_id}")
def delete_location(loc_id: int, db: Session = Depends(get_db)) -> dict:
    loc = db.get(Location, loc_id)
    if not loc:
        raise HTTPException(status_code=404, detail="Location not found")
    db.delete(loc)
    db.commit()
    return {"deleted": loc_id}


# ------------------------------ admin complaints ------------------------------
@router.get("/complaints", response_model=list[ComplaintAdminOut])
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
    out: list[ComplaintAdminOut] = []
    for c in rows:
        o = ComplaintAdminOut.model_validate(c)
        o.status_history = [StatusUpdateOut.model_validate(s) for s in c.status_updates]
        if c.user:
            o.citizen_name = c.user.name
            o.citizen_mobile = c.user.mobile
            o.citizen_email = c.user.email
        out.append(o)
    return out
