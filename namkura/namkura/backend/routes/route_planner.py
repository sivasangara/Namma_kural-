"""Public-safe route hazard data and short-lived community hazard pointers."""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import or_
from sqlalchemy.orm import Session

from database import get_db
from models import Complaint, RapidResponse, RouteHazardReport, utcnow
from schemas import PILOT_BOUNDS, RouteHazardCreate
from services import rate_limit

router = APIRouter(prefix="/api/route-planner", tags=["route planner"])

ROAD_ISSUES = (
    "Pothole",
    "Road Crack",
    "Damaged Road",
    "Waterlogging",
    "Fallen Tree",
)
RAPID_HAZARDS = ("barricade", "crowd")
REPORT_TTL = timedelta(hours=12)


def _within_pilot(lat: float, lon: float) -> bool:
    return (
        PILOT_BOUNDS["min_lat"] <= lat <= PILOT_BOUNDS["max_lat"]
        and PILOT_BOUNDS["min_lng"] <= lon <= PILOT_BOUNDS["max_lng"]
    )


def _hazard(
    *,
    source: str,
    kind: str,
    latitude: float,
    longitude: float,
    created_at,
    severity: str = "Medium",
    status: str = "Reported",
    locality: str | None = None,
    verified: bool = False,
) -> dict:
    return {
        "source": source,
        "kind": kind,
        "latitude": latitude,
        "longitude": longitude,
        "created_at": created_at,
        "severity": severity,
        "status": status,
        "locality": locality,
        "verified": verified,
    }


@router.get("/hazards")
def list_route_hazards(db: Session = Depends(get_db)) -> list[dict]:
    """Return only active road complaints and recent, non-personal hazard data."""
    complaints = (
        db.query(Complaint)
        .filter(
            Complaint.is_demo.is_(False),
            Complaint.status.notin_(("Resolved", "Rejected")),
            Complaint.latitude.between(PILOT_BOUNDS["min_lat"], PILOT_BOUNDS["max_lat"]),
            Complaint.longitude.between(PILOT_BOUNDS["min_lng"], PILOT_BOUNDS["max_lng"]),
            or_(
                Complaint.category == "Road",
                Complaint.ai_detected_issue.in_(ROAD_ISSUES),
            ),
        )
        .order_by(Complaint.created_at.desc())
        .limit(500)
        .all()
    )
    now = utcnow()
    # These anonymous coordinates are short-lived; purge expired rows whenever
    # the public hazard layer is refreshed.
    db.query(RouteHazardReport).filter(RouteHazardReport.expires_at <= now).delete(
        synchronize_session=False
    )
    db.commit()
    community_reports = (
        db.query(RouteHazardReport)
        .filter(
            RouteHazardReport.expires_at > now,
            RouteHazardReport.latitude.between(PILOT_BOUNDS["min_lat"], PILOT_BOUNDS["max_lat"]),
            RouteHazardReport.longitude.between(PILOT_BOUNDS["min_lng"], PILOT_BOUNDS["max_lng"]),
        )
        .order_by(RouteHazardReport.created_at.desc())
        .limit(500)
        .all()
    )
    rapid_reports = (
        db.query(RapidResponse)
        .filter(
            RapidResponse.kind.in_(RAPID_HAZARDS),
            RapidResponse.status.in_(("Reported", "Escalated", "Acknowledged", "On Scene")),
            RapidResponse.is_demo.is_(False),
            RapidResponse.created_at >= now - REPORT_TTL,
        )
        .order_by(RapidResponse.created_at.desc())
        .limit(200)
        .all()
    )

    items = [
        _hazard(
            source="complaint",
            kind=c.ai_detected_issue or "Road damage",
            latitude=c.latitude,
            longitude=c.longitude,
            created_at=c.created_at,
            severity=c.severity,
            status=c.status,
            locality=c.locality,
            verified=c.status in ("Verified", "Assigned", "In Progress"),
        )
        for c in complaints
    ]
    items.extend(
        _hazard(
            source="community",
            kind=r.hazard_type,
            latitude=r.latitude,
            longitude=r.longitude,
            created_at=r.created_at,
        )
        for r in community_reports
    )
    items.extend(
        _hazard(
            source="rapid_report",
            kind="Roadblock" if r.kind == "barricade" else "Traffic / crowd",
            latitude=r.latitude,
            longitude=r.longitude,
            created_at=r.created_at,
            status=r.status,
            locality=r.locality,
            verified=r.status in ("Acknowledged", "On Scene"),
        )
        for r in rapid_reports
        if _within_pilot(r.latitude, r.longitude)
    )
    return sorted(items, key=lambda item: item["created_at"], reverse=True)


@router.post("/hazards", status_code=201)
def create_route_hazard(
    payload: RouteHazardCreate,
    request: Request,
    db: Session = Depends(get_db),
) -> dict:
    rate_limit.enforce(
        request,
        "route_hazard_create",
        5,
        window_seconds=300,
    )
    now = utcnow()
    db.query(RouteHazardReport).filter(RouteHazardReport.expires_at <= now).delete(
        synchronize_session=False
    )
    report = RouteHazardReport(
        hazard_type=payload.hazard_type,
        latitude=payload.latitude,
        longitude=payload.longitude,
        created_at=now,
        expires_at=now + REPORT_TTL,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return {
        "source": "community",
        "kind": report.hazard_type,
        "latitude": report.latitude,
        "longitude": report.longitude,
        "created_at": report.created_at,
        "expires_at": report.expires_at,
        "verified": False,
    }
