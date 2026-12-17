"""Seed verified, source-linked Chennai openings from public employer listings."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from database import SessionLocal
from models import Account, LocalJobOpening, ROLE_ADMIN

JOBS = [
    {
        "title": "Field Sales Specialist",
        "organisation": "California Software Company Limited (Calsoft)",
        "description": (
            "B2B field sales role for Flowzo CRM and ERP. Generate qualified leads, "
            "meet business decision-makers, schedule product demonstrations, maintain "
            "CRM follow-ups and achieve assigned sales targets across Chennai."
        ),
        "employment_type": "Full-time",
        "work_mode": "On-site",
        "locality": "Chennai",
        "areas": ["Chennai", "Sholinganallur", "Perungudi", "Velachery"],
        "application_url": (
            "https://in.linkedin.com/jobs/view/"
            "field-sales-specialist-at-california-software-4498396494"
        ),
        "application_contact": None,
    },
    {
        "title": "Continental-Demi Chef de Partie",
        "organisation": "Four Points by Sheraton",
        "description": (
            "Prepare and cook continental dishes to hotel quality and presentation "
            "standards, maintain food logs and preparation checklists, and support "
            "the kitchen team at the ECR-OMR Junction hotel in Mahabalipuram."
        ),
        "employment_type": "Full-time",
        "work_mode": "On-site",
        "locality": "Mahabalipuram",
        "areas": ["Mahabalipuram", "Sholinganallur", "Uthandi", "Chennai"],
        "application_url": (
            "https://in.linkedin.com/jobs/view/"
            "continental-demi-chef-de-partie-at-four-points-by-sheraton-4501994886"
        ),
        "application_contact": None,
    },
    {
        "title": "Senior Content Writer",
        "organisation": "Weaver India",
        "description": (
            "Develop and edit written and digital content for websites, social media "
            "and marketing collateral. The role requires research, SEO and keyword "
            "knowledge, AP Style, proofreading, and collaboration with firm leadership."
        ),
        "employment_type": "Full-time",
        "work_mode": "On-site",
        "locality": "Velachery",
        "areas": ["Velachery", "Madipakkam-I", "Madipakkam-II", "Pallikaranai", "Chennai"],
        "application_url": (
            "https://in.linkedin.com/jobs/view/"
            "senior-content-writer-at-weaver-india-4412737150"
        ),
        "application_contact": None,
    },
    {
        "title": "Chef De Partie - Halwai",
        "organisation": "Park Hyatt Chennai",
        "description": (
            "Supervise an assigned kitchen station, prepare consistent high-quality "
            "halwai products, maintain hygiene and safety standards, and support "
            "efficient outlet operations at Park Hyatt Chennai."
        ),
        "employment_type": "Full-time",
        "work_mode": "On-site",
        "locality": "Chennai",
        "areas": ["Chennai", "Guindy", "Adyar", "Velachery"],
        "application_url": (
            "https://in.linkedin.com/jobs/view/"
            "chef-de-partie-halwai-at-park-hyatt-4492049651"
        ),
        "application_contact": None,
    },
    {
        "title": "Tendering Engineer",
        "organisation": "URC Construction (P) Ltd",
        "description": (
            "Civil tendering and estimation role for building construction and EPC "
            "projects. Prepare BOQs, quantity take-offs, rate analysis, costing, "
            "vendor comparisons and tender documentation at the Chennai regional office."
        ),
        "employment_type": "Full-time",
        "work_mode": "On-site",
        "locality": "Chennai",
        "areas": ["Chennai", "Sholinganallur", "Perungudi", "Pallikaranai"],
        "application_url": (
            "https://in.linkedin.com/jobs/view/"
            "tendering-engineer-at-urc-construction-p-ltd-4501231427"
        ),
        "application_contact": "sankar.meikandan@urcc.in",
    },
]


def main() -> None:
    db = SessionLocal()
    try:
        admin = db.query(Account).filter(Account.role == ROLE_ADMIN).order_by(Account.id).first()
        if admin is None:
            raise RuntimeError("An administrator account is required before seeding jobs.")
        now = datetime.now(timezone.utc)
        created = 0
        for item in JOBS:
            if db.query(LocalJobOpening).filter_by(application_url=item["application_url"]).first():
                continue
            data = dict(item)
            areas = data.pop("areas")
            job = LocalJobOpening(
                **data,
                areas=json.dumps(areas, ensure_ascii=False),
                status="open",
                is_verified=True,
                verified_by_account_id=admin.id,
                verified_at=now,
                created_by_account_id=admin.id,
            )
            db.add(job)
            created += 1
        db.commit()
        print(f"Seeded {created} real Chennai job listing(s); existing listings were preserved.")
    finally:
        db.close()


if __name__ == "__main__":
    main()
