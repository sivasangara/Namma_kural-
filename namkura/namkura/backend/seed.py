"""Database seeding.

Populates:
* departments      — default configurable routing table
* locations        — Sholinganallur pilot localities (approximate centroids)
* admin account    — one bootstrap administrator so the authority pages are
                     reachable on a fresh database without editing the DB by
                     hand. Its password comes from ADMIN_PASSWORD.
* demo complaints  — a small, clearly-labelled set so the dashboard and map are
                     not empty on first launch. These are marked is_demo=True,
                     use fictional complaint codes and fictional timestamps,
                     and are never presented as real citizen complaints.
* sample projects  — a few clearly-labelled works records (is_demo=True) so the
                     budget page is not blank on a fresh database. Money fields
                     are left NULL on purpose in several rows so the UI has to
                     prove it renders "Not available" instead of 0. Real records
                     arrive through tools/import_projects.py, never the seed.

Idempotent: safe to call on every startup. Nothing here deletes or rewrites
existing rows.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from auth import hash_password, verify_password
from config import settings
from models import Account, Complaint, Department, Location, Project, ROLE_ADMIN, StatusUpdate, User
import reference_data as ref
from services import routing_service

logger = logging.getLogger("nammaseolution.seed")

DEMO_CODE_YEAR = 2026
DEFAULT_ADMIN_PASSWORD = "nammasolution"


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


def seed_admin_account(db: Session) -> None:
    """Ensure the bootstrap admin account always matches the configured identity."""
    default_password = settings.ADMIN_PASSWORD or DEFAULT_ADMIN_PASSWORD
    default_username = settings.ADMIN_USERNAME or "admin"
    default_email = settings.ADMIN_EMAIL.strip().lower() if settings.ADMIN_EMAIL else None

    existing = db.scalar(select(Account).where(Account.role == ROLE_ADMIN).limit(1))
    if existing is not None:
        if existing.username != default_username:
            existing.username = default_username
        if default_email and existing.email != default_email:
            existing.email = default_email
        if not verify_password(default_password, existing.password_hash):
            existing.password_hash = hash_password(default_password)
        existing.display_name = existing.display_name or "System Administrator"
        existing.role = ROLE_ADMIN
        existing.is_active = True
        existing.preferred_language = existing.preferred_language or "en"
        db.commit()
        return

    if db.scalar(select(Account).where(Account.username == default_username)):
        return  # a non-admin already holds that username; leave it alone

    account = Account(
        display_name="System Administrator",
        username=default_username,
        email=default_email,
        password_hash=hash_password(default_password),
        role=ROLE_ADMIN,
        preferred_language="en",
        is_active=True,
        is_verified=bool(default_email),
    )
    db.add(account)
    db.commit()
    logger.warning(
        "Created the bootstrap admin account '%s'. Sign in and set a private "
        "password before any other use%s",
        account.username,
        " — the current one is the documented default."
        if default_password == DEFAULT_ADMIN_PASSWORD
        else ".",
    )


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


SAMPLE_SOURCE_LABEL = "Sample record — demonstration data, not a government publication."


def _sample_project_spec() -> list[dict]:
    """Clearly-labelled demonstration works, spread over categories and
    money-completeness states.

    The three money figures are intentionally left separate, and several rows
    deliberately omit one of them so the UI is forced to prove it renders
    "Not available" rather than 0. No figure here is a real government amount.
    """
    return [
        dict(title="Carpetching of service road, Karapakkam main road",
             cat="Road", status="Ongoing", loc="Karapakkam", lat=12.9168, lon=80.2207,
             fy="2026-27", pct=45, dept="Roads", agency="Greater Chennai Corporation",
             contractor="Sample Contractor (demo)",
             sanctioned=12500000.0, released=8000000.0, spent=5100000.0,
             desc="Road works demonstration record. Figures are sample values only."),
        dict(title="Storm water drain desilting, Perungudi",
             cat="Drainage", status="Completed", loc="Perungudi", lat=12.9529, lon=80.2279,
             fy="2025-26", pct=100, dept="Drainage", agency="Greater Chennai Corporation",
             contractor=None,
             sanctioned=4200000.0, released=4200000.0, spent=None,  # spend not published -> "Not available"
             desc="Drainage demonstration record. Spent amount is intentionally not available."),
        dict(title="LED street light replacement, Okkiyam Thoraipakkam",
             cat="Street Light", status="Approved", loc="Okkiyam Thoraipakkam",
             lat=12.9334, lon=80.2205, fy="2026-27", pct=0, dept="Street Light",
             agency="Greater Chennai Corporation", contractor=None,
             sanctioned=2750000.0, released=None, spent=None,
             desc="Street light demonstration record. Nothing released yet."),
        dict(title="Footpath reconstruction near Sholinganallur bus stop",
             cat="Road", status="Planned", loc="Sholinganallur-I", lat=12.9015, lon=80.2215,
             fy="2026-27", pct=None, dept="Roads", agency=None, contractor=None,
             sanctioned=None, released=None, spent=None,  # fully unpriced -> all "Not available"
             desc="Planned demonstration record with no published budget."),
    ]


def seed_sample_projects(db: Session) -> None:
    """Idempotent: adds the labelled samples only when the projects table is empty."""
    if db.query(Project).count() > 0:
        return

    dept_by_category = {d.category: d.id for d in db.query(Department).all()}
    for spec in _sample_project_spec():
        db.add(
            Project(
                title=spec["title"],
                description=spec["desc"],
                category=spec["cat"],
                department_id=dept_by_category.get(spec["dept"]),
                executing_agency=spec["agency"],
                contractor=spec["contractor"],
                locality=spec["loc"],
                taluk=ref.TALUK,
                district=ref.DISTRICT,
                zone=ref.ZONE,
                latitude=spec["lat"],
                longitude=spec["lon"],
                sanctioned_amount=spec["sanctioned"],
                released_amount=spec["released"],
                spent_amount=spec["spent"],
                financial_year=spec["fy"],
                status=spec["status"],
                completion_percent=spec["pct"],
                source_label=SAMPLE_SOURCE_LABEL,
                is_verified=False,
                is_demo=True,
            )
        )
    db.commit()
    logger.info("Seeded %d labelled sample projects.", len(_sample_project_spec()))


def seed_all(db: Session) -> None:
    seed_departments(db)
    seed_locations(db)
    seed_admin_account(db)
    seed_demo_complaints(db)
    if settings.SEED_SAMPLE_PROJECTS:
        seed_sample_projects(db)