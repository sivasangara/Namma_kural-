"""Database seeding.

Populates:
* departments      — default configurable routing table
* locations        — Sholinganallur pilot localities (approximate centroids)
* demo complaints  — a small, clearly-labelled set so the dashboard and map are
                     not empty on first launch. These are marked is_demo=True,
                     use fictional complaint codes and fictional timestamps,
                     and are never presented as real citizen complaints.

Idempotent: safe to call on every startup.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from models import Complaint, Department, Location, StatusUpdate, User
import reference_data as ref
from services import routing_service

logger = logging.getLogger("nammaseolution.seed")

DEMO_CODE_YEAR = 2026


def seed_departments(db: Session) -> None:
    if db.query(Department).count() > 0:
        return
    for category, (name, desc) in ref.DEFAULT_DEPARTMENTS.items():
        db.add(Department(name=name, category=category, description=desc, active=True))
    db.commit()
    logger.info("Seeded %d departments.", len(ref.DEFAULT_DEPARTMENTS))


def seed_locations(db: Session) -> None:
    if db.query(Location).count() > 0:
        return
    for locality, lat, lon in ref.LOCALITIES:
        db.add(
            Location(
                locality=locality,
                taluk=ref.TALUK,
                district=ref.DISTRICT,
                zone=ref.ZONE,
                ward=None,  # configurable via admin; not hardcoded
                latitude=lat,
                longitude=lon,
            )
        )
    db.commit()
    logger.info("Seeded %d pilot localities.", len(ref.LOCALITIES))


def _demo_spec() -> list[dict]:
    """Fictional demo complaints spread over the pilot area and recent days."""
    now = datetime.now(timezone.utc)

    def ago(days: int, hours: int = 0) -> datetime:
        return now - timedelta(days=days, hours=hours)

    return [
        dict(issue="Pothole", cat="Road", sev="High", loc="Karapakkam",
             lat=12.9165, lon=80.2205, days=6, status="Resolved",
             desc="Large pothole on the main road near the bus stop."),
        dict(issue="Garbage / Waste", cat="Garbage", sev="Medium", loc="Karapakkam",
             lat=12.9172, lon=80.2214, days=5, status="In Progress",
             desc="Garbage accumulation not cleared for several days."),
        dict(issue="Damaged Street Light", cat="Street Light", sev="Medium", loc="Perungudi",
             lat=12.9531, lon=80.2281, days=4, status="Reported",
             desc="Street light not working, area is dark at night."),
        dict(issue="Blocked Drain", cat="Drainage", sev="High", loc="Karapakkam",
             lat=12.9158, lon=80.2199, days=3, status="Assigned",
             desc="Storm water drain blocked, water logging after rain."),
        dict(issue="Water Leakage", cat="Water", sev="Medium", loc="Okkiyam Thoraipakkam",
             lat=12.9331, lon=80.2201, days=2, status="In Progress",
             desc="Continuous water leakage from a pipeline."),
        dict(issue="Pothole", cat="Road", sev="High", loc="Karapakkam",
             lat=12.9160, lon=80.2210, days=1, status="Reported",
             desc="Another pothole reported on the same stretch."),
        dict(issue="Fallen Tree", cat="Tree", sev="High", loc="Sholinganallur-I",
             lat=12.9012, lon=80.2212, days=1, hours=3, status="Verified",
             desc="Tree branch fallen across the footpath."),
        dict(issue="Overflowing Garbage Bin", cat="Garbage", sev="Medium", loc="Perungudi",
             lat=12.9527, lon=80.2277, days=0, hours=5, status="Reported",
             desc="Public bin overflowing near the market."),
    ]


def seed_demo_complaints(db: Session) -> None:
    if db.query(Complaint).filter(Complaint.is_demo.is_(True)).count() > 0:
        return

    demo_user = db.query(User).filter(User.mobile == "0000000000").first()
    if not demo_user:
        demo_user = User(name="Demo Record", mobile="0000000000", email=None)
        db.add(demo_user)
        db.flush()

    existing = db.query(Complaint).filter(Complaint.complaint_code.like(f"NS-{DEMO_CODE_YEAR}-%")).count()
    seq = max(existing, 0)

    # Status timeline templates for realistic tracking demos.
    workflows = {
        "Reported": ["Reported"],
        "Verified": ["Reported", "Verified"],
        "Assigned": ["Reported", "Verified", "Assigned"],
        "In Progress": ["Reported", "Verified", "Assigned", "In Progress"],
        "Resolved": ["Reported", "Verified", "Assigned", "In Progress", "Resolved"],
    }

    for spec in _demo_spec():
        seq += 1
        code = f"NS-{DEMO_CODE_YEAR}-{seq:04d}"
        created = datetime.now(timezone.utc) - timedelta(days=spec["days"], hours=spec.get("hours", 0))
        suggested = routing_service.suggested_authority(db, spec["cat"])
        c = Complaint(
            complaint_code=code,
            user_id=demo_user.id,
            category=spec["cat"],
            description=spec["desc"],
            ai_detected_issue=spec["issue"],
            ai_confidence=round(0.78 + (seq % 5) * 0.03, 2) * 100,
            ai_mode="prototype",
            severity=spec["sev"],
            severity_reason=f"Prototype severity estimate for {spec['issue']}.",
            latitude=spec["lat"],
            longitude=spec["lon"],
            gps_accuracy=12.0,
            address=f"{spec['loc']}, {ref.TALUK}, {ref.DISTRICT}",
            locality=spec["loc"],
            taluk=ref.TALUK,
            district=ref.DISTRICT,
            zone=ref.ZONE,
            ward=None,
            suggested_authority=suggested,
            status=spec["status"],
            image_url=None,
            is_demo=True,
            created_at=created,
            updated_at=created,
        )
        db.add(c)
        db.flush()

        steps = workflows.get(spec["status"], ["Reported"])
        span_hours = max(spec["days"] * 24, 1)
        for i, st in enumerate(steps):
            ts = created + timedelta(hours=(span_hours * i / max(len(steps) - 1, 1)))
            ts = min(ts, datetime.now(timezone.utc))
            db.add(
                StatusUpdate(
                    complaint_id=c.id,
                    status=st,
                    remarks="Demo Record — sample status history." if st != "Reported" else "Demo Record.",
                    updated_by="Prototype Demo" if st != "Reported" else "Citizen",
                    created_at=ts,
                )
            )
    db.commit()
    logger.info("Seeded %d demo complaints.", seq)


def seed_all(db: Session) -> None:
    seed_departments(db)
    seed_locations(db)
    seed_demo_complaints(db)
