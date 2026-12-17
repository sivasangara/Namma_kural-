"""Public local-job search and private job-seeker profiles."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from auth import client_ip, require_any_account, require_staff
from database import get_db
from models import Account, JobSeekerProfile, LocalJobOpening
from schemas import (
    JobSeekerProfileIn,
    JobSeekerProfileOut,
    LocalJobOpeningIn,
    LocalJobOpeningOut,
)
from services import audit

router = APIRouter(prefix="/api", tags=["local jobs"])


def _areas(value: str) -> list[str]:
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return []
    return parsed if isinstance(parsed, list) else []


def _job_out(job: LocalJobOpening) -> LocalJobOpeningOut:
    data = {
        **{column.name: getattr(job, column.name) for column in job.__table__.columns},
        "areas": _areas(job.areas),
    }
    return LocalJobOpeningOut.model_validate(data)


def _profile_out(profile: JobSeekerProfile, account: Account) -> JobSeekerProfileOut:
    data = {
        **{column.name: getattr(profile, column.name) for column in profile.__table__.columns},
        "preferred_areas": _areas(profile.preferred_areas),
        "display_name": account.display_name,
        "email": account.email,
        "mobile": account.mobile,
    }
    return JobSeekerProfileOut.model_validate(data)


@router.get("/jobs", response_model=dict)
def list_jobs(
    db: Session = Depends(get_db),
    q: Optional[str] = Query(None, max_length=120),
    locality: Optional[str] = Query(None, max_length=120),
    employment_type: Optional[str] = Query(None, max_length=32),
    work_mode: Optional[str] = Query(None, max_length=32),
    limit: int = Query(100, ge=1, le=500),
) -> dict:
    query = db.query(LocalJobOpening).filter(
        LocalJobOpening.is_verified.is_(True),
        LocalJobOpening.status == "open",
    )
    if q:
        like = f"%{q}%"
        query = query.filter(
            or_(
                LocalJobOpening.title.ilike(like),
                LocalJobOpening.organisation.ilike(like),
                LocalJobOpening.description.ilike(like),
                LocalJobOpening.areas.ilike(like),
            )
        )
    if locality:
        query = query.filter(
            or_(
                LocalJobOpening.locality.ilike(f"%{locality}%"),
                LocalJobOpening.areas.ilike(f"%{locality}%"),
            )
        )
    if employment_type:
        query = query.filter(LocalJobOpening.employment_type == employment_type)
    if work_mode:
        query = query.filter(LocalJobOpening.work_mode == work_mode)
    rows = query.order_by(LocalJobOpening.created_at.desc()).limit(limit).all()
    return {
        "jobs": [_job_out(row).model_dump() for row in rows],
        "count": len(rows),
        "note": "Only openings created and verified by authorised government staff are shown.",
    }


@router.get("/jobs/profile", response_model=Optional[JobSeekerProfileOut])
def own_job_profile(
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> Optional[JobSeekerProfileOut]:
    profile = db.query(JobSeekerProfile).filter_by(account_id=account.id).first()
    return _profile_out(profile, account) if profile else None


@router.put("/jobs/profile", response_model=JobSeekerProfileOut)
def save_job_profile(
    payload: JobSeekerProfileIn,
    request: Request,
    account: Account = Depends(require_any_account),
    db: Session = Depends(get_db),
) -> JobSeekerProfileOut:
    profile = db.query(JobSeekerProfile).filter_by(account_id=account.id).first()
    if profile is None:
        profile = JobSeekerProfile(account_id=account.id)
        db.add(profile)
    profile.preferred_areas = json.dumps(payload.preferred_areas, ensure_ascii=False)
    profile.skills = payload.skills.strip()
    profile.education = (payload.education or "").strip() or None
    profile.experience = (payload.experience or "").strip() or None
    profile.employment_status = payload.employment_status
    profile.is_verified = False
    profile.verified_by_account_id = None
    profile.verified_at = None
    db.commit()
    db.refresh(profile)
    audit.record(
        db, action="job_profile.saved", account=account,
        entity_type="job_seeker_profile", entity_id=profile.id,
        detail={"preferred_areas": payload.preferred_areas}, ip=client_ip(request),
    )
    return _profile_out(profile, account)


@router.post("/admin/jobs", response_model=LocalJobOpeningOut)
def create_job(
    payload: LocalJobOpeningIn,
    request: Request,
    staff: Account = Depends(require_staff),
    db: Session = Depends(get_db),
) -> LocalJobOpeningOut:
    data = payload.model_dump()
    data["areas"] = json.dumps(data["areas"], ensure_ascii=False)
    job = LocalJobOpening(
        **data,
        created_by_account_id=staff.id,
        is_verified=True,
        verified_by_account_id=staff.id,
        verified_at=datetime.now(timezone.utc),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    audit.record(
        db, action="job.created_verified", account=staff,
        entity_type="local_job", entity_id=job.id,
        detail={"title": job.title, "locality": job.locality}, ip=client_ip(request),
    )
    return _job_out(job)


@router.get("/admin/jobs/profiles", response_model=list[JobSeekerProfileOut])
def list_job_profiles(
    staff: Account = Depends(require_staff),
    db: Session = Depends(get_db),
) -> list[JobSeekerProfileOut]:
    rows = db.query(JobSeekerProfile).order_by(JobSeekerProfile.created_at.desc()).all()
    return [
        _profile_out(profile, db.get(Account, profile.account_id))
        for profile in rows
    ]


@router.post("/admin/jobs/profiles/{profile_id}/verify", response_model=JobSeekerProfileOut)
def verify_job_profile(
    profile_id: int,
    request: Request,
    staff: Account = Depends(require_staff),
    db: Session = Depends(get_db),
) -> JobSeekerProfileOut:
    profile = db.get(JobSeekerProfile, profile_id)
    if profile is None:
        raise HTTPException(status_code=404, detail="job_profile_not_found")
    profile.is_verified = True
    profile.verified_by_account_id = staff.id
    profile.verified_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(profile)
    audit.record(
        db, action="job_profile.verified", account=staff,
        entity_type="job_seeker_profile", entity_id=profile.id,
        detail={"account_id": profile.account_id}, ip=client_ip(request),
    )
    return _profile_out(profile, db.get(Account, profile.account_id))
