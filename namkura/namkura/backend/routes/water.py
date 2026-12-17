"""Water intelligence endpoints backed by the bundled historical dataset."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

from database import get_db
from models import Complaint
from services import water_data

router = APIRouter(prefix="/api/water", tags=["water intelligence"])

ACTIVE_STATUSES = ("Reported", "Verified", "Assigned", "In Progress")


def _water_reports(db: Session, locality: Optional[str] = None):
    query = db.query(Complaint).filter(
        Complaint.category == "Water",
        Complaint.is_demo.is_(False),
    )
    if locality:
        query = query.filter(Complaint.locality == locality)
    return query


@router.get("/availability")
def availability(db: Session = Depends(get_db)) -> dict:
    report_count = int(
        _water_reports(db)
        .filter(Complaint.status.in_(ACTIVE_STATUSES))
        .count()
    )
    snapshot = water_data.latest()
    return {
        "mode": "historical_dataset",
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "last_updated_at": snapshot["date"].isoformat(),
        "measurements": {
            "availability_status": water_data.alert_level(snapshot["storage_percent"]),
            "reservoir_level_percent": snapshot["storage_percent"],
            "reservoir_storage_mcft": round(snapshot["storage_mcft"], 1),
            "reservoir_capacity_mcft": snapshot["capacity_mcft"],
            "groundwater_level_meters": None,
            "recent_rainfall_mm": round(snapshot["rainfall_mm"], 1),
            "daily_consumption_liters": None,
            "reservoirs": snapshot["reservoirs"],
        },
        "trend": water_data.storage_trend(),
        "water_complaint_count": report_count,
        "source": {
            "name": "Chennai Water Management",
            "provider": "SRK / Kaggle",
            "url": water_data.SOURCE_URL,
            "license": "CC0: Public Domain",
            "coverage": "2004-01-01 to 2020-12-03",
            "unit": "million cubic feet for reservoir storage; mm for rainfall",
            "status": "historical",
        },
        "message": (
            "Historical reservoir and rainfall observations from the bundled "
            "Kaggle dataset. These are not live measurements; groundwater and "
            "consumption data remain unavailable."
        ),
    }


@router.get("/predictions")
def predictions() -> dict:
    week, fortnight = water_data.projections()
    return {
        "available": True,
        "model": "30-day linear reservoir-storage trend",
        "is_historical": True,
        "data_as_of": water_data.latest()["date"].isoformat(),
        "forecasts": [week, fortnight],
        "confidence": None,
        "message": (
            "A simple trend projection based on the historical dataset. It is "
            "not a validated forecast or a live scarcity prediction."
        ),
    }


@router.get("/alerts")
def alerts(db: Session = Depends(get_db)) -> dict:
    snapshot = water_data.latest()
    level = water_data.alert_level(snapshot["storage_percent"])
    rows = (
        _water_reports(db)
        .filter(Complaint.status.in_(ACTIVE_STATUSES))
        .with_entities(
            Complaint.locality,
            func.count(Complaint.id).label("report_count"),
            func.max(Complaint.created_at).label("latest_report_at"),
        )
        .group_by(Complaint.locality)
        .order_by(func.count(Complaint.id).desc(), Complaint.locality)
        .all()
    )
    return {
        "classification_available": True,
        "basis": "historical_dataset",
        "classification": {
            "locality": "Chennai",
            "level": level,
            "storage_percent": snapshot["storage_percent"],
            "as_of": snapshot["date"].isoformat(),
            "historical": True,
        },
        "alerts": [
            {
                "locality": locality or "Locality not provided",
                "active_report_count": int(count),
                "latest_report_at": latest.isoformat() if latest else None,
                "level": None,
            }
            for locality, count, latest in rows
        ],
        "message": (
            "The alert level is a transparent threshold classification of the "
            "latest historical reservoir storage, not a live warning. Citizen "
            "reports are listed separately and are not used to set this level."
        ),
    }


@router.get("/consumption")
def consumption() -> dict:
    return {
        "available": False,
        "unit": "liters_per_day",
        "points": [],
        "message": "No verified water consumption history is connected.",
    }


@router.get("/recommendations")
def recommendations() -> dict:
    level = water_data.alert_level(water_data.latest()["storage_percent"])
    item_codes = {
        "green": [
            "water.recommend.conserve",
            "water.recommend.monitor",
            "water.recommend.inspect",
        ],
        "orange": [
            "water.recommend.conserve",
            "water.recommend.inspect",
            "water.recommend.supply",
        ],
        "red": [
            "water.recommend.supply",
            "water.recommend.inspect",
            "water.recommend.notify",
            "water.recommend.conserve",
        ],
    }
    return {
        "personalized": True,
        "based_on": "latest_historical_reservoir_storage",
        "alert_level": level,
        "item_codes": item_codes[level],
        "message": (
            "Recommendations are based on the latest historical storage "
            "classification, not live conditions."
        ),
    }


@router.get("/reports")
def water_reports(
    locality: Optional[str] = Query(None, max_length=120),
    db: Session = Depends(get_db),
) -> dict:
    reports = (
        _water_reports(db, locality)
        .filter(Complaint.status.in_(ACTIVE_STATUSES))
        .order_by(Complaint.created_at.desc())
        .limit(500)
        .all()
    )
    return {
        "source": "existing_complaints",
        "locality": locality,
        "reports": [
            {
                "complaint_code": report.complaint_code,
                "locality": report.locality,
                "latitude": report.latitude,
                "longitude": report.longitude,
                "severity": report.severity,
                "status": report.status,
                "created_at": report.created_at.isoformat() if report.created_at else None,
            }
            for report in reports
        ],
    }
