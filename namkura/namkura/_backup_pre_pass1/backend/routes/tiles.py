"""Offline-friendly map tile endpoint.

GET /api/tiles/{z}/{x}/{y}.png

OpenStreetMap tiles are proxied through the backend so the live map keeps
working without internet:

- Cache hit              -> served straight from the local disk cache.
- Cache miss + online    -> fetched from the upstream tile server, stored in
                            the cache, then served (browsing once = offline
                            coverage for that area).
- Offline + no cache     -> a neutral grid tile is served so Leaflet degrades
                            gracefully: pins, popups, pin picking and the
                            accuracy circle all keep working.

Cache location: TILE_CACHE_DIR (default: <project root>/tile_cache).
Prefill the pilot area with tools/warm_tile_cache.py.
"""
from __future__ import annotations

import logging
import struct
import threading
import uuid
import zlib
from pathlib import Path

import requests
from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, Response

from config import settings

logger = logging.getLogger("nammaseolution.tiles")
router = APIRouter(prefix="/api/tiles", tags=["tiles"])

MIN_ZOOM = 0
MAX_ZOOM = 19

# Identifies this prototype to the tile server (usage-policy friendly).
TILE_USER_AGENT = (
    "NammaSolution/1.0 "
    "(educational civic reporting project; contact: rn5225231@gmail.com)"
)

_writes_lock = threading.Lock()
_upstream = {"down": False}  # logs "upstream unreachable" only once per outage


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + tag
        + data
        + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
    )


def _make_offline_tile(size: int = 256, step: int = 64) -> bytes:
    """Build a neutral grey grid tile as PNG using only the standard library.

    Shown for areas that were never cached while online, so an offline map is
    still legible (light background + faint grid) instead of broken images.
    """
    bg = bytes((233, 236, 239))
    line = bytes((211, 217, 224))
    hline_row = b"\x00" + line * size  # PNG filter byte 0 + RGB pixels
    vline_row = bytearray(b"\x00")
    for x in range(size):
        vline_row += line if x % step == 0 else bg
    vline_row = bytes(vline_row)
    raw = b"".join(hline_row if y % step == 0 else vline_row for y in range(size))

    ihdr = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)  # 8-bit truecolour
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw, 9))
        + _png_chunk(b"IEND", b"")
    )


OFFLINE_TILE = _make_offline_tile()


def _cache_path(z: int, x: int, y: int) -> Path:
    return settings.TILE_CACHE_DIR / str(z) / str(x) / f"{y}.png"


def _fetch_upstream(z: int, x: int, y: int) -> bytes | None:
    """Fetch one tile from the upstream server. Returns None when unreachable."""
    url = f"{settings.OSM_TILE_URL.rstrip('/')}/{z}/{x}/{y}.png"
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": TILE_USER_AGENT},
            timeout=settings.TILE_UPSTREAM_TIMEOUT,
        )
    except requests.RequestException as exc:
        if not _upstream["down"]:
            logger.info(
                "Tile upstream unreachable (%s) - serving cached/offline tiles.",
                exc.__class__.__name__,
            )
            _upstream["down"] = True
        return None
    if _upstream["down"]:
        logger.info("Tile upstream reachable again - live tiles resumed.")
        _upstream["down"] = False
    ctype = resp.headers.get("content-type", "")
    if resp.status_code == 200 and ctype.startswith("image/"):
        return resp.content
    logger.info("Tile upstream answered HTTP %s for z=%s x=%s y=%s", resp.status_code, z, x, y)
    return None


def _store(z: int, x: int, y: int, data: bytes) -> None:
    dest = _cache_path(z, x, y)
    with _writes_lock:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.parent / f"{y}.{uuid.uuid4().hex[:8]}.tmp"
        tmp.write_bytes(data)
        tmp.replace(dest)


@router.get("/{z}/{x}/{y}.png")
def tile(z: int, x: int, y: int) -> Response:
    if not (MIN_ZOOM <= z <= MAX_ZOOM):
        raise HTTPException(status_code=404, detail="Zoom level out of range.")
    n = 1 << z
    if not (0 <= x < n and 0 <= y < n):
        raise HTTPException(status_code=404, detail="Tile coordinates out of range.")

    cached = _cache_path(z, x, y)
    if cached.is_file():
        return FileResponse(
            cached, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"}
        )

    data = _fetch_upstream(z, x, y)
    if data is not None:
        _store(z, x, y, data)
        return Response(
            content=data,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    # Offline (or upstream error) and not cached yet: neutral grid tile.
    # no-store so the real tile is fetched again once internet is back.
    return Response(
        content=OFFLINE_TILE,
        media_type="image/png",
        headers={"Cache-Control": "no-store"},
    )
