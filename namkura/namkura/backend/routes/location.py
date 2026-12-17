"""Location endpoints.

GET /api/location/reverse?lat=&lon=
  Reverse-geocodes coordinates (OpenStreetMap Nominatim) with an offline
  locality fallback. Never fabricates an address.

GET /api/location/localities
  Public list of pilot localities (Sholinganallur taluk). The report page uses
  it to populate the local-area picker so a citizen can select (or correct)
  the area when automatic detection is missing or wrong. DB-backed (the same
  table the admin screen edits) with a static reference fallback when the
  table is empty.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

import reference_data as ref
from database import get_db
from models import Location
from services import location_service, rate_limit

router = APIRouter(prefix="/api/location", tags=["location"])


@router.get("/reverse")
def reverse(
    lat: float = Query(..., ge=-90, le=90),
    lon: float = Query(..., ge=-180, le=180),
    db: Session = Depends(get_db),
) -> dict:
    return location_service.reverse_geocode(db, lat, lon)


@router.get("/search")
def search(
    request: Request,
    q: str = Query(..., min_length=3, max_length=200),
) -> list[dict]:
    rate_limit.enforce(request, "location_search", 10)
    query = q.strip()
    if len(query) < 3:
        raise HTTPException(status_code=422, detail="query_too_short")
    try:
        return location_service.search_locations(query)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@router.get("/localities")
def localities(db: Session = Depends(get_db)) -> dict:
    rows = db.query(Location).order_by(Location.locality).all()
    items = [
        {
            "locality": r.locality,
            "taluk": r.taluk or ref.TALUK,
            "district": r.district or ref.DISTRICT,
            "zone": r.zone or ref.ZONE,
            "ward": r.ward,
            "latitude": r.latitude,
            "longitude": r.longitude,
        }
        for r in rows
    ]
    if not items:
        # locations table not seeded yet — serve the static reference data.
        items = [
            {
                "locality": name,
                "taluk": ref.TALUK,
                "district": ref.DISTRICT,
                "zone": ref.ZONE,
                "ward": None,
                "latitude": lat,
                "longitude": lon,
            }
            for name, lat, lon in ref.LOCALITIES
        ]
    return {
        "taluk": ref.TALUK,
        "district": ref.DISTRICT,
        "zone": ref.ZONE,
        "localities": items,
    }
