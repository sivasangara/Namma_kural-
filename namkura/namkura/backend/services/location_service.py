"""Location service.

Responsibilities:
* Reverse-geocode coordinates to a readable address using the public
  OpenStreetMap Nominatim API (respects its usage policy; set NOMINATIM_EMAIL).
* Locality resolution against the pilot reference table: within the pilot
  radius the nearest known pilot locality (e.g. "Karapakkam") is authoritative
  so dashboards/map filters keep consistent locality names even when online.
  Outside the pilot area it serves as an offline fallback when the network is
  unavailable.

The service NEVER fabricates coordinates. If nothing can be resolved it returns
an explicit "unavailable" source rather than inventing an address.
"""
from __future__ import annotations

import logging
import math
import threading
import time
from typing import Optional

from config import settings
import reference_data as ref
from sqlalchemy.orm import Session
from models import Location

logger = logging.getLogger("nammaseolution.location")

USER_AGENT = "Namma Kural-Prototype/1.0 (civic-tech demo)"

# Radius within which a coordinate is considered part of the pilot area
# (Sholinganallur taluk, approx.) and is labelled with the nearest pilot
# locality instead of Nominatim's coarser suburb/zone name.
PILOT_MATCH_RADIUS_KM = 12.0
_search_lock = threading.Lock()
_last_search_started = 0.0


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def nearest_locality(db: Session, lat: float, lon: float) -> Optional[Location]:
    """Return the closest stored locality, or None if the locations table is empty."""
    rows = db.query(Location).all()
    if not rows:
        return None
    return min(rows, key=lambda r: haversine_km(lat, lon, r.latitude, r.longitude))


def _nominatim(lat: float, lon: float) -> Optional[dict]:
    if not settings.ENABLE_REVERSE_GEOCODE:
        return None
    try:
        import requests

        headers = {"User-Agent": USER_AGENT}
        if settings.NOMINATIM_EMAIL:
            headers["User-Agent"] += f" ({settings.NOMINATIM_EMAIL})"
        resp = requests.get(
            settings.NOMINATIM_URL,
            params={"lat": lat, "lon": lon, "format": "json", "zoom": 18, "addressdetails": 1},
            headers=headers,
            # Short connect timeout: when offline this fails fast and the
            # offline pilot-locality fallback takes over without a long pause.
            timeout=(3, 8),
        )
        if resp.status_code == 200:
            return resp.json()
        logger.warning("Nominatim returned HTTP %s", resp.status_code)
    except Exception as exc:
        logger.info("Reverse geocode unavailable (%s). Using offline locality match.", exc)
    return None


def search_locations(query: str) -> list[dict]:
    """Resolve a place name through Nominatim; callers disclose this lookup."""
    global _last_search_started
    if not settings.ENABLE_REVERSE_GEOCODE:
        raise RuntimeError("location_search_disabled")
    import requests

    headers = {"User-Agent": USER_AGENT}
    if settings.NOMINATIM_EMAIL:
        headers["User-Agent"] += f" ({settings.NOMINATIM_EMAIL})"
    try:
        with _search_lock:
            wait = 1.0 - (time.monotonic() - _last_search_started)
            if wait > 0:
                time.sleep(wait)
            _last_search_started = time.monotonic()
            response = requests.get(
                settings.NOMINATIM_SEARCH_URL,
                params={
                    "q": query,
                    "format": "jsonv2",
                    "limit": 5,
                    "countrycodes": "in",
                },
                headers=headers,
                timeout=(3, 8),
            )
        response.raise_for_status()
        results = response.json()
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Nominatim search failed: %s", exc)
        raise RuntimeError("location_search_unavailable") from exc

    return [
        {
            "label": item["display_name"],
            "latitude": float(item["lat"]),
            "longitude": float(item["lon"]),
        }
        for item in results
        if item.get("display_name") and item.get("lat") and item.get("lon")
    ]


def reverse_geocode(db: Session, lat: float, lon: float) -> dict:
    """Resolve a coordinate to address + administrative fields.

    Returns a dict with keys: address, locality, taluk, district, zone, ward,
    source ("nominatim" | "offline" | "unavailable").
    """
    result = {
        "latitude": lat,
        "longitude": lon,
        "address": None,
        "locality": None,
        "taluk": ref.TALUK,
        "district": ref.DISTRICT,
        "zone": ref.ZONE,
        "ward": None,
        "source": "unavailable",
    }

    data = _nominatim(lat, lon)
    if data:
        addr = data.get("address", {}) or {}
        result["address"] = data.get("display_name")
        result["locality"] = (
            addr.get("suburb")
            or addr.get("neighbourhood")
            or addr.get("city_district")
            or addr.get("village")
            or addr.get("town")
        )
        # Do not trust Nominatim for GCC zone/ward; keep those configurable.
        result["source"] = "nominatim"

    # Pilot locality reference table: inside the pilot radius the nearest pilot
    # locality is the authoritative label (consistent with dashboards and map
    # filters); outside it is only used when the network lookup failed.
    near = nearest_locality(db, lat, lon)
    if near and haversine_km(lat, lon, near.latitude, near.longitude) <= PILOT_MATCH_RADIUS_KM:
        result["locality"] = near.locality
        result["taluk"] = near.taluk or ref.TALUK
        result["district"] = near.district or ref.DISTRICT
        result["zone"] = near.zone or ref.ZONE
        result["ward"] = near.ward  # may be None -> configurable
        if result["source"] == "unavailable":
            result["source"] = "offline"

    if result["source"] == "unavailable" and not result["address"]:
        # No network and no reference match: label generically, never fabricate.
        result["address"] = None
        result["locality"] = result["locality"] or ref.TALUK

    return result
