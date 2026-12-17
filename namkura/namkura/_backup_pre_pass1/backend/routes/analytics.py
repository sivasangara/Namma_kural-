"""Analytics endpoint — all figures are COMPUTED from stored complaints.

GET /api/analytics

Returns totals, breakdowns by category/severity/status/locality, a time series,
average resolution time, problem hotspots (spatial clustering), and recurring
problem detection per locality. Because everything is derived from real DB rows,
`is_computed` is true. When the database only holds seeded demo records, the
`note` field flags that the figures reflect prototype/demo data.

Requires an admin login (X-Admin-Token header — see backend/auth.py).
"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from auth import require_admin
from database import get_db
from models import Complaint, StatusUpdate
from services.location_service import haversine_km

router = APIRouter(prefix="/api", tags=["analytics"], dependencies=[Depends(require_admin)])

HOTSPOT_RADIUS_KM = 0.75  # cluster complaints within ~750 m


def _parse(dt) -> Optional[datetime]:
    if isinstance(dt, datetime):
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    return None


@router.get("/analytics")
def analytics(db: Session = Depends(get_db), days: int = 90) -> dict:
    complaints = db.query(Complaint).all()
    total = len(complaints)

    by_category = Counter(c.category for c in complaints)
    by_severity = Counter(c.severity for c in complaints)
    by_status = Counter(c.status for c in complaints)
    by_locality = Counter((c.locality or "Unspecified") for c in complaints)

    # Today's complaints (UTC date match).
    today = datetime.now(timezone.utc).date()
    todays = sum(1 for c in complaints if _parse(c.created_at) and _parse(c.created_at).date() == today)
    high_priority = by_severity.get("High", 0)

    # Over time: complaints per day for the last `days` days.
    over_time_map = defaultdict(int)
    for c in complaints:
        dt = _parse(c.created_at)
        if dt:
            over_time_map[dt.date().isoformat()] += 1
    over_time = sorted(
        [{"date": k, "count": v} for k, v in over_time_map.items()],
        key=lambda x: x["date"],
    )[-days:]

    # Average resolution time (Reported -> Resolved) in hours.
    res_hours: list[float] = []
    for c in complaints:
        if c.status != "Resolved":
            continue
        created = _parse(c.created_at)
        resolved = None
        for s in c.status_updates:
            if s.status == "Resolved":
                resolved = _parse(s.created_at)
        if created and resolved:
            delta = (resolved - created).total_seconds() / 3600.0
            if delta >= 0:
                res_hours.append(delta)
    avg_resolution = round(sum(res_hours) / len(res_hours), 2) if res_hours else None

    # Hotspots: simple greedy spatial clustering.
    hotspots = _hotspots(complaints)

    # Recurring problems: per (locality, category) counts, flag increasing trend.
    recurring = _recurring(complaints)

    demo_only = total > 0 and all(c.is_demo for c in complaints)
    note = (
        "Computed from stored complaint records. All current records are labelled "
        "Demo Records, so these figures reflect prototype/demo data only."
        if demo_only
        else "Computed from stored complaint records."
    )

    return {
        "totals": {
            "total": total,
            "pending": by_status.get("Reported", 0) + by_status.get("Verified", 0) + by_status.get("Assigned", 0),
            "in_progress": by_status.get("In Progress", 0),
            "resolved": by_status.get("Resolved", 0),
            "rejected": by_status.get("Rejected", 0),
            "high_priority": high_priority,
            "today": todays,
            "demo_records": sum(1 for c in complaints if c.is_demo),
        },
        "by_category": dict(by_category),
        "by_severity": dict(by_severity),
        "by_status": dict(by_status),
        "by_locality": dict(by_locality),
        "over_time": over_time,
        "avg_resolution_hours": avg_resolution,
        "hotspots": hotspots,
        "recurring": recurring,
        "is_computed": True,
        "note": note,
    }


def _hotspots(complaints: list[Complaint]) -> list[dict]:
    """Greedy clustering: pick the densest point, group neighbours, repeat."""
    remaining = [c for c in complaints if c.latitude is not None]
    clusters: list[dict] = []
    used = set()
    # Sort by local density so the busiest areas surface first.
    for seed in sorted(
        remaining,
        key=lambda s: -sum(
            1
            for o in remaining
            if haversine_km(s.latitude, s.longitude, o.latitude, o.longitude) <= HOTSPOT_RADIUS_KM
        ),
    ):
        if seed.id in used:
            continue
        members = [
            o
            for o in remaining
            if o.id not in used
            and haversine_km(seed.latitude, seed.longitude, o.latitude, o.longitude)
            <= HOTSPOT_RADIUS_KM
        ]
        if len(members) < 2:
            used.add(seed.id)
            continue
        for m in members:
            used.add(m.id)
        lat = sum(m.latitude for m in members) / len(members)
        lon = sum(m.longitude for m in members) / len(members)
        localities = Counter((m.locality or "Unspecified") for m in members)
        cats = Counter(m.category for m in members)
        clusters.append(
            {
                "latitude": round(lat, 5),
                "longitude": round(lon, 5),
                "count": len(members),
                "locality": localities.most_common(1)[0][0],
                "top_category": cats.most_common(1)[0][0],
                "severity_mix": dict(Counter(m.severity for m in members)),
                "message": "High complaint concentration detected around this area.",
            }
        )
    return clusters


def _recurring(complaints: list[Complaint]) -> list[dict]:
    """Flag (locality, category) groups with >=3 complaints as recurring,
    and derive an increasing/steady/decreasing trend across months."""
    groups: dict[tuple[str, str], list[Complaint]] = defaultdict(list)
    for c in complaints:
        groups[((c.locality or "Unspecified"), c.category)].append(c)

    out: list[dict] = []
    for (locality, category), items in groups.items():
        if len(items) < 3:
            continue
        months: dict[str, int] = defaultdict(int)
        for c in items:
            dt = _parse(c.created_at)
            if dt:
                months[dt.strftime("%Y-%m")] += 1
        ordered = [months[k] for k in sorted(months)]
        trend = "Steady"
        if len(ordered) >= 2:
            if ordered[-1] > ordered[0]:
                trend = "Increasing"
            elif ordered[-1] < ordered[0]:
                trend = "Decreasing"
        out.append(
            {
                "locality": locality,
                "category": category,
                "count": len(items),
                "trend": trend,
                "by_month": {k: months[k] for k in sorted(months)},
                "message": f"Recurring Problem Detected: {category} reports around {locality}.",
            }
        )
    return sorted(out, key=lambda x: -x["count"])
