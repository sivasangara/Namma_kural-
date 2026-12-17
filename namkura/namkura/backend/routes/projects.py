"""Government projects & budget transparency endpoints.

Public (read-only, for the "Where is our public money going?" page):
  GET  /api/projects            list, filterable; amounts kept separate
  GET  /api/projects/{id}        one project

Privileged (backend-enforced; the public page never calls these):
  POST /api/admin/projects            staff (gov / project manager / admin)
  PUT  /api/admin/projects/{id}       staff
  DELETE /api/admin/projects/{id}     admin only

Honesty rules baked in: an omitted amount is stored NULL and the UI shows
"Not available" (never 0); sample rows carry is_demo=True and are labelled;
nothing here computes a "loss" or accuses anyone — a difference between
sanctioned / released / spent is presented as raw figures only.
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from auth import client_ip, require_admin, require_staff
from config import settings
from database import get_db
from models import Account, Project
from schemas import ProjectOut, ProjectUpsert
from services import audit

logger = logging.getLogger("nammaseolution.projects")

# One router, explicit paths: public reads and admin writes live together but
# carry different dependencies.
router = APIRouter(prefix="/api", tags=["projects"])

_MONEY_NOTE = (
    "Amounts are in Indian Rupees (INR). Sanctioned, released and spent are "
    "separate figures; a difference between them is not proof of corruption."
)


def _project_out(p: Project) -> ProjectOut:
    return ProjectOut.model_validate(p)


@router.get("/projects", response_model=dict)
def list_projects(
    db: Session = Depends(get_db),
    category: Optional[str] = None,
    status: Optional[str] = None,
    locality: Optional[str] = None,
    department_id: Optional[int] = None,
    q: Optional[str] = Query(None, max_length=120),
    include_demo: bool = True,
    limit: int = Query(200, le=1000),
) -> dict:
    query = db.query(Project)
    if category:
        query = query.filter(Project.category == category)
    if status:
        query = query.filter(Project.status == status)
    if locality:
        query = query.filter(Project.locality == locality)
    if department_id:
        query = query.filter(Project.department_id == department_id)
    if not include_demo:
        query = query.filter(Project.is_demo.is_(False))
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(Project.title.ilike(like), Project.description.ilike(like),
                Project.locality.ilike(like), Project.reference_code.ilike(like))
        )
    rows = query.order_by(Project.created_at.desc()).limit(limit).all()
    return {
        "projects": [_project_out(p).model_dump() for p in rows],
        "count": len(rows),
        "currency": "INR",
        "note": _MONEY_NOTE,
    }


@router.get("/projects/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, db: Session = Depends(get_db)) -> ProjectOut:
    p = db.get(Project, project_id)
    if not p:
        raise HTTPException(status_code=404, detail="project_not_found")
    return _project_out(p)


@router.post("/admin/projects", response_model=ProjectOut,
             dependencies=[Depends(require_staff)])
def create_project(
    payload: ProjectUpsert,
    request: Request,
    staff: Account = Depends(require_staff),
    db: Session = Depends(get_db),
) -> ProjectOut:
    if not settings.BUDGET_ENABLED:
        raise HTTPException(status_code=403, detail="budget_disabled")
    data = payload.model_dump()
    project = Project(**data, created_by=staff.id)
    db.add(project)
    db.commit()
    db.refresh(project)
    audit.record(
        db, action="project.created", account=staff,
        entity_type="project", entity_id=project.id,
        detail={"title": project.title, "sanctioned": project.sanctioned_amount},
        ip=client_ip(request),
    )
    return _project_out(project)


@router.put("/admin/projects/{project_id}", response_model=ProjectOut,
            dependencies=[Depends(require_staff)])
def update_project(
    project_id: int,
    payload: ProjectUpsert,
    request: Request,
    staff: Account = Depends(require_staff),
    db: Session = Depends(get_db),
) -> ProjectOut:
    if not settings.BUDGET_ENABLED:
        raise HTTPException(status_code=403, detail="budget_disabled")
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="project_not_found")
    before = {
        "sanctioned_amount": project.sanctioned_amount,
        "released_amount": project.released_amount,
        "spent_amount": project.spent_amount,
        "status": project.status,
    }
    for k, v in payload.model_dump().items():
        setattr(project, k, v)
    db.commit()
    db.refresh(project)
    audit.record(
        db, action="project.updated", account=staff,
        entity_type="project", entity_id=project.id,
        detail={"before": before, "after": payload.model_dump()},
        ip=client_ip(request),
    )
    return _project_out(project)


@router.delete("/admin/projects/{project_id}",
               dependencies=[Depends(require_admin)])
def delete_project(
    project_id: int,
    request: Request,
    admin: Account = Depends(require_admin),
    db: Session = Depends(get_db),
) -> dict:
    project = db.get(Project, project_id)
    if not project:
        raise HTTPException(status_code=404, detail="project_not_found")
    snapshot = {"title": project.title, "reference_code": project.reference_code}
    db.delete(project)
    db.commit()
    audit.record(
        db, action="project.deleted", account=admin,
        entity_type="project", entity_id=project_id, detail=snapshot,
        ip=client_ip(request),
    )
    return {"deleted": project_id}
